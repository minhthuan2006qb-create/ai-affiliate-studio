import subprocess, numpy as np, wave, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter
SRC="/mnt/user-data/uploads/1cbeacd3-1000023788.mp4"
MONT="/usr/share/fonts/truetype/google-fonts/ofl/montserrat/Montserrat[wght].ttf"
W,H=720,1280; FPS=30
def run(c): subprocess.run(c,check=True)
def F(sz,w='Black'):
    f=ImageFont.truetype(MONT,sz); f.set_variation_by_name(w); return f

# ---------- pieces with speed curve ----------
def piece(t0,dur,speed,out,slow=False):
    vf=f"setpts={1/speed}*PTS"
    if slow: vf+=",minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:vsbmc=1"
    vf+=",fps=30,scale=720:1280"
    run(["ffmpeg","-nostdin","-v","error","-y","-ss",f"{t0}","-t",f"{dur}","-i",SRC,"-an","-vf",vf,"-c:v","libx264","-preset","veryfast","-crf","14",out])
def concat(files,out):
    open("c.txt","w").write("".join(f"file '{f}'\n" for f in files))
    run(["ffmpeg","-nostdin","-v","error","-y","-f","concat","-safe","0","-i","c.txt","-c","copy",out])

# ---------- per-segment FX ----------
def fx(inp,out,D,tin,tout):
    # base: slow cinematic push-in + framing zoom, plus transition-in / transition-out effects
    z=f"(1.07+0.03*t/{D})"
    zin={"glow":"0","whip":"0","zoom":f"0.35*max(0,1-t/0.18)","glitch":"0","spin":f"0.25*max(0,1-t/0.2)","none":"0"}[tin]
    zout={"glow":"0","whip":"0","zoom":f"0.35*max(0,(t-{D-0.15})/0.15)","glitch":"0","spin":f"0.25*max(0,(t-{D-0.18})/0.18)","none":"0"}[tout]
    Z=f"({z}+{zin}+{zout})"
    xin={"whip":f"-300*max(0,1-t/0.14)"}.get(tin,"0")
    xout={"whip":f"300*max(0,(t-{D-0.12})/0.12)"}.get(tout,"0")
    f=[f"scale=w='trunc(720*{Z}/2)*2':h=-2:eval=frame",
       f"crop=720:1280:x='(in_w-720)/2+({xin})+({xout})':y='(in_h-1280)/2'"]
    # blur windows
    if tin in("whip",): f.append("avgblur=sizeX=45:sizeY=1:enable='lt(t,0.14)'")
    if tout in("whip",): f.append(f"avgblur=sizeX=45:sizeY=1:enable='gt(t,{D-0.12})'")
    if tin in("zoom","spin"): f.append("gblur=sigma=14:enable='lt(t,0.12)'")
    if tout in("zoom","spin"): f.append(f"gblur=sigma=14:enable='gt(t,{D-0.1})'")
    if tin=="spin": f.append("rotate=a='-0.35*max(0,1-t/0.2)':fillcolor=white")
    if tout=="spin": f.append(f"rotate=a='0.35*max(0,(t-{D-0.18})/0.18)':fillcolor=white")
    if tin=="glitch":
        f.append("rgbashift=rh=-18:bh=18:gv=6:enable='lt(t,0.2)'")
        f.append("noise=alls=35:allf=t:enable='lt(t,0.2)'")
        f.append("eq=brightness=0.25:enable='between(t,0.03,0.06)+between(t,0.12,0.15)'")
    if tout=="glitch":
        f.append(f"rgbashift=rh=18:bh=-18:enable='gt(t,{D-0.15})'")
    # glow (bloom to white)
    br=[]
    if tin=="glow": br.append("0.7*max(0,1-t/0.22)")
    if tout=="glow": br.append(f"0.7*max(0,(t-{D-0.15})/0.15)")
    gb="+".join(br) if br else "0"
    f.append(f"eq=contrast=1.06:saturation=1.08:gamma_r=1.02:gamma_b=0.97:brightness='0.01+{gb}':eval=frame")
    f.append("vignette=angle=PI/5")
    f.append("format=yuv420p")
    open("fx.txt","w").write(",".join(f))
    run(["ffmpeg","-nostdin","-v","error","-y","-i",inp,"-filter_script:v","fx.txt","-r","30","-c:v","libx264","-preset","veryfast","-crf","15",out])

