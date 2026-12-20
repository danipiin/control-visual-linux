import unittest
from control import Gate, plan, Side

class ControlTests(unittest.TestCase):
    def test_wait_is_exactly_three_seconds_and_extends(self):
        g=Gate();g.arm(10);g.start(10)
        g.user(11);g.user(12)
        self.assertEqual(g.state(14.999), "paused")
        self.assertEqual(g.state(15), "running")

    def test_only_space_cancels_active_request(self):
        g=Gate();g.arm(10);g.start(10)
        self.assertFalse(g.user(10.3, False))
        self.assertTrue(g.user(11, True))
        self.assertEqual(g.state(11), "cancelled")
        g.finish()
        self.assertFalse(g.user(12, True))
        self.assertTrue(g.is_armed(12))

    def test_disarm_and_expiry_fail_closed(self):
        g=Gate()
        self.assertRaises(PermissionError,g.start,1)
        g.arm(10);g.start(10);g.disarm()
        self.assertEqual(g.state(11),"cancelled")
        g.finish();g.arm(20);g.start(20)
        self.assertEqual(g.state(621),"cancelled")

    def test_motion_bounded_and_text_validation(self):
        self.assertEqual(plan("mover",{"x":100,"y":50},(0,0),1000,620)[-1],("motion",100,50))
        self.assertRaises(ValueError,plan,"mover",{"x":-1,"y":50},(0,0),1000,620)
        self.assertRaises(ValueError,plan,"escribir",{"texto":"x"*241},(0,0),1000,620)
        self.assertEqual(plan("escribir",{"texto":"hola"},(0,0),1000,620)[-1],("text","a"))

    def test_pending_client_timeout_cannot_execute_later(self):
        s=Side("clic",{});s.abandon()
        self.assertFalse(s.live())

if __name__=="__main__":unittest.main()

class ProtocolTests(unittest.TestCase):
    def test_stdio_requires_running_local_gui_for_input(self):
        import subprocess,sys,json,os,tempfile
        with tempfile.TemporaryDirectory() as d:
            lines=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26"}},
                   {"jsonrpc":"2.0","id":2,"method":"tools/list"},
                   {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"clic"}}]
            env=dict(os.environ,XDG_RUNTIME_DIR=d)
            p=subprocess.run([sys.executable,"protocol.py"],env=env,input="\n".join(map(json.dumps,lines))+"\n",capture_output=True,text=True,check=True)
            out=[json.loads(i) for i in p.stdout.splitlines()]
            self.assertEqual(out[0]["result"]["protocolVersion"],"2025-03-26")
            self.assertIn("escribir",[x["name"] for x in out[1]["result"]["tools"]])
            self.assertTrue(out[2]["result"]["isError"])

    def test_local_socket_handles_request_and_permissions(self):
        import tempfile,pathlib,threading,socket,json,stat
        from protocol import Server
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"control.sock"
            server=Server(p,lambda s:s.reply(autorizado=False))
            worker=threading.Thread(target=server.handle_request,daemon=True);worker.start()
            try:
                self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
                with socket.socket(socket.AF_UNIX) as s:
                    s.connect(str(p));s.sendall(b'{"name":"estado"}\n')
                    self.assertEqual(json.loads(s.makefile("rb").readline()),{"autorizado":False})
            finally:worker.join(2);server.server_close()
            self.assertFalse(p.exists())
