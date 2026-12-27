"""Stands in for the real soundcard module, so that the window can be tested without audio devices."""
import time, sys, numpy as np
from test_soundmacro import scene
SR=48000
class Rec:
    def __init__(s): s.x=scene([(1.5,1046,.4),(3.5,622,.4),(5.5,1046,.4)],9); s.i=0
    def __enter__(s): s.t=time.time(); return s
    def __exit__(s,*a): return False
    def record(s,numframes):
        d=np.take(s.x,range(s.i,s.i+numframes),mode='wrap'); s.i+=numframes
        time.sleep(max(0,s.t+s.i/SR-time.time())); return np.stack([d,d],1)
class Mic:
    def __init__(s,n,l): s.name=n; s.isloopback=l; s.id=n
    def recorder(s,samplerate): return Rec()
PLAYED=[]
class Spk:
    def __init__(s,n): s.name=n
    def play(s,x,samplerate): PLAYED.append(s.name)
def default_speaker(): return Spk('Speakers (Realtek)')
def all_speakers(): return [Spk('Headset (HyperX)'),Spk('Speakers (Realtek)')]
def all_microphones(include_loopback=False): return [Mic('Microphone (HyperX)',False),Mic('Speakers (Realtek)',True)]
