"""1920x1080 editorial overlays. Only the caller's selected stills appear on screen.
Graphics.overlay(seconds) returns immutable-by-convention RGBA or None. cover(1/2)
returns RGBA.
"""
from functools import lru_cache
from pathlib import Path
import os
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W,H = 1920,1080
INK,WHITE = '#101010','#f9f9f8'
SANS = [
    'NotoSansSC-VF.ttf', 'NotoSansSC-VariableFont_wght.ttf',
    'NotoSansSC[wght].ttf', 'NotoSansSC-Regular.ttf', 'NotoSansCJKsc-Regular.otf',
    'NotoSansCJK-Regular.ttc', 'SourceHanSansSC-Regular.otf',
    'msyh.ttc', 'PingFang.ttc', 'STHeiti Light.ttc', 'msjh.ttc', 'wqy-microhei.ttc'
]
FONTS = {
    'zh':SANS,
    'serif':['NotoSerifSC-VF.ttf','NotoSerifCJKsc-Regular.otf','NotoSerifCJK-Regular.ttc',
             'simsun.ttc','Songti.ttc',*SANS],
    'en':['GOTHIC.TTF','Futura LT Book.ttf','arial.ttf','DejaVuSans.ttf',
          'LiberationSans-Regular.ttf','Helvetica.ttc','Arial.ttf',*SANS],
    'bold':['NotoSansCJKsc-Bold.otf','NotoSansCJK-Bold.ttc','NotoSansSC-Bold.ttf',
            'SourceHanSansSC-Bold.otf','msyhbd.ttc','msjhbd.ttc',*SANS]
}

@lru_cache(maxsize=1)
def font_dirs():
    """Prefer explicitly supplied files. Use platform fonts for remaining faces."""
    roots = []
    if os.getenv('VLOG_FONT_DIR'):
        roots.append(Path(os.environ['VLOG_FONT_DIR']).expanduser())
    if os.name == 'nt':
        if os.getenv('WINDIR'):
            roots.append(Path(os.environ['WINDIR']) / 'Fonts')
        if os.getenv('LOCALAPPDATA'):
            roots.append(Path(os.environ['LOCALAPPDATA']) / 'Microsoft/Windows/Fonts')
    else:
        roots.extend([Path.home()/'.local/share/fonts', Path.home()/'.fonts',
                      Path('/usr/local/share/fonts'), Path('/usr/share/fonts'),
                      Path.home()/'Library/Fonts', Path('/Library/Fonts'),
                      Path('/System/Library/Fonts')])
    known = {name.casefold() for names in FONTS.values() for name in names}
    matches = []
    for root in roots:
        if root.is_dir():
            matches.append({p.name.casefold(): p for p in root.rglob('*')
                            if p.name.casefold() in known and p.is_file()})
    return matches


@lru_cache(196)
def font(face, size, weight):
    for directory in font_dirs():
        for name in FONTS[face]:
            path = directory.get(name.casefold())
            if path is None:
                continue
            # Noto's regional collection stores the SC font as its third face.
            index = 2 if 'CJK-' in name and name.endswith('.ttc') else 0
            try:
                f = ImageFont.truetype(str(path), size, index=index)
                if any(marker in name for marker in ('-VF', 'VariableFont', '[wght]')):
                    f.set_variation_by_axes([weight])
                return f
            except (OSError, ValueError):
                continue
    raise OSError(f'Missing font for {face}. Install Noto Sans CJK SC or set '
                  'VLOG_FONT_DIR to a directory containing NotoSansSC-Regular.ttf.')

