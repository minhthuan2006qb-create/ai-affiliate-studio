import velocity_fx as pro, subprocess, sys, json
from velocity_fx import *
def build(src,hook,looks,trans,tips,hooktxt,grid_t,freeze_t,music,out,question="Bạn chọn số mấy?"):
    pro.SRC=src
    sfx()
    piece(hook,1.2,1.0,"h1.mp4"); piece(hook+1.2,0.5,0.625,"h2.mp4",slow=True); concat(["h1.mp4","h2.mp4"],"hook_raw.mp4")
    for i,a in enumerate(looks):
        piece(a,0.8,2.0,f"a{i}.mp4"); piece(a+0.8,0.6,0.6,f"b{i}.mp4",slow=True); piece(a+1.4,0.6,1.0,f"c{i}.mp4")
        concat([f"a{i}.mp4",f"b{i}.mp4",f"c{i}.mp4"],f"l{i}_raw.mp4")
    raws=["hook_raw.mp4"]+[f"l{i}_raw.mp4" for i in range(5)]
    ins_=["none"]+trans; outs_=trans+["none"]
    segs=[]
    for i,f in enumerate(raws):
        fx(f,f"t{i}.mp4",2.0,ins_[i],outs_[i])
        run(["ffmpeg","-nostdin","-v","error","-y","-i",f"t{i}.mp4","-frames:v","60","-c","copy",f"s{i}.mp4"]); segs.append(f"s{i}.mp4")
    grab(freeze_t,"freeze.png"); polaroid("freeze.png","polaroid.png")
    fr=[]
    for i,t in enumerate(grid_t): grab(t,f"g{i}.png"); fr.append(f"g{i}.png")
    grid(fr,"grid.png",question)
    run(["ffmpeg","-nostdin","-v","error","-y","-loop","1","-t","0.7","-i","polaroid.png","-vf","scale=w='trunc(720*(1.08-0.08*min(t/0.25\\,1))/2)*2':h=-2:eval=frame,crop=720:1280,eq=brightness='0.6*max(0\\,1-t/0.1)':eval=frame,fps=30,format=yuv420p","-frames:v","21","-c:v","libx264","-preset","veryfast","-crf","15","pol.mp4"])
    run(["ffmpeg","-nostdin","-v","error","-y","-loop","1","-t","2.3","-i","grid.png","-vf","scale=w='trunc(720*(1.0+0.04*t/2.3)/2)*2':h=-2:eval=frame,crop=720:1280,fps=30,format=yuv420p","-frames:v","69","-c:v","libx264","-preset","veryfast","-crf","15","grid.mp4"])
    concat(segs+["pol.mp4","grid.mp4"],"body.mp4")
    hook_png(hooktxt[0],hooktxt[1],"hook.png")
    for i,t in enumerate(tips): look_png(i+1,t,f"look{i+1}.png")
    # sfx timing by transition type
    snd={"glow":("riser.wav",1.72),"whip":("whoosh.wav",1.82),"zoom":("whoosh.wav",1.85),"glitch":("glitch.wav",2.0),"spin":("whoosh.wav",1.8)}
    sfxl=[("boom.wav",0.0,0.8)]
    for k,tr in enumerate(trans):
        f,o=snd[tr]; sfxl.append((f,2*k+o,0.6))
    sfxl+= [("shutter.wav",12.0,0.9),("pop.wav",12.72,0.8)]
    ins=["-i","body.mp4","-i",music,"-loop","1","-i","hook.png"]
    for n in range(1,6): ins+=["-loop","1","-i",f"look{n}.png"]
    for f,_,_ in sfxl: ins+=["-i",f]
    fc="[2:v]format=rgba,fade=in:st=0:d=0.25:alpha=1,fade=out:st=1.75:d=0.15:alpha=1[h];[0:v][h]overlay=0:'if(lt(t,0.3),40-133*t,0)':enable='lt(t,2)':shortest=1[a0];"
    cur="a0"
    for n in range(1,6):
        a=2*n; b=a+2
        fc+=f"[{2+n}:v]format=rgba,fade=in:st={a+0.12}:d=0.2:alpha=1,fade=out:st={b-0.12}:d=0.1:alpha=1[o{n}];"
        fc+=f"[{cur}][o{n}]overlay=0:'if(between(t,{a+0.12},{a+0.35}),30-130*(t-{a+0.12}),0)':enable='between(t,{a},{b})':shortest=1[a{n}];"; cur=f"a{n}"
    fc+=f"[{cur}]format=yuv420p[v];"
    mix="[1:a]volume=0.95[m];"; lab="[m]"
    for k,(f,t,g) in enumerate(sfxl):
        ms=int(t*1000); mix+=f"[{8+k}:a]adelay={ms}|{ms},volume={g}[x{k}];"; lab+=f"[x{k}]"
    mix+=f"{lab}amix=inputs={1+len(sfxl)}:normalize=0:duration=first,alimiter=limit=0.95[aout]"
    run(["ffmpeg","-nostdin","-v","error","-y",*ins,"-filter_complex",fc+mix,"-map","[v]","-map","[aout]","-t","15",
      "-c:v","libx264","-preset","veryfast","-crf","19","-pix_fmt","yuv420p","-r","30","-c:a","aac","-b:a","192k","-movflags","+faststart",out])
