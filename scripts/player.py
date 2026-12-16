"""A translucent music player projected onto the current shot. No additional frames."""
import math
from bisect import bisect_right

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from graphics import W, H, blank, label, font, smooth
from songinfo import artwork
from tracking import track

PW, PH = 800, 1310
WHITE = (255, 255, 255, 249)
FAINT = (246, 247, 251, 160)
BASE = np.float32([[0, 0], [PW, 0], [PW, PH], [0, PH]])


def clock(seconds):
    m, s = divmod(max(0, int(seconds)), 60)
    return f"{m}:{s:02d}"


def speaker(d, x, y, loud):
    d.polygon([(x-16,y-6), (x-7,y-6), (x+3,y-16), (x+3,y+16),
               (x-7,y+6), (x-16,y+6)], fill=FAINT)
    for r in ([11, 18, 25] if loud else [12]):
        d.arc([x+5-r,y-r,x+5+r,y+r], -48, 48, FAINT, 3)


def controls(art, artist):
    # The tint comes from the actual cover. Keep the plate translucent so
    # texture and highlights in the underlying road still show through.
    c = np.array(art.resize((1, 1)).getpixel((0, 0)))[:3]
    rgb = tuple(int(v) for v in (np.clip(c*.085, 0, 22)+11))
    p = blank(PW, PH)
    d = ImageDraw.Draw(p)
    d.rounded_rectangle((0, 0, PW-1, PH-1), 65, (*rgb, 201),
                        outline=(235, 238, 245, 43), width=2)
    square = ImageOps.fit(art.convert("RGB"), (712, 712), method=Image.Resampling.LANCZOS)
    mask = Image.new("L", (712, 712))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 711, 711), 31, 209)
    square.putalpha(mask)
    p.paste(square, (44, 40), mask.point(lambda a: 255 if a else 0))
    label(p, 48, 868, artist or "♫", 39, "zh", 410, (245,245,250,192), width=606)
    # Favourite, previous, pause and next icons.
    star=[]
    for i in range(10):
        a = math.pi*i/5-math.pi/2
        r = 34 if i%2==0 else 15
        star.append((88+r*math.cos(a),1087+r*math.sin(a)))
    d.polygon(star, fill=(242,244,251,141))
    for side in (-1,1):
        for offset in (0,47):
            x = 400+(143+offset)*side
            d.polygon([(x,1058), (x,1116), (x+49*side,1087)],fill=WHITE)
        x = 400 + side*24
        d.rounded_rectangle([x-13,1045,x+13,1129],5,WHITE)
    for x in (694,711,728):
        d.ellipse([x-5,1082,x+5,1092],fill=FAINT)
    speaker(d,67,1221,False)
    speaker(d,714,1221,True)
    d.rounded_rectangle((111,1216,665,1226),5,(214,216,222,92))
    d.rounded_rectangle((111,1216,323,1226),5,(255,255,255,210))
    return p


def marquee(text):
    text = ' '.join(text.split())[:160]
    f = font('zh', 53, 600)
    length = math.ceil(f.getlength(text))
    im = blank(max(620, length+8), 88)
    label(im, 0, 44, text, 53, 'zh', 600, WHITE)
    return im


def draw_panel(template, title, elapsed, cue, bpm):
    p = template.copy()
    d = ImageDraw.Draw(p)
    # Only long titles pan, with reading pauses at both ends.
    room = max(0, title.width-620)
    shift = round(room*smooth((elapsed-.55)/max(.3,cue['dur']-1.35)))
    p.alpha_composite(title.crop((shift,0,shift+620,88)), (46,762))
    now = min(cue['total'], cue['src']+elapsed)
    progress = now/max(.001, cue['total'])
    d.rounded_rectangle([47,927,753,940],6,(212,217,225,116))
    x = 47+round(706*progress)
    if x>51:
        d.rounded_rectangle([47,927,x,940],6,(255,255,255,231))
    d.ellipse((x-7,926,x+7,941),fill=WHITE)
    label(p, 46, 978, clock(now), 30, 'en', c=FAINT)
    label(p, 754, 978, '−'+clock(math.ceil(cue['total']-now)), 30, 'en', c=FAINT, align='r')
    for i in range(5):
        h = 7+round(17*(.5+.5*math.cos(math.tau*elapsed*bpm/60-i*1.48)))
        left = 688+i*13
        d.rounded_rectangle([left,837-h,left+6,837+h],3,FAINT)
    return p


