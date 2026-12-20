import os,tempfile,unittest
from pathlib import Path
from permisos import TokenStore
from control import Gate

class PermisosTests(unittest.TestCase):
    def test_remember_rotate_forget_without_exposure(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)/"control"
            store=TokenStore(base)
            self.assertIsNone(store.load())
            store.save("token-test-1")
            self.assertEqual(store.load(),"token-test-1")
            self.assertEqual(store.path.stat().st_mode & 0o777,0o600)
            store.save("token-test-2")
            self.assertEqual(store.load(),"token-test-2")
            store.forget()
            self.assertIsNone(store.load())

    def test_unsafe_permissions_refuse_to_restore(self):
        with tempfile.TemporaryDirectory() as d:
            s=TokenStore(Path(d)/"control")
            s.save("token-private")
            os.chmod(s.path,0o644)
            with self.assertRaises(PermissionError):s.load()

    def test_indefinite_session_still_disarms(self):
        g=Gate();g.arm(3,None)
        self.assertTrue(g.is_armed(90000))
        g.start(90000);g.disarm()
        self.assertEqual(g.state(90001),"cancelled")
        self.assertFalse(g.is_armed(90001))
