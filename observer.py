#!/usr/bin/python -I
"""Privileged read-only activity detector. No grabbing, no event or key logs."""
import os, selectors, stat, time, sys
from pathlib import Path
import evdev
from evdev import ecodes as E

if os.geteuid()!=0 or len(sys.argv)!=1:
    sys.exit(2)
s=selectors.DefaultSelector()
s.register(0,selectors.EVENT_READ)
devices={}
def scan():
    actual=set()
    for p in Path("/sys/class/input").glob("event*"):
        real=str(p.resolve())
        if not real.startswith("/sys/devices/") or "/virtual/" in real: continue
        path="/dev/input/"+p.name
        actual.add(path)
        if path in devices:continue
        d=None
        try:
            d=evdev.InputDevice(path); c=d.capabilities()
            keys=c.get(E.EV_KEY,())
            if E.KEY_SPACE not in keys and E.BTN_LEFT not in keys and E.EV_REL not in c and E.BTN_TOUCH not in keys:
                d.close();continue
            s.register(d.fd,selectors.EVENT_READ,d);devices[path]=d
        except OSError:
            if d:d.close()
    for k in set(devices)-actual:
        drop(devices[k])
def drop(d):
    try:s.unregister(d.fd)
    except (OSError,KeyError,ValueError):pass
    devices.pop(d.path,None);d.close()
def signal(msg):
    print(msg,flush=True)
def main():
    scan()
    if not any(E.KEY_SPACE in d.capabilities().get(E.EV_KEY,()) for d in devices.values()):
        signal("UNAVAILABLE");return
    signal("READY")
    next_scan=0; last=0
    while True:
        now=time.monotonic()
        if now>=next_scan:
            scan(); next_scan=now+0.65
            if not any(E.KEY_SPACE in d.capabilities().get(E.EV_KEY,()) for d in devices.values()):
                signal("UNAVAILABLE");return
        activity=space=escape=False
        for key,_ in s.select(.05):
            if key.fd==0:
                if not os.read(0,64):return
                continue
            d=key.data
            try:
                for e in d.read():
                    if e.type==E.EV_KEY and e.code==E.KEY_ESC and e.value==1:escape=True
                    elif e.type==E.EV_KEY and e.code==E.KEY_SPACE and e.value==1:space=True
                    elif e.type in (E.EV_KEY,E.EV_REL,E.EV_ABS) and (e.type!=E.EV_REL or e.value):activity=True
            except BlockingIOError:pass
            except OSError:drop(d)
        now=time.monotonic()
        if escape:signal("ESCAPE");last=now
        elif space:signal("SPACE");last=now
        elif activity and now-last>=.045:signal("ACTIVITY");last=now
if __name__=="__main__":main()