def points(raw, n=None):
    a = np.asarray(raw,dtype=np.float32)
    if a.ndim!=2 or a.shape[1]!=2 or (n is not None and len(a)!=n) or not np.isfinite(a).all():
        raise ValueError("Player points must be pairs of normalized x and y coordinates")
    return a * np.float32([W,H])


def layout(opts):
    x = float(opts.get('x',.50))
    top, bottom = float(opts.get('top',.115)), float(opts.get('bottom',.84))
    w = float(opts.get('width',.395))*.5
    far = w * float(opts.get('perspective',.51))
    quad = points(opts.get('quad',[[x-far,top],[x+far,top],[x+w,bottom],[x-w,bottom]]),4)
    if not cv2.isContourConvex(quad) or cv2.contourArea(quad,oriented=True)<1000:
        raise ValueError("Set quad in clockwise order starting at top left")
    pivot = points([opts.get('anchor',[x, bottom-.055])],1)[0]
    return quad,pivot


class MusicPlayer:
    """Prepare short per-shot motion tracks only where the music player is visible."""
    def __init__(self,plan,base,ff,stills):
        self.fps=plan['fps']
        self.pieces=[]
        for cue in plan.get('players',[]):
            song=plan['tracks'][cue['track']]
            opts=cue['options']
            quad,pivot=layout(opts)
            art=artwork(song['path'],ff) if opts.get('artwork',True) else None
            matte=points(opts['foreground']) if opts.get('foreground') else None
            style=None
            for j,shot in enumerate(plan['shots']):
                first=max(shot['frame'],cue['frame'])
                end=min(shot['frame']+shot['frames'],cue['frame']+cue['frames'])
                if first>=end:
                    continue
                if style is None:
                    cover=art if art is not None else stills[j]
                    style=controls(cover, cue['artist']), marquee(cue['title'])
                follow=float(opts.get('follow',.58))
                movement=track(base,ff,first/self.fps,end-first,pivot/[W,H],follow)
                # Foreground geometry belongs to its own shot only.
                foreground=matte if first==cue['frame'] else None
                self.pieces.append((first,end,cue,song['bpm'],quad,pivot,movement,
                                    style,foreground))
        self.starts=[s[0] for s in self.pieces]

    def overlay(self,i):
        idx=bisect_right(self.starts,i)-1
        if idx<0:
            return None
        start,end,cue,bpm,quad,pivot,motion,style,foreground=self.pieces[idx]
        if i>=end:
            return None
        elapsed=(i-cue['frame'])/self.fps
        tail=(cue['frame']+cue['frames']-i)/self.fps
        alpha=min(smooth((elapsed+1/self.fps)/min(.32,cue['dur']*.22)),
                  smooth(tail/min(.46,cue['dur']*.27)))
        strength=np.clip(float(cue['options'].get('opacity',1.0)),0,1.2)
        dx,dy,rotation,scale=motion[i-start]
        matrix=cv2.getRotationMatrix2D(tuple(map(float,pivot)), -rotation, scale)
        matrix[:,2]+=(dx,dy)
        target=cv2.transform(quad[None],matrix)[0]
        panel=draw_panel(*style,elapsed,cue,bpm)
        warp=cv2.getPerspectiveTransform(BASE,target)
        rgba=cv2.warpPerspective(np.asarray(panel),warp,(W,H),flags=cv2.INTER_LINEAR)
        if foreground is not None:
            poly=cv2.transform(foreground[None],matrix)[0].round().astype(np.int32)
            mask=np.full((H,W),255,np.uint8)
            cv2.fillPoly(mask,[poly],0,lineType=cv2.LINE_AA)
            mask=cv2.GaussianBlur(mask,(9,9),1.5)
            rgba[:,:,3]=cv2.multiply(rgba[:,:,3], mask, scale=1/255)
        if alpha*strength!=1:
            rgba[:,:,3]=cv2.convertScaleAbs(rgba[:,:,3],alpha=alpha*strength)
        return Image.fromarray(rgba)
