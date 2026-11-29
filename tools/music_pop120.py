import numpy as np, wave, sys
from scipy.signal import butter, sosfilt, fftconvolve
SR=44100
def env(n, a=0.002, d=0.2, s=0.0, r=0.05, length=None):
    t=np.arange(n)/SR
    e=np.where(t<a, t/a, np.exp(-(t-a)/max(d,1e-4))*(1-s)+s)
    if length is not None:
        rel=t>length; e[rel]*=np.exp(-(t[rel]-length)/r)
    return e
def lp(x,f,o=2): return sosfilt(butter(o,f/(SR/2),'low',output='sos'),x)
def hp(x,f,o=2): return sosfilt(butter(o,f/(SR/2),'high',output='sos'),x)
def bp(x,f1,f2): return sosfilt(butter(2,[f1/(SR/2),f2/(SR/2)],'band',output='sos'),x)
def saw(f,n,phase=0):
    t=np.arange(n)/SR; return 2*((t*f+phase)%1)-1
def mtof(m): return 440*2**((m-69)/12)
rng=np.random.default_rng(7)

def kick(n=int(0.35*SR)):
    t=np.arange(n)/SR; f=45+110*np.exp(-t*30)
    ph=2*np.pi*np.cumsum(f)/SR
    return np.sin(ph)*np.exp(-t*9)*1.0 + 0.3*np.exp(-t*200)*rng.standard_normal(n)*0.2
def clap(n=int(0.25*SR)):
    x=rng.standard_normal(n); x=bp(x,900,4000)
    t=np.arange(n)/SR; e=np.zeros(n)
    for o in (0,0.010,0.020): e+= (t>=o)*np.exp(-np.clip(t-o,0,None)*120)*0.6
    e+= (t>=0.03)*np.exp(-np.clip(t-0.03,0,None)*18)*0.5
    return x*e*1.2
def hat(n=int(0.05*SR), open_=False):
    if open_: n=int(0.22*SR)
    x=hp(rng.standard_normal(n),7000)
    t=np.arange(n)/SR
    return x*np.exp(-t*(14 if open_ else 70))*0.35
def pluck_chord(notes, n, bright=1.0):
    out=np.zeros(n)
    for m in notes:
        for det in (-0.12,0,0.12):
            out+=saw(mtof(m+det*0.1)*(1+det*0.003),n,rng.random())
    out/= (len(notes)*3)
    e=env(n,0.003,0.18)
    cut=800+3500*bright*np.exp(-np.arange(n)/SR*6)
    # time-varying LP approx: two-band mix
    a=lp(out,1200); b=lp(out,5000)
    w=np.clip((cut-1200)/3800,0,1)
    return (a*(1-w)+b*w)*e
def bass_note(m,n):
    f=mtof(m); t=np.arange(n)/SR
    x=np.sin(2*np.pi*f*t)+0.5*saw(f,n)
    return lp(x,600)*env(n,0.005,0.12,0.3,0.03,length=n/SR*0.7)*0.8
def lead_note(m,n):
    f=mtof(m); t=np.arange(n)/SR
    x=np.sign(np.sin(2*np.pi*f*t))*0.5+np.sin(2*np.pi*2*f*t)*0.3
    vib=1
    return lp(x,4000)*env(n,0.005,0.15,0.25,0.05,length=n/SR*0.8)*0.35

def place(buf,snd,pos,gain=1.0,pan=0.0):
    i=int(pos*SR); j=min(len(buf),i+len(snd))
    if i>=len(buf): return
    L=np.cos((pan+1)*np.pi/4); R=np.sin((pan+1)*np.pi/4)
    buf[i:j,0]+=snd[:j-i]*gain*L*1.414; buf[i:j,1]+=snd[:j-i]*gain*R*1.414

def reverb(x, secs=1.2, mix=0.18):
    n=int(secs*SR); ir=rng.standard_normal(n)*np.exp(-np.arange(n)/SR*4); ir=lp(ir,6000); ir/=np.sqrt((ir**2).sum())
    w=np.stack([fftconvolve(x[:,c],ir)[:len(x)] for c in (0,1)],1)
    return x*(1-mix)+w*mix

