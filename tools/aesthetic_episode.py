import subprocess, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter
def run(c): subprocess.run(c,check=True)
LORA="/usr/share/fonts/truetype/google-fonts/Lora-Italic-Variable.ttf"
MONT="/usr/share/fonts/truetype/google-fonts/ofl/montserrat/Montserrat[wght].ttf"
W,H=720,1280
def txt(lines,out,y0):
    im=Image.new('RGBA',(W,H),(0,0,0,0)); y=y0
    for t,font,sz,sp in lines:
        f=ImageFont.truetype(font,sz)
        if font==MONT: f.set_variation_by_name('Medium')
        d=ImageDraw.Draw(im); tw=d.textlength(t,font=f); x=(W-tw)/2
        sh=Image.new('RGBA',(W,H),(0,0,0,0)); ImageDraw.Draw(sh).text((x,y+3),t,font=f,fill=(0,0,0,160)); im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(7)))
        ImageDraw.Draw(im).text((x,y),t,font=f,fill=(255,255,255,250)); y+=sp
    im.save(out)
def episode(src,starts,title,sub,o1,o2,endt,music,out,fadewhite_at=3):
    for i,s in enumerate(starts):
        run(["ffmpeg","-nostdin","-v","error","-y","-ss",str(s),"-t","3.2","-i",src,"-an","-vf",
            "setpts=1.156*PTS,minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:vsbmc=1,scale=720:1280,"
            "curves=all='0/0.05 0.5/0.52 1/0.96',colorbalance=rs=0.04:gs=0.01:bs=-0.05:rh=0.03:bh=-0.03,eq=saturation=0.92:contrast=0.98,"
            "noise=alls=7:allf=t+u,vignette=angle=PI/4.5,format=yuv420p","-t","3.7","-r","30","-c:v","libx264","-preset","veryfast","-crf","16",f"q{i}.mp4"])
    txt([(title,LORA,66,84),(sub,MONT,24,0)],"t_title.png",250)
    txt([(o1,LORA,40,52),(o2,LORA,40,0)],"t_outfit.png",960)
    txt([(endt,LORA,44,0)],"t_end.png",300)
    X=0.6; D=3.7; ins=[]
    for i in range(6): ins+=["-i",f"q{i}.mp4"]
    ins+=["-i",music,"-loop","1","-i","t_title.png","-loop","1","-i","t_outfit.png","-loop","1","-i","t_end.png"]
    fc=""; prev="0:v"; off=0
    for i in range(1,6):
        off+=D-X; tr="fadewhite" if i==fadewhite_at else "fade"
        fc+=f"[{prev}][{i}:v]xfade=transition={tr}:duration={X}:offset={off:.2f}[x{i}];"; prev=f"x{i}"
    total=off+D
    fc+="[7:v]format=rgba,fade=in:st=0.3:d=0.6:alpha=1,fade=out:st=3.0:d=0.5:alpha=1[t1];"
    fc+="[8:v]format=rgba,fade=in:st=9.4:d=0.6:alpha=1,fade=out:st=12.6:d=0.5:alpha=1[t2];"
    fc+=f"[9:v]format=rgba,fade=in:st={total-3.4:.2f}:d=0.7:alpha=1[t3];"
    fc+=f"[{prev}][t1]overlay=0:0:enable='lt(t,3.6)':shortest=1[y1];[y1][t2]overlay=0:0:enable='between(t,9.3,13.2)':shortest=1[y2];[y2][t3]overlay=0:0:enable='gte(t,{total-3.5:.2f})':shortest=1,fade=out:st={total-0.8:.2f}:d=0.8,format=yuv420p[v];"
    fc+=f"[6:a]atrim=0:{total:.2f},volume=0.8,afade=out:st={total-1.5:.2f}:d=1.5[a]"
    run(["ffmpeg","-nostdin","-v","error","-y",*ins,"-filter_complex",fc,"-map","[v]","-map","[a]","-t",f"{total:.2f}",
     "-c:v","libx264","-preset","veryfast","-crf","19","-pix_fmt","yuv420p","-r","30","-c:a","aac","-b:a","192k","-movflags","+faststart",out])
if __name__=="__main__":
    episode("/mnt/user-data/uploads/85336958-1000023801.mp4",[1.0,16.0,22.5,31.5,42.0,50.3],
      "một ngày ở Hà Nội","TẬP 2 · OUTFIT MÙA ĐÔNG","áo dạ xám · khăn caro đỏ","chân váy xếp ly đen · bốt da",
      "Hà Nội vào đông, lưu lại nhé","soft.wav","/home/claude/out/haphoido_hanoi_aesthetic.mp4",fadewhite_at=4)
