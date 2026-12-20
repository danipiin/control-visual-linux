#!/usr/bin/python
import collections, os, secrets, sys, threading, time
from pathlib import Path
import dbus
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib
from PyQt6.QtCore import QProcess, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication,QCheckBox,QComboBox,QHBoxLayout,QLabel,QMainWindow,QPushButton,QVBoxLayout,QWidget
from control import Gate,plan
from protocol import Server,endpoint
from permisos import TokenStore

NAME="org.freedesktop.portal.Desktop"; PATH="/org/freedesktop/portal/desktop"
REMOTE=NAME.replace(".Desktop",".RemoteDesktop")
REQUEST=NAME.replace(".Desktop",".Request")
SESSION=NAME.replace(".Desktop",".Session")
HELPER="/usr/local/libexec/mcp-control-visual-observer.py"

class Portal:
    def __init__(self,ready,lost):
        self.bus=dbus.SessionBus()
        self.remote=dbus.Interface(self.bus.get_object(NAME,PATH),REMOTE)
        self.ready,self.lost=ready,lost
        self.storage=TokenStore()
        self.remember=False
        self.handle=None
        self.pending=None
        self.pending_path=None
        self.sender=self.bus.get_unique_name()[1:].replace(".","_")
        self.response_signal=self.bus.add_signal_receiver(self.response,dbus_interface=REQUEST,signal_name="Response",bus_name=NAME,path_keyword="path")
        self.closed_signal=self.bus.add_signal_receiver(self.closed,dbus_interface=SESSION,signal_name="Closed",bus_name=NAME,path_keyword="path")
    def request(self,method,args,options,continuation):
        token="mcp_"+secrets.token_hex(10)
        self.pending=continuation
        self.pending_path=f"/org/freedesktop/portal/desktop/request/{self.sender}/{token}"
        try:
            self.pending_path=str(method(*args,dict(options,handle_token=token),timeout=4))
        except dbus.DBusException as e:
            self.pending=self.pending_path=None
            self.lost(f"El portal KDE rechazó el permiso: {e.get_dbus_name()}")
    def begin(self,remember=False,restore=False):
        self.remember=remember
        self.restore=restore
        token="mcp_"+secrets.token_hex(10)
        self.request(self.remote.CreateSession,(),{"session_handle_token":token},self.created)
    def created(self,out):
        self.handle=str(out["session_handle"])
        options={"types":dbus.UInt32(3)}
        if self.remember:
            options["persist_mode"]=dbus.UInt32(2)
            if self.restore and (token:=self.storage.load()):
                options["restore_token"]=dbus.String(token)
        self.request(self.remote.SelectDevices,(dbus.ObjectPath(self.handle),),options,self.selected)
    def selected(self,out):
        self.request(self.remote.Start,(dbus.ObjectPath(self.handle),""),{},self.started)
    def started(self,out):
        if int(out.get("devices",0))&3 != 3:
            self.lost("KDE no autorizó el teclado y el ratón")
        else:
            token=str(out.get("restore_token",""))
            if self.remember and token:self.storage.save(token)
            self.ready(bool(self.remember and token))
    def response(self,code,results,path=None):
        if path!=self.pending_path or self.pending is None:return
        cb=self.pending
        self.pending=self.pending_path=None
        if code!=0:
            self.lost("Permiso de control no concedido")
        else:
            try:cb(results)
            except Exception:self.lost("Respuesta incompleta del portal KDE")
    def closed(self,*args,path=None,**_):
        if path==self.handle:
            self.handle=None
            self.lost("El permiso de control se cerró en KDE")
    def close(self):
        pending,handle=self.pending_path,self.handle
        self.pending=self.pending_path=self.handle=None
        for path,iface in ((pending,REQUEST),(handle,SESSION)):
            if path:
                try:dbus.Interface(self.bus.get_object(NAME,path),iface).Close(timeout=0.5)
                except dbus.DBusException:pass
    def emit(self,step):
        if not self.handle:raise PermissionError("Control no autorizado")
        mode,*v=step
        h=dbus.ObjectPath(self.handle);o=dbus.Dictionary(signature="sv")
        if mode=="relative":
            self.remote.NotifyPointerMotion(h,o,dbus.Double(v[0]),dbus.Double(v[1]),timeout=.8)
        elif mode in ("text","keysym","button"):
            if mode=="text":
                n=ord(v[0])
                n=n if n<=0xFF else 0x01000000|n
            else:n=v[0]
            m=self.remote.NotifyPointerButton if mode=="button" else self.remote.NotifyKeyboardKeysym
            try:m(h,o,dbus.Int32(n),dbus.UInt32(1),timeout=.8)
            finally:m(h,o,dbus.Int32(n),dbus.UInt32(0),timeout=.8)
        else:raise ValueError("Tipo de entrada no implementado")