def label(p,x,y,s,size=26,face='zh',weight=340,c=INK,align='l',width=None,line=0,edge=None):
    """Horizontal anchor + optical vertical center. Fit long copy without clipping."""
    s=' '.join(str(s).split())
    if not s: return x
    if face=='en' and re.search(r'[\u3000-\u9fff\uff00-\uffef]',s): face='zh'
    d=ImageDraw.Draw(p)
    f=font(face,size,weight)
    if width and f.getlength(s)>width:
        size=max(10,int(size*width/f.getlength(s)))
        f=font(face,size,weight)
    box=d.textbbox((0,0),s,font=f)
    x=round(x-{'l':0,'r':1,'c':.5}[align]*f.getlength(s))
    d.text((x,round(y-(box[1]+box[3])/2)),s,font=f,fill=c,stroke_width=line,stroke_fill=edge or c)
    return int(x+f.getlength(s))

def wrap(s,cols):
    """Balance one or two lines. Respect explicit breaks and avoid splitting words."""
    s=str(s).strip()
    if '\n' in s: return s.split('\n',1)
    if len(s)<=cols: return [s]
    choices=[i for i in range(1,len(s)) if s[i-1] in ' ,，。！、？.;' or s[i]==' ']
    i=min(choices,key=lambda j:abs(j-len(s)/2)) if choices else len(s)//2
    return [s[:i].strip(),s[i:].strip()]

def blank(w=W,h=H,c=(0,0,0,0)): return Image.new('RGBA',(w,h),c)
def line(p,x1,y1,x2,y2,c=INK,w=2):
    ImageDraw.Draw(p).line((round(x1),round(y1),round(x2),round(y2)),c,w)

def box(p,x,y,w,h,c=None,stroke=None,n=2,r=0):
    ImageDraw.Draw(p).rounded_rectangle((round(x),round(y),round(x+w),round(y+h)),
                                        radius=r,fill=c,outline=stroke,width=n)

def paste(p,im,x=0,y=0,a=1):
    if a<=0: return
    if a<.999:
        im=im.copy()
        im.putalpha(im.getchannel('A').point(lambda k:round(k*a)))
    p.alpha_composite(im,(round(x),round(y)))

def shadow(im,r=8,dy=6,alpha=.6):
    bg=blank(*im.size)
    s=blank(*im.size,(0,0,0,0))
    s.putalpha(im.getchannel('A').filter(ImageFilter.GaussianBlur(r)).point(lambda x:x*alpha))
    paste(bg,s,0,dy)
    paste(bg,im)
    return bg

def clamp(x): return max(0,min(x,1))
def ease(x): return 1-(1-clamp(x))**3
def smooth(x):
    x=clamp(x)
    return x*x*(3-2*x)

@lru_cache(3)
def paper(style='paper'):
    a,b,d={'orange':('#c63405','#e54308','#c63605'),
           'blue':('#101026','#171658','#0b0c29'),
           'paper':('#dddddf','#ffffff','#d3d2d2')}[style]
    rgb=np.array([[int(c[j:j+2],16) for j in (1,3,5)] for c in (a,b,d)])
    y=np.arange(H)/H
    g=np.stack([np.interp(y,[0,.22,.72,1],[r[0],r[1],r[1],r[2]]) for r in rgb.T],axis=1)
    return Image.fromarray(g.astype(np.uint8)[:,None,:]).resize((W,H)).convert('RGBA')

