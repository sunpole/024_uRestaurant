"""Master original procedural previews, no third-party recordings."""
import io
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt, fftconvolve, resample_poly
from scipy.ndimage import maximum_filter1d, uniform_filter1d
import pyloudnorm as pyln
R=48000
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'uRestaurant_original_preview'/'game_48k_16bit'
TARGET=ROOT.parents[1]/'web'/'audio'/'original'
SETTINGS={
 'ui_click':(.09,.10,0,-19), 'order_new':(.22,.38,.045,-17),
 'order_claim':(.10,.12,0,-18), 'ingredient_add':(.12,.13,0,-18),
 'liquid_pour':(.13,.18,0,-18), 'refill':(.16,.22,0,-18),
 'heat_start':(.15,.20,0,-18), 'heat_ready':(.22,.35,.04,-17),
 'warning':(.10,.16,0,-17), 'order_success':(.24,.38,.06,-17),
 'error':(.09,.12,0,-17), 'shift_complete':(.28,.65,.065,-17),
}
CEILING=10**(-1.2/20)
METER=pyln.Meter(R)
def peak(x): return max(float(np.max(np.abs(x))),1e-12)
def db(x): return 20*np.log10(max(x,1e-12))
def true_peak(x): return peak(resample_poly(x,4,1,axis=0))
def filt(x,lo,hi): return sosfilt(butter(2,[lo,hi],fs=R,btype='bandpass',output='sos'),x,axis=0)
def loud(x):
    y=x.copy()
    for f in METER._filters.values():
        y=np.column_stack([f.apply_filter(y[:,c]) for c in range(y.shape[1])])
    power=np.mean(y*y,axis=1)
    n=min(len(power),round(.1*R))
    return db(np.sqrt(max(float(np.max(uniform_filter1d(power,n,mode='constant'))),1e-24)))
def room(tail,seed):
    rng=np.random.default_rng(seed); n=round(tail*R); t=np.arange(n)/R
    h=[]
    for c in range(2):
        ir=filt(rng.normal(size=n),280,6600)*np.exp(-7*t/tail)
        ir[:round(.018*R)]=0
        ir*=.38/max(np.linalg.norm(ir),1e-12)
        for delay,g in [(0.011+c*.003,.44),(.023-c*.003,.30),(.037+c*.004,.24),(.052-c*.004,.15)]:
            at=round(delay*R)
            if at<n: ir[at]+=g
        ir[-min(n,960):]*=np.linspace(1,0,min(n,960))
        h.append(ir)
    return np.column_stack(h)
def compressor(x):
    env=maximum_filter1d(np.max(np.abs(x),axis=1),size=241,mode='nearest')
    level=20*np.log10(np.maximum(env,1e-9)); over=np.maximum(level+12,0)
    gain=10**(-.5*over/20)
    gain=uniform_filter1d(gain,size=481,mode='nearest')
    return x*gain[:,None], -db(float(np.min(gain)))
def compressor_rms(x):
    power=np.mean(x*x,axis=1)
    env=np.sqrt(np.maximum(uniform_filter1d(power,1201,mode='nearest'),1e-18))
    over=20*np.log10(env)+20
    knee=6.0
    amount=np.where(over<=-knee/2,0,np.where(over>=knee/2,over,(over+knee/2)**2/(2*knee)))
    gain=10**(-(1-1/1.6)*amount/20)
    gain=uniform_filter1d(gain,size=1921,mode='nearest')
    return x*gain[:,None], -db(float(np.min(gain)))
def maximize(x,target):
    gain=10**((target-loud(x))/20)
    y=x*gain
    envelope=maximum_filter1d(np.max(np.abs(y),axis=1),size=481,mode='nearest')
    req=np.minimum(1,CEILING/np.maximum(envelope,1e-12))
    smooth=uniform_filter1d(req,size=241,mode='nearest')
    limit=np.minimum(req,smooth)
    y*=limit[:,None]
    tp=true_peak(y)
    if tp>CEILING: y*=CEILING/tp
    return y, db(gain), -db(float(np.min(limit)))
def process(x,settings,seed):
    wet,tail,reverse,target=settings
    x=filt(x,65,15500)
    ir=room(tail,seed)
    reverb=np.column_stack([fftconvolve(x,ir[:,c]) for c in range(2)])
    y=np.zeros_like(reverb);y[:len(x),:]=x[:,None];y+=wet*reverb
    if reverse:
        n=min(len(x),round(.15*R)); early=x[:n]
        rev=np.column_stack([fftconvolve(early,ir[:,c])[:n][::-1] for c in range(2)])
        rev*=np.sin(np.linspace(0,np.pi,n))[:,None]**2
        rev*=reverse*peak(x)/peak(rev)
        y[:n]+=rev
    y,gr1=compressor(y)
    y,gr2=compressor_rms(y)
    y[:48]*=np.linspace(0,1,48)[:,None]
    y[-960:]*=np.linspace(1,0,960)[:,None]
    y,gain,gr=maximize(y,target)
    return y,gain,gr,gr1,gr2
if __name__ == '__main__':
    TARGET.mkdir(parents=True,exist_ok=True)
    for i,(key,settings) in enumerate(SETTINGS.items()):
        x,sr=sf.read(SOURCE/(key+'.wav'))
        assert sr==R and x.ndim==1 and np.isfinite(x).all()
        y,*_=process(x,settings,1000+i)
        assert np.isfinite(y).all() and true_peak(y)<=CEILING+1e-8
        sf.write(TARGET/(key+'.wav'),y,R,format='WAV',subtype='PCM_16')
        print(key, len(y), db(true_peak(y)))
