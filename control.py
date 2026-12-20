import math, threading, time

class Gate:
    def __init__(self):
        self.until = self.pause = 0.0
        self.active = self.cancelled = False
    def arm(self, now, lifetime=600):
        self.until = math.inf if lifetime is None else now + lifetime
    def is_armed(self, now):
        return now < self.until
    def disarm(self):
        self.until = 0.0
        self.cancelled = self.active
    def start(self, now):
        if not self.is_armed(now) or self.active:
            raise PermissionError("Control local desactivado o ya hay una acción")
        self.active = True
        self.cancelled = False
    def user(self, now, space=False):
        self.pause = now + 3.0
        if self.active and space:
            self.cancelled = True
            return True
        return False
    def state(self, now):
        if not self.active:
            return "idle"
        if self.cancelled or not self.is_armed(now):
            return "cancelled"
        return "paused" if now < self.pause else "running"
    def finish(self):
        self.active = self.cancelled = False

class Side:
    def __init__(self, tool, args):
        self.tool, self.args = tool,args
        self.done = threading.Event()
        self.result = None
        self.deadline = time.monotonic() + 45
        self.abandoned = False
    def abandon(self):
        self.abandoned = True
    def live(self):
        return not self.abandoned and time.monotonic() < self.deadline
    def reply(self, **value):
        self.result = value
        self.done.set()

def integer(a, key):
    x = a.get(key)
    if type(x) is not int:
        raise ValueError(f"{key} debe ser un entero")
    return x

def plan(tool, a, pos, w, h):
    if tool == "mover":
        x,y = integer(a,"x"),integer(a,"y")
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError("Fuera de la pantalla autorizada")
        n=max(1,min(60,math.ceil(math.dist(pos,(x,y))/14)))
        return [("motion",round(pos[0]+(x-pos[0])*i/n),round(pos[1]+(y-pos[1])*i/n)) for i in range(1,n+1)]
    if tool == "mover_relativo":
        x,y = integer(a,"dx"),integer(a,"dy")
        if abs(x)>1200 or abs(y)>1200: raise ValueError("Desplazamiento excesivo")
        n=max(1,min(60,math.ceil(math.hypot(x,y)/14)))
        return [("relative",x/n,y/n)]*n
    if tool == "escribir":
        t=a.get("texto")
        if not isinstance(t,str) or not 1<=len(t)<=240 or any(not c.isprintable() for c in t):
            raise ValueError("Entre 1 y 240 caracteres imprimibles, sin saltos de línea")
        return [("text",c) for c in t]
    if tool=="clic":
        b={"izquierdo":272,"derecho":273,"central":274}.get(a.get("boton","izquierdo"))
        if b is None: raise ValueError("Botón inválido")
        return [("button",b)]
    if tool=="tecla":
        k={"Intro":0xff0d,"Tab":0xff09,"Escape":0xff1b,"Retroceso":0xff08,"Suprimir":0xffff,"Izquierda":0xff51,"Arriba":0xff52,"Derecha":0xff53,"Abajo":0xff54,"Inicio":0xff50,"Fin":0xff57}.get(a.get("tecla"))
        if k is None: raise ValueError("Tecla no admitida")
        return [("keysym",k)]
    raise ValueError("Acción no admitida")