def arrow(p,x,y,r=35):
    ImageDraw.Draw(p).ellipse((x-r,y-r,x+r,y+r),outline=INK,width=3)
    line(p,x-r*.74,y,x+r*.63,y,INK,r//4)
    for j in (-1,1): line(p,x-r*.04,y+j*r*.62,x+r*.62,y-j,INK,r//4)

SLOTS=[
    (102,114,222,196),(350,38,314,261),(689,82,177,194),(893,38,254,193),
    (1174,82,238,199),(1441,46,270,226),(1549,302,256,177),(1482,504,303,235),
    (1552,763,199,207),(1253,787,275,258),(1036,827,192,168),(734,815,274,222),
    (493,839,214,167),(210,794,258,235),(100,535,308,234),(138,337,214,172)]

class Graphics:
    def __init__(self,plan,stills):
        if not stills or len(stills)!=len(plan['shots']):
            raise ValueError('Provide one still per video shot, in timeline order.')
        self.p=plan
        self.stills=stills
        self.title=plan.get('title') or '影像日记'
        self.en=(plan.get('english') or 'VIDEO DIARY').upper()
        self.episode=str(plan.get('episode') or '01').zfill(2)
        self.count=plan.get('count',len(stills))
        m,s=divmod(round(plan.get('raw_duration',0)),60)
        self.stats=f"{self.count} {'CLIP' if self.count==1 else 'CLIPS'}   /   {m} MIN {s:02} SEC"
        self.fx=[(i,s['start'],s['fx']) for i,s in enumerate(plan['shots']) if s.get('fx','cut')!='cut' and i]
        self.cards=plan.get('cards',[])
        self.captions=plan.get('captions',[])
        # Keep the image cache bounded and specific to this episode.
        for name,cap in [('thumb',112),('matte',2),('card',2),('caption',1),('caption_base',1)]:
            setattr(self,name,lru_cache(cap)(getattr(self,name)))

    def thumb(self,i,w,h,cx=.5):
        return ImageOps.fit(self.stills[i],(w,h),method=Image.Resampling.LANCZOS,
                            centering=(cx,.5)).convert('RGBA')

    def masthead(self):
        p=paper().copy()
        label(p,83,65,self.p.get('date') or 'VIDEO DIARY',24,'en',width=760)
        label(p,83,94,self.en,24,'en',width=760)
        label(p,1833,65,self.stats,25,'en',align='r',width=790)
        label(p,1833,95,'A VIDEO DIARY',23,'en',align='r')
        label(p,82,921,'#Vlog',25,'en')
        label(p,82,954,'#VideoDiary',25,'en')
        label(p,1582,963,'VOL',35,'en')
        line(p,1663,984,1724,939,INK,2)
        label(p,1824,961,self.episode,68,'en',align='r',width=95)
        label(p,1832,744,f'# (Episode {self.episode})',76,'en',align='r',width=540)
        line(p,1306,790,1830,790,INK,2)
        label(p,1745,838,self.title,62,'serif',400,align='r',width=594)
        arrow(p,1794,838)
        return p

    def card(self,index):
        card=self.cards[index]
        end=card['style']=='end'
        title=card.get('title') or self.title
        en=card.get('english') or self.en
        if end:
            p=self.masthead()
            label(p,83,172,en,29,'en',width=1080)
            x=label(p,77,256,self.title,52,width=940)
            line(p,x+36,258,x+170,258,INK,3)
            label(p,68,408,title,162,'zh',300,width=1140)
            label(p,78,549,card.get('sub',''),46,width=1090)
            label(p,81,629,card.get('translation',''),31,'en',width=1080)
            return p
        p=paper(card['style']).copy()
        label(p,960,314,f'# (Part {index+1:02})',34,'en',c=WHITE,align='c')
        label(p,960,405,'['+title+']',85,'zh',360,WHITE,'c',910)
        label(p,960,487,en,46,'en',c=WHITE,align='c',width=930)
        for j in [1,-1]:
            line(p,938,555-22*j,982,555+22*j,WHITE,2)
        for j,s in enumerate(wrap(card.get('sub',''),19)):
            label(p,960,618+50*j,s,38,'zh',345,WHITE,'c',880)
        for j,s in enumerate(wrap(card.get('translation',''),54)):
            label(p,960,723+31*j,s,24,'en',c=WHITE,align='c',width=880)
        return p

    def page(self,index,t):
        card=self.cards[index]
        end=card['style']=='end'
        length=card['dur']
        scale=min(1,length*.32)
        fade=min(.77,length*.23) if end else 0
        # Hold the finished layout across the reading pause.
        progress=min(2.1,t/scale)
        alpha=smooth((t-length+fade)/fade) if fade else 0
        return self.matte(index,progress,alpha)

    def matte(self,index,t,alpha):
        p=self.card(index).copy()
        card=self.cards[index]
        end=card['style']=='end'
        if end:
            slots=[(1301+181*(j%3),145+180*(j//3),160,167) for j in range(9)]
            keys=list(range(len(self.stills)))
        else:
            slots=SLOTS
            lower=card['start']
            upper=self.cards[index+1]['start'] if index+1<len(self.cards) else self.p['duration']
            keys=[i for i,s in enumerate(self.p['shots']) if lower<=s['start']<upper]
            if not keys: keys=list(range(len(self.stills)))
        if len(keys)<len(slots):
            if end:
                slots=[slots[i] for i in ([4] if len(keys)==1 else
                       [round(j*8/(len(keys)-1)) for j in range(len(keys))])]
            else:
                slots=[slots[round(j*len(slots)/len(keys))] for j in range(len(keys))]
        for j,(x,y,w,h) in enumerate(slots):
            a=ease((t-(.25+j*.165 if end else .122*j))/.18)
            if a:
                key=keys[round(j*(len(keys)-1)/max(1,len(slots)-1))]
                paste(p,self.thumb(key,w,h),x,y+12*(1-a),a)
        if alpha: paste(p,blank(c=INK),a=alpha)
        return p

    def caption_base(self,index):
        c=self.captions[index]
        location=c.get('kind')=='loc'
        zh,en=c.get('zh',''),c.get('en','')
        y,x=np.ogrid[:H,:W]
        if c.get('kind')=='route':
            a=161*np.clip((y-617)/358,0,1)**1.3+0*x
            q=blank(W,245)
            line(q,290,44,1630,44,WHITE,2)
            step=1340/(len(c['stops'])-1)
            for j,(name,en_name) in enumerate(c['stops']):
                mid=round(290+step*j)
                ImageDraw.Draw(q).ellipse((mid-10,34,mid+10,54),INK,WHITE,3)
                label(q,mid,110,name,46,'zh',360,WHITE,'c',min(450,step-14))
                label(q,mid,167,en_name,24,'en',c=WHITE,align='c',width=min(450,step-14))
            pos=(0,775)
        elif location:
            a=150*np.clip((1030-x)/533,0,1)*np.clip((y-495)/432,0,1)**1.24
            q=blank(952,254)
            label(q,29,64,c.get('time',''),88,'en',c=WHITE,width=845)
            right=label(q,28,169,'['+zh+']',56,'zh',355,WHITE,width=535)
            label(q,right+25,176,en,27,'en',c=WHITE,width=900-right)
            pos=(63,751)
        else:
            a=150*np.clip((y-695)/345,0,1)**1.4+0*x
            q=blank(1560,180)
            label(q,780,60,zh,54,'zh',405,WHITE,'c',1490,1,'#2c2c2c')
            label(q,780,130,en,29,'en',c=WHITE,align='c',width=1490,line=1,edge='#292929')
            pos=(180,829)
        p=blank(c=(3,6,12,0))
        p.putalpha(Image.fromarray(a.astype('uint8')))
        return p,shadow(q,5,4,.85),pos

    def caption(self,index,k,a,progress=None):
        p,q,(x,y)=self.caption_base(index)
        p=p.copy()
        paste(p,q,x,y+9*(1-k))
        if progress is not None:
            xx=round(290+1340*smooth(progress))
            yy=round(y+9*(1-k)+44)
            line(p,290,yy,xx,yy,WHITE,5)
            ImageDraw.Draw(p).ellipse((xx-14,yy-14,xx+14,yy+14),WHITE)
        if a<1: p.putalpha(p.getchannel('A').point(lambda n:n*a))
        return p

    def transition(self,i,d,style):
        p=blank()
        if style=='bands':
            for j in range(3):
                k=smooth((d+.34-j*.072)/.23)-smooth((d+.012-j*.062)/.23)
                h=round(H*k)
                if h>0:
                    q=self.thumb(i,640,H,j/2)
                    y=H-h if j==1 else 0
                    paste(p,q.crop((0,y,640,y+h)),j*640,y)
        elif style=='wipe':
            x=round((W+231)*smooth((d+.24)/.53))-230
            if d<0 and x>0: paste(p,self.thumb(i,W,H).crop((0,0,x,H)))
            if d>=0 and x+230<W: paste(p,self.thumb(i-1,W,H).crop((x+230,0,W,H)),x+230)
            box(p,x,0,230,H,'#f3f3f3')
        elif style=='shutter':
            k=smooth((d+.145)/.14) if d<0 else 1-smooth(d/.14)
            if k:
                box(p,0,0,W,round(k*541),INK)
                box(p,0,H-round(k*541),W,round(k*541),INK)
        return p

    def overlay(self,t):
        if not 0<=t<self.p['duration']: return None
        for i,c in enumerate(self.cards):
            if c['start']<=t<c['start']+c['dur']-1e-7:
                return self.page(i,t-c['start'])
        p=None
        for i,start,fx in self.fx:
            if -.35<=t-start<.38:
                p=self.transition(i,t-start,fx)
                break
        for i,c in enumerate(self.captions):
            if c['start']<=t<c['end']:
                k=ease((t-c['start'])/(.31 if c.get('kind')=='loc' else .134))
                a=min(k,ease((c['end']-t)/.17))
                prog=(t-c['start'])/(c['end']-c['start']) if c['kind']=='route' else None
                q=self.caption(i,k,a,prog)
                if p is None: return q
                paste(p,q)
                break
        return p

    def cover(self,mode):
        i=self.p.get('cover_index',0)
        if mode==1:
            p=paper().copy()
            paste(p,self.thumb(i,965,H),955,0)
            # The cover uses the current episode's own stills and metadata.
            label(p,63,84,'A VIDEO DIARY',34,'en')
            label(p,887,84,'VOL. '+self.episode,34,'en',align='r',width=240)
            line(p,63,131,888,131,INK,2)
            stamp=self.p.get('date') or self.stats
            label(p,63,215,stamp,38,'en',width=694)
            arrow(p,850,215,35)
            title=wrap(self.title,5)
            if len(title)==1:
                label(p,52,452,title[0],245,'zh',345,width=842)
            else:
                for j,row in enumerate(title):
                    label(p,55,363+174*j,row,164,'zh',360,width=837)
            label(p,63,698,self.en,70,'en',width=819)
            line(p,63,773,888,773,INK,2)
            count=min(len(self.stills),6)
            for j in range(count):
                k=round(j*(len(self.stills)-1)/max(1,count-1))
                x=63+round(833*j/count)
                w=63+round(833*(j+1)/count)-x-8
                paste(p,self.thumb(k,w,192),x,812)
            return p
        p=self.thumb(i,W,H).copy()
        x=np.arange(W)/W
        a=np.interp(x,[0,.39,.72,1],[207,159,12,0])
        q=blank(c=INK)
        q.putalpha(Image.fromarray(a.astype('uint8')[None,:]).resize((W,H)))
        paste(p,q)
        yellow='#ffdc43'
        rows=wrap(self.p.get('cover_title') or self.title,4)
        top=154 if len(rows)>1 else 217
        label(p,96,top,self.p.get('date') or self.en,79,'en',c=yellow,width=848,line=2,edge=INK)
        for j,row in enumerate(rows):
            y=412+294*j if len(rows)>1 else 538
            col=yellow if j else WHITE
            label(p,85,y,row,269,'bold',900,col,width=946,line=10,edge=INK)
        line(p,106,934,965,934,WHITE,8)
        for xx,col in [(106,yellow),(965,WHITE)]:
            ImageDraw.Draw(p).ellipse((xx-21,913,xx+21,955),fill=INK,outline=col,width=9)
        return p
