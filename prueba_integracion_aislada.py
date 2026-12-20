"""Prueba de integración fuera de la sesión real; no usa el portal de KDE."""
import json, os, queue, subprocess, sys, tempfile, time, threading
os.environ["QT_QPA_PLATFORM"]="offscreen"
runtime=tempfile.TemporaryDirectory()
os.environ["XDG_RUNTIME_DIR"]=runtime.name

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication,QLineEdit
import visor
app=QApplication([])
field=QLineEdit()
seen=[]
class FakePortal:
    def __init__(self,*_): pass
    def close(self): pass
    def emit(self, event):
        seen.append((time.monotonic(),event))
        if event[0]=="text":QTest.keyClicks(field,event[1])
visor.Portal=FakePortal
class TestSeat:
    def check(self,*_):return True
visor.Seat=TestSeat
os.environ["XDG_STATE_HOME"]=runtime.name
g=visor.Gui()
g.show();QTest.qWait(30)
responses=queue.Queue()
p=subprocess.Popen([sys.executable,"protocol.py"],text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
def read():
    for line in p.stdout:responses.put(json.loads(line))
threading.Thread(target=read,daemon=True).start()
def call(i,name,args=None):
    req={"jsonrpc":"2.0","id":i,"method":"tools/call","params":{"name":name,"arguments":args or {}}}
    p.stdin.write(json.dumps(req)+"\n");p.stdin.flush()
def take(n=1,timeout=5000):
    got={};end=time.monotonic()+timeout/1000
    while len(got)<n and time.monotonic()<end:
        QTest.qWait(10)
        while not responses.empty() and len(got)<n:
            r=responses.get_nowait();got[r["id"]]=r["result"]
    assert len(got)==n,got
    return got
def wait_action():
    end=time.monotonic()+1
    while g.current is None and time.monotonic()<end:QTest.qWait(10)
    assert g.current is not None
try:
    call(1,"escribir",{"texto":"bloqueado"})
    assert take()[1]["isError"] and not seen
    g.mode.setCurrentIndex(1);g.monitor_ready=True;g.portal_ok()
    g.human(False);latest=time.monotonic()
    call(2,"escribir",{"texto":"prueba mcp 314"})
    wait_action()
    QTest.qWait(550);g.human(False);latest=time.monotonic()
    QTest.qWait(2350);assert not seen and field.text()==""
    assert not take()[2]["isError"]
    assert field.text()=="prueba mcp 314" and seen[0][0]-latest>=2.95,(field.text(),seen)
    g.human(False); before=len(seen)
    call(3,"mover_relativo",{"dx":120,"dy":0});wait_action()
    g.human(True)
    assert take()[3]["isError"] and len(seen)==before
    g.human(False)
    call(4,"escribir",{"texto":"no"});wait_action()
    call(5,"cancelar")
    done=take(2)
    assert done[4]["isError"] and not done[5]["isError"] and len(seen)==before
    g.cut("Escape: prueba de corte")
    assert not g.storage.may_resume()
    assert not g.gate.is_armed(time.monotonic())
    call(6,"clic")
    assert take()[6]["isError"] and len(seen)==before
    print("OK: MCP real por stdio/socket, texto Qt aislado, pausa 3 s, Espacio, cancelación simultánea y revocación")
finally:
    p.stdin.close();p.wait(timeout=3);g.close();runtime.cleanup()