class Seat:
    """Only enable for the active unlocked graphical seat, never at the lock screen."""
    def __init__(self):
        self.bus=dbus.SystemBus()
        self.name="org.freedesktop.login1"
        p=self.bus.get_object(self.name,"/org/freedesktop/login1")
        self.manager=dbus.Interface(p,self.name+".Manager")
        self.session=None
        self.last=0;self.allowed=False
    def check(self,now,force=False):
        if not force and now-self.last<.30:return self.allowed
        self.last=now;self.allowed=False
        try:
            if self.session is None:
                for _,uid,_,seat,path in self.manager.ListSessions(timeout=.5):
                    if int(uid)!=os.getuid() or not seat: continue
                    q=dbus.Interface(self.bus.get_object(self.name,path),"org.freedesktop.DBus.Properties")
                    props=q.GetAll(self.name+".Session",timeout=.4)
                    if str(props.get("Type")) in ("wayland","x11") and bool(props.get("Active")) and not bool(props.get("Remote",True)):
                        self.session=q;break
            if self.session is not None:
                p=self.session.GetAll(self.name+".Session",timeout=.4)
                self.allowed=bool(p.get("Active")) and not bool(p.get("LockedHint",True)) and not bool(p.get("Remote",True))
        except dbus.DBusException:
            self.session=None
        return self.allowed

