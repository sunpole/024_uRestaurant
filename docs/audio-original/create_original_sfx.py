"""Procedural synthesis, no external recordings."""
from pathlib import Path
import numpy as np
from scipy.signal import butter,sosfilt
import wave,zipfile
R=48000
rng=np.random.default_rng(20261214)
root=Path(__file__).parent
out=root/'uRestaurant_original_preview'/'game_48k_16bit';out.mkdir(parents=True,exist_ok=True)
def time(d):return np.arange(round(d*R))/R
def tone(d,f,tau=.12,h=(1,.2,.08)):
 t=time(d);return sum(a*np.sin(2*np.pi*f*(i+1)*t) for i,a in enumerate(h))*np.exp(-t/tau)*np.minimum(1,t/.004)
def metal(d,f,tau=.25):
 t=time(d);return sum(a*np.sin(2*np.pi*f*r*t)*np.exp(-t/(tau/(1+i*.7))) for i,(r,a) in enumerate([(1,1),(2.38,.38),(3.73,.19),(5.12,.08)]))*np.minimum(1,t/.002)
def noise(d,lo,hi):
 t=time(d);x=sosfilt(butter(2,[lo,hi],btype='bandpass',fs=R,output='sos'),rng.normal(size=len(t)));return x/(max(np.max(np.abs(x)),1e-8))
def put(x,y,at):
 i=round(at*R);n=min(len(y),len(x)-i);x[i:i+n]+=y[:n]
def canvas(d):return np.zeros(round(d*R))
def save(key,x):
 n=min(round(.025*R),len(x)//4);x[-n:]*=np.linspace(1,0,n);x[:min(96,n)]*=np.linspace(0,1,min(96,n));x*=.68/max(np.max(np.abs(x)),1e-8)
 with wave.open(str(out/(key+'.wav')),'wb') as w:w.setparams((1,2,R,0,'NONE','not compressed'));w.writeframes(np.rint(x*32767).astype('<i2').tobytes())
t=time(.18);save('ui_click',.6*tone(.18,720,.028,(1,.13))+.3*noise(.18,700,4600)*np.exp(-t/.012))
save('order_new',metal(1.05,1046,.31))
t=time(.22);save('order_claim',.8*noise(.22,900,5200)*np.exp(-t/.055)*(0.55+.45*np.sin(2*np.pi*17*t)**2)+.18*tone(.22,430,.035))
t=time(.28);save('ingredient_add',.7*tone(.28,140,.035,(1,.25,.06))+.5*noise(.28,190,1300)*np.exp(-t/.055))
t=time(.8);x=.65*noise(.8,350,4900)*np.sin(np.pi*t/.8)**.7*(.7+.3*np.sin(2*np.pi*23*t));
for at in np.linspace(.035,.68,24):
 d=.048;tt=time(d);f=rng.uniform(420,1450);put(x,.10*np.sin(2*np.pi*(f*tt+1800*tt**2))*np.exp(-tt/.012),float(at))
save('liquid_pour',x)
x=canvas(.64);put(x,.4*metal(.45,270,.08),.02);put(x,.7*metal(.40,410,.10),.17);put(x,.22*noise(.3,400,2800)*np.exp(-time(.3)/.055),.20);save('refill',x)
x=canvas(.58);put(x,.4*tone(.14,500,.024),.015);put(x,.4*tone(.14,380,.026),.10);t=time(.43);put(x,.55*noise(.43,450,5600)*np.sin(np.pi*t/.43)**1.5,.12);save('heat_start',x)
x=canvas(1.05);put(x,metal(.82,784,.25),0);put(x,.85*metal(.75,1174.66,.25),.19);save('heat_ready',x)
x=canvas(.55);put(x,tone(.24,330,.08,(1,.25,.08)),0);put(x,.8*tone(.29,277.18,.09,(1,.2,.06)),.22);save('warning',x)
x=canvas(1.1);put(x,.45*noise(.20,450,3500)*np.exp(-time(.20)/.035),0);put(x,.9*metal(.75,1318.51,.19),.08);put(x,.75*metal(.7,1760,.21),.22);save('order_success',x)
t=time(.38);save('error',tone(.38,185,.09,(1,.25,.12))*(.8+.2*np.sin(2*np.pi*15*t)))
x=canvas(3.1)
for at,f in [(0,523.25),(.28,659.25),(.56,783.99),(.91,880),(1.18,783.99),(1.48,1046.5)]:put(x,.65*tone(1.2,f,.27,(1,.18,.06)),at)
for f in [261.63,329.63,392,523.25]:put(x,.24*tone(1.5,f,.45,(1,.17,.04)),1.48)
save('shift_complete',x)
