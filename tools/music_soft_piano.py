import numpy as np, wave
from scipy.signal import butter, sosfilt, fftconvolve
SR=44100; rng=np.random.default_rng(23)
def mtof(m): return 440*2**((m-69)/12)
def piano(m,dur,vel=0.5):
    n=int(dur*SR); t=np.arange(n)/SR; f=mtof(m)
    x=sum(a*np.sin(2*np.pi*f*k*t)*np.exp(-t*(1.2+k*0.9)) for k,a in [(1,1),(2,0.45),(3,0.2),(4,0.1)])
    att=np.minimum(1,t/0.006); return x*att*vel
def place(buf,s,pos,pan=0):
    i=int(pos*SR)
    if i>=len(buf): return
    j=min(len(buf),i+len(s)); L=np.cos((pan+1)*np.pi/4); R=np.sin((pan+1)*np.pi/4)
    buf[i:j,0]+=s[:j-i]*L*1.4; buf[i:j,1]+=s[:j-i]*R*1.4
T=20.0; N=int(T*SR); mus=np.zeros((N,2)); bpm=70; beat=60/bpm; bar=beat*4
chords=[(57,60,64,67),(50,53,57,60),(55,59,62,65),(48,52,55,59)]
bass=[45,38,43,36]
mel=[[(0,1,72),(1,1,76),(2,2,74)],[(0,1.5,72),(1.5,0.5,69),(2,2,69)],[(0,1,71),(1,1,74),(2,2,77)],[(0,1,76),(1,1,74),(2,2,72)]]
for b in range(int(T/bar)+1):
    t0=b*bar; c=chords[b%4]
    for k,m in enumerate(c): place(mus,piano(m,bar*1.2,0.16),t0+k*0.03,pan=-0.3+0.2*k)
    for s in (0,2): place(mus,piano(c[1]+12,beat*1.5,0.09),t0+s*beat+beat*0.5,pan=0.3)
    place(mus,piano(bass[b%4],bar,0.35),t0)
    if b>=1:
        for st,du,m in mel[b%4]: place(mus,piano(m,du*beat*1.5,0.22),t0+st*beat,pan=0.1)
# soft brush beat
for b in range(int(T/beat)):
    if b>=4:
        n=int(0.06*SR); h=sosfilt(butter(2,6000/(SR/2),'high',output='sos'),rng.standard_normal(n))*np.exp(-np.arange(n)/SR*60)*0.05
        place(mus,h,b*beat+beat/2,pan=0.4)
        if b%2==0:
            n=int(0.3*SR); t=np.arange(n)/SR; k=np.sin(2*np.pi*(50+40*np.exp(-t*25))*t)*np.exp(-t*8)*0.25; place(mus,k,b*beat)
# vinyl crackle
cr=(rng.random(N)>0.9993)*rng.standard_normal(N)*0.25; cr=sosfilt(butter(2,2000/(SR/2),'high',output='sos'),cr)
hiss=sosfilt(butter(2,[3000/(SR/2),9000/(SR/2)],'band',output='sos'),rng.standard_normal(N))*0.006
mus[:,0]+=cr+hiss; mus[:,1]+=cr+hiss
ir=rng.standard_normal(int(2.2*SR))*np.exp(-np.arange(int(2.2*SR))/SR*2.5); ir=sosfilt(butter(2,5000/(SR/2),'low',output='sos'),ir); ir/=np.sqrt((ir**2).sum())
wet=np.stack([fftconvolve(mus[:,c],ir)[:N] for c in (0,1)],1); mix=mus*0.7+wet*0.45
mix=sosfilt(butter(2,9000/(SR/2),'low',output='sos'),mix,axis=0)
fi=int(1.0*SR); mix[:fi]*=np.linspace(0,1,fi)[:,None]; fo=int(2.0*SR); mix[-fo:]*=np.linspace(1,0,fo)[:,None]
mix/=np.abs(mix).max(); mix*=0.85
with wave.open("soft.wav","wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((mix*32767).astype(np.int16).tobytes())
