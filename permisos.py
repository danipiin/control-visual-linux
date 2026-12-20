"""Private on-disk portal grant; never logs or displays the opaque token."""
import json, os, stat, tempfile
from pathlib import Path

class TokenStore:
    def __init__(self, base=None):
        self.base=Path(base) if base is not None else Path(os.environ.get("XDG_STATE_HOME",Path.home()/".local/state"))/"control-visual-ia"
        self.path=self.base/"kde-restore-token"
        self.stopped=self.base/"session-stopped"
    def _base(self,create=False):
        if create:self.base.mkdir(mode=0o700,parents=True,exist_ok=True)
        try:
            s=self.base.lstat()
        except FileNotFoundError:
            return False
        if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:
            raise PermissionError("Los permisos del directorio privado no son seguros")
        return True
    def load(self):
        if not self._base():return None
        try:fd=os.open(self.path,os.O_RDONLY|os.O_NOFOLLOW)
        except FileNotFoundError:return None
        with os.fdopen(fd) as f:
            s=os.fstat(f.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:
                raise PermissionError("Los permisos del archivo privado no son seguros")
            token=f.read(4097).strip()
            if not token or len(token)>4096 or not token.isprintable():return None
            return token
    def save(self,token):
        if not token or len(token)>4096 or not token.isprintable():
            raise ValueError("Formato de permiso no admitido")
        self._base(True)
        fd,p=tempfile.mkstemp(prefix=".permiso-",dir=self.base)
        try:
            with os.fdopen(fd,"w") as f:f.write(token)
            os.replace(p,self.path)
        finally:
            if os.path.exists(p):os.unlink(p)
    def forget(self):
        if self._base():self.path.unlink(missing_ok=True)
    def block_resume(self):
        self._base(True)
        fd=os.open(self.stopped,os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
        os.close(fd)
    def allow_resume(self):
        if self._base():self.stopped.unlink(missing_ok=True)
    def may_resume(self):
        return not self._base() or not self.stopped.exists()