def make(bpm=120, bars=8, prog=((60,64,67),(55,59,62,67),(57,60,64),(53,57,60,65)),
         roots=(48,43,45,41), melody=None, out="track.wav", intro_bars=1):
    beat=60/bpm; bar=beat*4; T=bars*bar+1.0
    N=int(T*SR)
    drums=np.zeros((N,2)); music=np.zeros((N,2)); kicks=[]
    for b in range(bars):
        t0=b*bar; ci=b%len(prog); full=b>=intro_bars; last=b==bars-1
        # chords: rhythm stabs
        stabs=[0,0.75,1.5,2.5,3.0] if full else [0,1,2,3]
        for s in stabs:
            nl=int(beat*0.9*SR)
            c=pluck_chord(prog[ci], nl, bright=1.0 if full else 0.3)
            place(music,c,t0+s*beat,0.55 if full else 0.35, pan=-0.2)
            place(music,c,t0+s*beat+0.012,0.4 if full else 0.25, pan=0.25)
        if full:
            for k in range(4):
                place(drums,kick(),t0+k*beat,0.95); kicks.append(t0+k*beat)
            for k in (1,3): place(drums,clap(),t0+k*beat,0.7)
            for k in range(8):
                place(drums,hat(open_=(k%2==1 and k in (3,7))),t0+k*beat/2+(beat/2 if False else 0),0.5 if k%2 else 0.25,pan=0.3)
            for k in range(4):
                place(music,bass_note(roots[ci],int(beat/2*SR)),t0+k*beat+beat/2,0.7)
            if melody:
                for (st,dur,m) in melody[b%len(melody)]:
                    place(music,lead_note(m,int(dur*beat*SR)),t0+st*beat,0.55,pan=0.1)
        else:
            # riser into drop
            n=int(bar*SR); t=np.arange(n)/SR
            r=hp(rng.standard_normal(n),2000)*(t/bar)**3*0.07
            place(music,r,t0,1.0)
            for k in range(8): place(drums,hat(),t0+k*beat/2,0.15+0.2*k/8)
            # snare roll last beat
            for k in range(8): place(drums,clap()[:int(0.08*SR)],t0+3*beat+k*beat/8,0.15+0.06*k)
    # final hit
    end=bars*bar
    place(drums,kick(),end,1.0); 
    fin=pluck_chord(prog[0],int(1.0*SR),1.0); place(music,fin,end,0.6)
    # sidechain on music
    sc=np.ones(N)
    for k in kicks:
        i=int(k*SR); n=int(0.22*SR); j=min(N,i+n)
        sc[i:j]=np.minimum(sc[i:j],1-0.65*np.exp(-np.arange(j-i)/SR*14)[::-1][::-1]*np.linspace(1,0,j-i)**0.5)
    music*=sc[:,None]
    music=reverb(music,1.3,0.22)
    mix=drums+music
    mix=hp(mix.T,30).T if False else mix
    mix=np.tanh(mix/ (np.abs(mix).max()+1e-9)*1.6)
    mix/=np.abs(mix).max(); mix*=0.89
    # fade tail
    tail=int(0.6*SR); mix[-tail:]*=np.linspace(1,0,tail)[:,None]
    pcm=(mix*32767).astype(np.int16)
    with wave.open(out,'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    return T

if __name__=="__main__":
    # melody per bar (start_beat, dur_beats, midi)
    mel=[[(0,0.5,72),(0.5,0.5,74),(1,1,76),(2,0.5,74),(2.5,0.5,72),(3,1,74)],
         [(0,0.5,71),(0.5,0.5,72),(1,1,74),(2,1,79),(3,1,77)],
         [(0,0.5,72),(0.5,0.5,74),(1,1,76),(2,0.5,79),(2.5,0.5,77),(3,1,76)],
         [(0,1,77),(1,0.5,76),(1.5,0.5,74),(2,2,72)]]
    make(bars=8, melody=mel, out=sys.argv[1] if len(sys.argv)>1 else "track.wav")