# ---------- text overlays ----------
def shadow_text(im,xy,text,font,fill,sh=(0,0,0,150),blur=6,off=(0,4)):
    layer=Image.new('RGBA',im.size,(0,0,0,0)); d=ImageDraw.Draw(layer)
    d.text((xy[0]+off[0],xy[1]+off[1]),text,font=font,fill=sh); layer=layer.filter(ImageFilter.GaussianBlur(blur))
    im.alpha_composite(layer); ImageDraw.Draw(im).text(xy,text,font=font,fill=fill)
def hook_png(top,hi,out):
    im=Image.new('RGBA',(W,H),(0,0,0,0)); d=ImageDraw.Draw(im)
    f1=F(50,'ExtraBold'); f2=F(86,'Black')
    tw=d.textlength(top,font=f1); shadow_text(im,((W-tw)/2,170),top,f1,(255,255,255,255))
    sz2=86
    while d.textlength(hi,font=f2)>W-110: sz2-=4; f2=F(sz2,'Black')
    tw2=d.textlength(hi,font=f2); x=(W-tw2)/2; y=240
    d.rounded_rectangle([x-24,y-6,x+tw2+24,y+sz2+14],radius=22,fill=(255,92,141,240))
    d.text((x,y),hi,font=f2,fill=(255,255,255,255))
    im.save(out)
def look_png(n,tip,out):
    im=Image.new('RGBA',(W,H),(0,0,0,0)); d=ImageDraw.Draw(im)
    f=F(26,'Bold'); shadow_text(im,(44,150),"OUTFIT",f,(255,255,255,235))
    f2=F(72,'Black'); shadow_text(im,(40,178),f"0{n}",f2,(255,255,255,255))
    d.line([(44,268),(124,268)],fill=(255,92,141,255),width=5)
    f3=F(34,'Bold'); 
    while d.textlength(tip,font=f3)>W-140: f3=F(f3.size-2,'Bold')
    tw=d.textlength(tip,font=f3); x=(W-tw)/2; y=905
    d.rounded_rectangle([x-26,y-16,x+tw+26,y+f3.size+20],radius=40,fill=(255,255,255,240))
    d.text((x,y),tip,font=f3,fill=(25,25,25,255))
    im.save(out)

# ---------- ending: polaroid freeze + grid ----------
def grab(t,out):
    run(["ffmpeg","-nostdin","-v","error","-y","-ss",f"{t}","-i",SRC,"-frames:v","1",out])
def polaroid(frame,out):
    bg=Image.open(frame).convert('RGB').resize((W,H)).filter(ImageFilter.GaussianBlur(25))
    bg=Image.blend(bg,Image.new('RGB',(W,H),(255,255,255)),0.25)
    ph=Image.open(frame).convert('RGB').resize((W,H)); ph=ph.crop((60,120,660,1180)).resize((520,920))
    card=Image.new('RGB',(560,1040),(255,255,255)); card.paste(ph,(20,20))
    d=ImageDraw.Draw(card); f=F(40,'ExtraBold'); t="OOTD ✓".replace("✓","")+"of the day"
    t="outfit of the day"; tw=d.textlength(t,font=F(34,'Bold')); d.text(((560-tw)/2,965),t,font=F(34,'Bold'),fill=(40,40,40))
    card=card.convert('RGBA').rotate(-4,expand=True)
    sh=Image.new('RGBA',bg.size,(0,0,0,0)); 
    bgA=bg.convert('RGBA'); cx=(W-card.width)//2; cy=(H-card.height)//2+20
    shadow=Image.new('RGBA',card.size,(0,0,0,120)); sh.paste(shadow,(cx+10,cy+16),card.split()[3] if card.mode=='RGBA' else None); sh=sh.filter(ImageFilter.GaussianBlur(14))
    bgA.alpha_composite(sh); bgA.alpha_composite(card,(cx,cy)); bgA.convert('RGB').save(out)
