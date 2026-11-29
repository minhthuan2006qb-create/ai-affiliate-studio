from PIL import Image, ImageDraw, ImageFont, ImageFilter
MONT="/usr/share/fonts/truetype/google-fonts/ofl/montserrat/Montserrat[wght].ttf"
W,H=1080,1920; PINK=(255,92,141)
def F(sz,w='Black'):
    f=ImageFont.truetype(MONT,sz); f.set_variation_by_name(w); return f
U="/mnt/user-data/uploads/"
src={"cafe":U+"2b2186a5-image.webp","blazer":U+"928b1bf9-image.webp","sweater":U+"4dc1d2f2-image.webp",
     "silk":U+"27459685-image.webp","dress":U+"80aa099f-image.webp","vest":U+"c5be309b-image.webp"}
def load(k,crop_bottom=None):
    im=Image.open(src[k]).convert('RGB')
    if crop_bottom:
        h=crop_bottom; w=int(h*9/16); x=(im.width-w)//2; im=im.crop((x,0,x+w,h))
    return im.resize((W,H),Image.LANCZOS)
def shadow(im,xy,t,f,fill):
    l=Image.new('RGBA',im.size,(0,0,0,0)); ImageDraw.Draw(l).text((xy[0],xy[1]+5),t,font=f,fill=(0,0,0,140))
    im.alpha_composite(l.filter(ImageFilter.GaussianBlur(8))); ImageDraw.Draw(im).text(xy,t,font=f,fill=fill)
def cover(out):
    im=load("cafe",crop_bottom=1700).convert('RGBA'); d=ImageDraw.Draw(im)
    f1=F(62,'ExtraBold'); t="5 outfit"; tw=d.textlength(t,font=f1); shadow(im,((W-tw)/2,190),t,f1,(255,255,255,255))
    f2=F(104,'Black'); t2="ĐI LÀM"; t3="THANH LỊCH"
    for i,t in enumerate([t2,t3]):
        tw=d.textlength(t,font=f2); x=(W-tw)/2; y=290+i*140
        d.rounded_rectangle([x-30,y-6,x+tw+30,y+124],radius=28,fill=PINK+(245,)); d.text((x,y),t,font=f2,fill=(255,255,255))
    f3=F(44,'Bold'); t="mặc cả tuần không trùng 👉".replace(" 👉","")
    tw=d.textlength(t,font=f3); shadow(im,((W-tw)/2,600),t,f3,(255,255,255,255))
    f4=F(40,'Bold'); t="Lướt sang →"; tw=d.textlength(t,font=f4)
    d.rounded_rectangle([(W-tw)/2-30,1700,(W+tw)/2+30,1770],radius=35,fill=(255,255,255,235)); d.text(((W-tw)/2,1712),t,font=f4,fill=(30,30,30))
    im.convert('RGB').save(out,quality=92)
def slide(k,day,desc,out,crop=None):
    im=load(k,crop).convert('RGBA'); d=ImageDraw.Draw(im)
    f=F(92,'Black'); shadow(im,(70,170),day,f,(255,255,255,255))
    d.line([(76,290),(200,290)],fill=PINK,width=8)
    f3=F(46,'Bold')
    while d.textlength(desc,font=f3)>W-180: f3=F(f3.size-2,'Bold')
    tw=d.textlength(desc,font=f3); x=(W-tw)/2; y=1560
    d.rounded_rectangle([x-36,y-22,x+tw+36,y+f3.size+30],radius=50,fill=(255,255,255,240)); d.text((x,y),desc,font=f3,fill=(25,25,25))
    im.convert('RGB').save(out,quality=92)
def grid(out):
    im=Image.new('RGB',(W,H),(250,244,246)); d=ImageDraw.Draw(im)
    f=F(64,'Black'); t="BẠN THÍCH NGÀY NÀO?"; tw=d.textlength(t,font=f); d.text(((W-tw)/2,120),t,font=f,fill=(30,30,30))
    ks=[("blazer","T2"),("sweater","T3"),("silk","T4"),("dress","T5"),("vest","T6")]
    cw,ch=320,569; pos=[(40,280),(380,280),(720,280),(210,890),(550,890)]
    fb=F(40,'Black')
    for (k,lab),(x,y) in zip(ks,pos):
        ph=load(k,1760 if k=="silk" else None).resize((cw,ch)); im.paste(ph,(x,y))
        d.rounded_rectangle([x+12,y+12,x+102,y+72],radius=30,fill=PINK); tw=d.textlength(lab,font=fb); d.text((x+57-tw/2,y+18),lab,font=fb,fill=(255,255,255))
    f2=F(48,'Bold'); t="Comment thứ bạn chọn nha"; tw=d.textlength(t,font=f2); d.text(((W-tw)/2,1560),t,font=f2,fill=PINK)
    f3=F(36,'Bold'); t="Follow để xem outfit mỗi ngày"; tw=d.textlength(t,font=f3); d.text(((W-tw)/2,1650),t,font=f3,fill=(90,90,90))
    im.save(out,quality=92)
cover("01_cover.jpg")
slide("blazer","THỨ 2","Blazer be + quần ống suông","02.jpg")
slide("sweater","THỨ 3","Len cổ tim + chân váy bút chì","03.jpg")
slide("silk","THỨ 4","Sơ mi lụa xanh + quần âu trắng","04.jpg",crop=1760)
slide("dress","THỨ 5","Đầm nâu caramel + thắt lưng","05.jpg")
slide("vest","THỨ 6","Gile kẻ caro + chân váy xếp ly","06.jpg")
grid("07_grid.jpg")