class Gui(QMainWindow):
    enqueue=pyqtSignal(object)
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Control visual IA")
        self.setWindowFlags(self.windowFlags()|Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(440)
        self.gate=Gate();self.current=None;self.steps=collections.deque()
        self.ob=None;self.monitor_ready=False;self.portal_ready=False;self.closing=False;self.monitorbuf=b''
        self.portal=Portal(self.portal_ok,self.stop)
        self.seat=Seat()
        self.storage=TokenStore()
        self.local_stop=False
        self.mode=QComboBox()
        self.mode.addItem("Una ventana","window")
        self.mode.addItem("Todo el PC","pc")
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.msg=QLabel("Desactivado. Selecciona un modo.")
        self.msg.setWordWrap(True)
        self.banner=QLabel("Pulsa espacio para cancelar")
        self.banner.setStyleSheet("padding:7px; color:white; background:#174984; border-radius:5px; font-weight:bold;")
        self.banner.hide()
        self.remember=QCheckBox("Recordar permiso de KDE hasta que lo revoques")
        self.remember.setChecked(True)
        self.forget=QPushButton("Olvidar permiso guardado aquí")
        self.forget.clicked.connect(self.forget_grant)
        self.arm=QPushButton("Autorizar control");self.arm.clicked.connect(lambda:self.begin())
        self.kill=QPushButton("Desactivar");self.kill.clicked.connect(lambda:self.cut("Control desactivado por ti"))
        self.kill.setEnabled(False)
        buttons=QHBoxLayout();buttons.addWidget(self.arm);buttons.addWidget(self.kill)
        w=QWidget();l=QVBoxLayout(w);l.addWidget(self.mode);l.addWidget(self.msg);l.addWidget(self.remember);l.addWidget(self.banner);l.addLayout(buttons);l.addWidget(self.forget);self.setCentralWidget(w)
        self.shortcut=QShortcut(QKeySequence("Space"), self)
        self.shortcut.setEnabled(False);self.shortcut.activated.connect(lambda:self.human(True))
        self.escape=QShortcut(QKeySequence("Escape"), self)
        self.escape.activated.connect(lambda:self.cut("Escape: control cerrado; requiere reactivación manual"))
        self.enqueue.connect(self.handle)
        self.sock=Server(endpoint(),self.enqueue.emit)
        threading.Thread(target=self.sock.serve_forever,args=(.15,),daemon=True).start()
        self.t=QTimer(self);self.t.setInterval(22);self.t.timeout.connect(self.tick);self.t.start()
        self.last_ui=None
        self.mode_changed()
    def mode_changed(self):
        if self.mode.currentData()=="window":
            self.msg.setText("Una ventana: no disponible hasta que KDE pueda confinar las entradas a esa ventana. No se concederá acceso a todo el PC.")
            self.arm.setEnabled(False)
        else:
            self.msg.setText("Todo el PC: permiso temporal de KDE. Espacio cancela la acción, pero también puede llegar a la aplicación activa.")
            self.arm.setEnabled(True)
    def forget_grant(self):
        try:
            self.cut("Permiso guardado eliminado de esta aplicación")
            self.storage.forget()
        except (OSError,ValueError):
            self.msg.setText("No pude olvidar el archivo privado. El control está detenido.")
    def cut(self,msg):
        self.local_stop=True
        try:self.storage.block_resume()
        except OSError:pass
        self.stop(msg)
    def begin(self,restore_only=False):
        if self.mode.currentData()!="pc" or not self.seat.check(time.monotonic(),True):
            self.msg.setText("Control no iniciado: la sesión gráfica debe estar abierta y desbloqueada.")
            return
        try:
            if restore_only:
                if not self.storage.may_resume() or not self.storage.load():
                    self.msg.setText("No puedo reanudar automáticamente: no hay permiso guardado o se detuvo con Escape.")
                    return
            else:self.storage.allow_resume()
        except OSError:
            self.msg.setText("No se pudo preparar el permiso privado. El control sigue cerrado.");return
        self.local_stop=False
        if not (os.path.isfile(HELPER) and Path(HELPER).stat().st_uid==0 and not Path(HELPER).stat().st_mode&0o022):
            self.msg.setText("Falta instalar el observador de seguridad. No se habilita el control.")
            return
        self.mode.setEnabled(False);self.arm.setEnabled(False);self.kill.setEnabled(True);self.remember.setEnabled(False)
        self.msg.setText("Esperando permiso local para detectar tu intervención y Espacio…")
        self.monitor_ready=self.portal_ready=False;self.monitorbuf=b''
        self.launch_observer(True)
    def launch_observer(self,noninteractive):
        p=self.ob=QProcess(self)
        p.setProgram("/usr/bin/sudo" if noninteractive else "/usr/bin/pkexec")
        p.setArguments((["-n","--"] if noninteractive else [])+["/usr/bin/python","-I",HELPER])
        p.readyReadStandardOutput.connect(self.monitor)
        def done(*_):
            if self.ob is not p:return
            if noninteractive and not self.monitor_ready and not self.local_stop:
                self.ob=None
                self.launch_observer(False)
            else:self.stop("El observador físico no está disponible. Control bloqueado.")
        p.finished.connect(done);p.errorOccurred.connect(done)
        p.start()
    def monitor(self):
        if self.ob is None:return
        self.monitorbuf+=bytes(self.ob.readAllStandardOutput())
        while b"\n" in self.monitorbuf:
            raw,self.monitorbuf=self.monitorbuf.split(b"\n",1)
            if raw==b"READY" and not self.monitor_ready:
                self.monitor_ready=True
                self.msg.setText("Confirma ahora el acceso de teclado y ratón en KDE.")
                self.portal.begin(self.remember.isChecked(),True)
            elif raw==b"ACTIVITY":self.human(False)
            elif raw==b"SPACE":self.human(True)
            elif raw==b"ESCAPE":
                self.cut("Escape: control cerrado; requiere reactivación manual")
                return
            elif raw==b"UNAVAILABLE":
                self.stop("No detecto teclado físico fiable. Control bloqueado.")
                return
    def human(self,space):
        self.gate.user(time.monotonic(),space)
    def portal_ok(self,remembered=False):
        if not self.monitor_ready:
            self.stop("No hay observador de seguridad");return
        self.portal_ready=True;self.gate.arm(time.monotonic(),None);self.human(False)
        self.msg.setText("Control activo en la sesión desbloqueada. Escape detiene todo. "+("Permiso guardado." if remembered else "KDE no devolvió un permiso para reutilizar."))
        self.banner.setText("Pulsa espacio para cancelar · Escape para detener el control")
        self.banner.show()
    def stop(self,msg):
        if self.closing:return
        self.closing=True
        try:
            self.gate.disarm();self.portal_ready=self.monitor_ready=False
            if self.current:self.end(error=msg)
            self.portal.close()
            p,self.ob=self.ob,None
            if p is not None:p.closeWriteChannel()
            self.mode.setEnabled(True);self.kill.setEnabled(False);self.remember.setEnabled(True)
            self.arm.setEnabled(self.mode.currentData()=="pc")
            self.banner.hide();self.msg.setText(msg)
        finally:self.closing=False
    def end(self,**reply):
        s,self.current=self.current,None
        self.steps.clear();self.gate.finish()
        if s:s.reply(**reply)
        self.shortcut.setEnabled(False)
        self.last_ui=None
    def handle(self,s):
        now=time.monotonic()
        if not s.live():return
        if s.tool=="estado":
            s.reply(autorizado=self.gate.is_armed(now),modo=self.mode.currentData(),accion=self.gate.state(now));return
        if s.tool=="cancelar":
            self.gate.user(now,True);s.reply(ok=True);return
        if not self.portal_ready or not self.monitor_ready or not self.isVisible() or self.isMinimized() or self.current:
            s.reply(error="Habilita el control local y deja visible su ventana; solo se ejecuta una acción a la vez");return
        try:
            steps=plan(s.tool,s.args,(0,0),0,0)
            self.gate.start(now)
        except (ValueError,TypeError,PermissionError) as e:
            s.reply(error=str(e));return
        self.steps=collections.deque(steps);self.current=s
        self.shortcut.setEnabled(True)
    def tick(self):
        ctx=GLib.MainContext.default()
        while ctx.pending():ctx.iteration(False)
        now=time.monotonic()
        if self.portal_ready and (not self.gate.is_armed(now) or self.isMinimized() or not self.isVisible() or not self.seat.check(now)):
            self.stop("Control desactivado: la sesión se bloqueó o el visor ya no está visible.");return
        if self.current is None:return
        phase=self.gate.state(now)
        if phase=="cancelled" or not self.current.live():
            self.end(error="Acción cancelada");
            self.msg.setText("Acción cancelada. El permiso local sigue activo.");return
        if phase=="paused":
            if self.last_ui!=phase:self.msg.setText("Pausa por tu intervención. Continúa tras 3 segundos sin actividad.")
            self.last_ui=phase;return
        if self.last_ui!=phase:self.msg.setText("IA actuando: "+self.current.tool.replace("_"," "))
        self.last_ui=phase
        if not self.steps:
            self.end(ok=True);self.msg.setText("Control activo. Acción terminada.");return
        try:self.portal.emit(self.steps.popleft())
        except Exception:self.stop("KDE rechazó una entrada. Control desactivado.")
    def closeEvent(self,event):
        self.stop("Ventana cerrada")
        self.t.stop();self.sock.shutdown();self.sock.server_close()
        super().closeEvent(event)

def main():
    DBusGMainLoop(set_as_default=True)
    app=QApplication(sys.argv)
    app.setDesktopFileName("es.danii.ControlVisualIA")
    try:gui=Gui()
    except Exception as exc:
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.warning(None,"Control visual IA",str(exc));return 1
    gui.show()
    if "--reanudar" in sys.argv:
        gui.mode.setCurrentIndex(1)
        QTimer.singleShot(100,lambda:gui.begin(True))
    return app.exec()
if __name__=="__main__":sys.exit(main())