def grid(frames,out,question):
    im=Image.new('RGB',(W,H),(250,244,246)); d=ImageDraw.Draw(im)
    cw,ch=330,560; pos=[(20,30),(370,30),(20,610),(370,610),(20,1190-560-0)]
    pos=[(20,40),(370,40),(20,640),(370,640)]
    # 5 looks: 2x2 + one centered? use 3 rows of smaller cells
    cw,ch=218,388; xs=[18,251,484]; ys=[150,560]
    cells=[(xs[0],ys[0]),(xs[1],ys[0]),(xs[2],ys[0]),(xs[0]+116,ys[1]),(xs[1]+116,ys[1])]
    f=F(30,'Black')
    for i,(fr,(x,y)) in enumerate(zip(frames,cells)):
        ph=Image.open(fr).convert('RGB').resize((W,H)).crop((70,110,650,1140)).resize((cw,ch))
        im.paste(ph,(x,y)); d.rounded_rectangle([x+8,y+8,x+56,y+56],radius=24,fill=(255,92,141))
        t=str(i+1); tw=d.textlength(t,font=f); d.text((x+32-tw/2,y+13),t,font=f,fill=(255,255,255))
    fq=F(52,'Black'); tw=d.textlength(question,font=fq); d.text(((W-tw)/2,1000),question,font=fq,fill=(30,30,30))
    fs=F(30,'Bold'); s="Comment số bạn chọn nha 👇".replace(" 👇","")
    tw=d.textlength(s,font=fs); d.text(((W-tw)/2,1075),s,font=fs,fill=(255,92,141))
    ft=F(40,'Black'); tw=d.textlength("CHỌN 1 OUTFIT",font=ft); d.text(((W-tw)/2,70),"CHỌN 1 OUTFIT",font=ft,fill=(30,30,30))
    im.save(out)

# ---------- SFX ----------
SR=44100
def wav(name,x):
    x=np.clip(x,-1,1); pcm=(np.stack([x,x],1)*32767).astype(np.int16)
    with wave.open(name,'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
def sfx():
    r=np.random.default_rng(3); t=lambda d: np.arange(int(d*SR))/SR
    n=r.standard_normal(int(0.35*SR)); tt=t(0.35)
    from scipy.signal import butter,sosfilt
    whoosh=sosfilt(butter(2,[800/(SR/2),6000/(SR/2)],'band',output='sos'),n)*np.sin(np.pi*tt/0.35)**2*0.8; wav("whoosh.wav",whoosh)
    tg=t(0.3); riser=sosfilt(butter(2,3000/(SR/2),'high',output='sos'),r.standard_normal(len(tg)))*(tg/0.3)**2*0.6; wav("riser.wav",riser)
    tq=t(0.22); gl=np.sign(np.sin(2*np.pi*(200+3000*r.random(len(tq)))*tq))*0.15*(r.random(len(tq))>0.5); gl=gl*np.exp(-tq*6); wav("glitch.wav",gl)
    tc=t(0.12); click=np.zeros(len(tc)); 
    for o in (0,0.045):
        i=int(o*SR); m=int(0.012*SR); click[i:i+m]+=r.standard_normal(m)*np.exp(-np.arange(m)/SR*400)*0.9
    wav("shutter.wav",click)
    tp=t(0.15); pop=np.sin(2*np.pi*(600+900*np.exp(-tp*30))*tp)*np.exp(-tp*25)*0.7; wav("pop.wav",pop)
    tb=t(0.6); boom=np.sin(2*np.pi*(40+70*np.exp(-tb*20))*tb)*np.exp(-tb*5)*0.9; wav("boom.wav",boom)
