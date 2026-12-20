import os, json, select, socket, socketserver, stat, struct, sys, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from control import Side

def endpoint():
    base=Path(os.environ.get("XDG_RUNTIME_DIR",f"/run/user/{os.getuid()}"))
    st=base.stat()
    if st.st_uid!=os.getuid() or st.st_mode & 0o077:
        raise PermissionError("Directorio de sesión no privado")
    return base/"mcp-control-visible.sock"

def spec(name, desc, props=None, required=()):
    return {"name":name,"description":desc,"inputSchema":{"type":"object","properties":props or {},"required":list(required),"additionalProperties":False}}

TOOLS=[
    spec("estado","Consulta si Danii habilitó el control local y el alcance seleccionado."),
    spec("mover_relativo","Mueve el puntero visible dx/dy píxeles lógicos.",{"dx":{"type":"integer"},"dy":{"type":"integer"}},["dx","dy"]),
    spec("clic","Hace un clic en la posición actual del puntero.",{"boton":{"enum":["izquierdo","derecho","central"]}}),
    spec("escribir","Escribe texto imprimible por teclado en la aplicación enfocada.",{"texto":{"type":"string","maxLength":240}},["texto"]),
    spec("tecla","Pulsa una tecla admitida.",{"tecla":{"enum":["Intro","Tab","Escape","Retroceso","Suprimir","Izquierda","Arriba","Derecha","Abajo","Inicio","Fin"]}},["tecla"]),
    spec("cancelar","Cancela la acción en curso, sin cambiar el permiso local."),
]

class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True
    def __init__(self, path, enqueue):
        self.enqueue=enqueue
        path=Path(path)
        # Bind exclusivity comes from the kernel; never replace a live socket.
        if path.exists():
            st=path.lstat()
            if not stat.S_ISSOCK(st.st_mode) or st.st_uid!=os.getuid(): raise RuntimeError("Ruta de socket inesperada")
            with socket.socket(socket.AF_UNIX) as probe:
                try: probe.connect(str(path))
                except ConnectionRefusedError: path.unlink()
                else: raise RuntimeError("Ya hay un visor abierto")
        prev=os.umask(0o177)
        try: super().__init__(str(path), Handler)
        finally: os.umask(prev)
        os.chmod(path,0o600)
        self.path=path
    def server_close(self):
        super().server_close()
        try:self.path.unlink()
        except (AttributeError,FileNotFoundError):pass

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(47)
        pe=self.connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12)
        _,uid,_=struct.unpack("3i",pe)
        if uid!=os.getuid():return
        def send(obj):
            self.wfile.write(json.dumps(obj,ensure_ascii=False).encode()+b"\n")
        try:
            raw=self.rfile.readline(8193)
            if len(raw)>8192: raise ValueError("Petición demasiado grande")
            obj=json.loads(raw)
            name,args=obj["name"],obj.get("args",{})
            if name not in {x["name"] for x in TOOLS} or type(args) is not dict:
                raise ValueError("Herramienta o parámetros inválidos")
            allowed=next(x["inputSchema"] for x in TOOLS if x["name"]==name)
            if set(args)-set(allowed["properties"]) or set(allowed["required"])-set(args):raise ValueError("Parámetros inválidos")
            s=Side(name,args);self.server.enqueue(s)
            while not s.done.wait(.08):
                if not s.live():
                    s.abandon();send({"error":"La acción agotó el tiempo y fue cancelada"});return
                if select.select([self.connection],[],[],0)[0]:
                    try: remaining=self.connection.recv(1,socket.MSG_PEEK|socket.MSG_DONTWAIT)
                    except BlockingIOError: continue
                    if not remaining:
                        s.abandon();return
                    s.abandon();send({"error":"Solo se admite una petición por conexión"});return
            send(s.result)
        except (ValueError,TypeError,KeyError,UnicodeError):
            send({"error":"Petición no válida"})
        except OSError:
            # The GUI also enforces a deadline before any later input.
            return

def call(name,args):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(47)
        s.connect(str(endpoint()))
        s.sendall(json.dumps({"name":name,"args":args}).encode()+b"\n")
        return json.loads(s.makefile("rb").readline(32768))

def stdio():
    versions={"2024-11-05","2025-03-26","2025-06-18","2025-11-25"}
    lock=threading.Lock()
    slots=threading.BoundedSemaphore(6)
    def write(value):
        with lock:
            print(json.dumps(value,ensure_ascii=False),flush=True)
    def reply_call(base,a):
        try:
            try: reply=call(a.get("name"),a.get("arguments",{}))
            except (OSError,ValueError): reply={"error":"Abre la interfaz gráfica y habilita el control local"}
            r={"content":[{"type":"text","text":json.dumps(reply,ensure_ascii=False)}],"isError":"error" in reply}
            write({**base,"result":r})
        finally: slots.release()
    with ThreadPoolExecutor(max_workers=6) as pool:
        while raw:=sys.stdin.buffer.readline(32769):
            if len(raw)>32768:
                if raw[-1:]!=b"\n":
                    while raw and raw[-1:]!=b"\n":raw=sys.stdin.buffer.readline(32769)
                continue
            try:
                q=json.loads(raw)
                method=q.get("method")
                if "id" not in q:continue
                base={"jsonrpc":"2.0","id":q["id"]}
                a=q.get("params",{})
                if not isinstance(a,dict):
                    write({**base,"error":{"code":-32602,"message":"Parámetros inválidos"}});continue
                if method=="initialize":
                    v=a.get("protocolVersion")
                    r={"protocolVersion":v if isinstance(v,str) and v in versions else "2025-03-26","capabilities":{"tools":{}},"serverInfo":{"name":"Control visual IA","version":"0.1.1"}}
                elif method=="ping":r={}
                elif method=="tools/list":r={"tools":TOOLS}
                elif method=="tools/call":
                    if slots.acquire(blocking=False):pool.submit(reply_call,base,a)
                    else:write({**base,"error":{"code":-32000,"message":"Demasiadas peticiones concurrentes"}})
                    continue
                else:
                    write({**base,"error":{"code":-32601,"message":"Método no admitido"}});continue
                write({**base,"result":r})
            except (ValueError,TypeError,AttributeError):continue

if __name__=="__main__":stdio()
