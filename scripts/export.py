"""Assemble exact-frame shots, draw a separate overlay, mix audio, export and verify locally."""
import concurrent.futures as cf
import hashlib, json, math, re, subprocess as sp
from pathlib import Path
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from graphics import Graphics
from music import mix

COLOR=['-pix_fmt','yuv420p','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709']
def run(ff,args):
    cmd=[ff,'-hide_banner','-v','error','-y','-nostdin',*map(str,args)]
    r=sp.run(cmd,capture_output=True)
    if r.returncode:raise RuntimeError(r.stderr.decode('utf8',errors='replace')[-1000:])
    return r.stdout

def probe(fp,path):
    return json.loads(sp.check_output([fp,'-v','error','-show_streams','-of','json',str(path)]))['streams']

def can_gpu(ff):
    try:
        run(ff,['-f','lavfi','-i','color=s=640x360:r=30','-frames:v',1,'-c:v','h264_nvenc','-f','null','-'])
        return True
    except RuntimeError:return False

def encoder(gpu,last=False):
    if gpu:
        return ['-c:v','h264_nvenc']+(['-preset','p6','-rc','vbr','-cq','16','-b:v','18M','-maxrate','27M','-bufsize','52M','-g','60','-spatial-aq','1','-temporal-aq','1'] if last else ['-preset','p4','-rc','constqp','-qp','13','-bf','0','-g','30'])
    return ['-c:v','libx264','-threads','6']+(['-preset','fast','-crf','16','-g','60'] if last else ['-preset','veryfast','-crf','13','-bf','0','-g','30'])

def filters(s):
    f=['settb=AVTB',f"setpts=(PTS-STARTPTS)/{s['speed']:.8f}",'fps=30']
    if s['color_transfer'] in ('arib-std-b67','smpte2084'):
        f.extend(['zscale=t=linear:npl=100','format=gbrpf32le','zscale=p=bt709',
                  'tonemap=tonemap=mobius:desat=1.5','zscale=t=bt709:m=bt709:r=tv','format=yuv420p'])
    # The inventory already accounts for rotation and anamorphic pixels.
    # Explicit even dimensions also work with older FFmpeg scale filters.
    w,h=s['width'],s['height']
    if s['fit']=='contain':
        ratio=min(960/w,540/h)
        sw,sh=max(2,2*round(w*ratio)),max(2,2*round(h*ratio))
        f+=[f'scale={sw}:{sh}:flags=lanczos','setsar=1',
            'pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x111216']
    else:
        ratio=max(960/w,540/h)*s['zoom']
        sw,sh=2*math.ceil(w*ratio-1e-8),2*math.ceil(h*ratio-1e-8)
        f+=[f'scale={sw}:{sh}:flags=lanczos',
            f"crop=1920:1080:(iw-ow)*{s['x']}:(ih-oh)*{s['y']}"]
    f+=['setsar=1','format=yuv420p']
    if s['grade']!='none':
        sat,con,gamma={'day':(1.12,1.037,1.012),'dusk':(1.08,1.03,1.042),
                       'night':(1.06,1.015,1.09),'blue':(1.17,1.036,1.084)}[s['grade']]
        f += [f"eq=saturation={sat}:contrast={con}:gamma={gamma}:brightness={s['light']}",
              'colorbalance=rs=-.017:bs=.024:rh=.012:bh=-.015','format=yuv420p']
    f+=['tpad=stop_mode=clone:stop_duration=0.18']
    return ','.join(f)

def assemble(work,p,ff,fp,gpu,jobs):
    cuts=work/'cuts'
    cuts.mkdir(exist_ok=True)
    pictures={s['index']:s for s in p['shots']}
    def one(row):
        count=row['frames']
        shot=pictures.get(row['index'])
        if shot:
            vf=filters(shot)
            src=Path(shot['path'])
            inputs=['-threads','3','-ss',f"{shot['src']:.7f}",'-t',f"{shot['dur']*shot['speed']+.20:.7f}",'-i',src,
                    '-map',f"0:{shot['stream_index']}",'-vf',vf]
            stamp=src.stat().st_mtime_ns
        else:
            inputs=['-f','lavfi','-i','color=c=0x101010:s=1920x1080:r=30']
            stamp=0
        key=hashlib.sha256(repr((inputs,count,stamp,gpu)).encode()).hexdigest()[:20]
        dest=cuts/f"{row['index']:04d}_{key}.mp4"
        if not dest.exists():
            temp=dest.with_suffix('.part.mp4')
            head=['-filter_threads',3]
            tail=['-an','-sn','-dn','-map_metadata','-1','-frames:v',count,*encoder(gpu),*COLOR,
                  '-video_track_timescale',30000,temp]
            if gpu and shot:
                try:run(ff,head+['-hwaccel','cuda']+inputs+tail)
                except RuntimeError:run(ff,head+inputs+tail)
            else:run(ff,head+inputs+tail)
            info=probe(fp,temp)
            if not info or int(info[0].get('nb_frames',0))!=count:
                raise ValueError(f"Check sequence[{row['index']}] wanted {count} frames. Move in point earlier.")
            temp.replace(dest)
        return dest
    with cf.ThreadPoolExecutor(jobs) as executor:
        files=list(executor.map(one,p['events']))
    concat=work/'cuts.ffconcat'
    concat.write_text('ffconcat version 1.0\n'+''.join(f"file 'cuts/{item.name}'\n" for item in files),encoding='utf8',newline='\n')
    base=work/'base.mp4'
    run(ff,['-f','concat','-safe',1,'-i',concat,'-an','-c:v','copy','-map_metadata',-1,base])
    if int(probe(fp,base)[0]['nb_frames'])!=p['frames']:raise ValueError('Unexpected base frame count')
    def grab(row):
        f=files[p['events'].index(row)]
        t=row['dur']*.45 if row['frames']>5 else 0
        w=1920 if row['index']==p['shots'][p['cover_index']]['index'] else 960
        buf=run(ff,['-ss',f'{t:.7f}','-threads',2,'-i',f,'-vf',f'scale={w}:-2','-frames:v',1,
                    '-threads',1,'-c:v','png','-f','image2pipe','-'])
        return Image.open(BytesIO(buf)).convert('RGB')
    with cf.ThreadPoolExecutor(jobs) as ex:
        stills=list(ex.map(grab,[r for r in p['events'] if r['kind']=='video']))
    return Graphics(p,stills)

def paint(root,p,g,player,ff,gpu):
    work=root/'work'
    dest=work/'render.mp4'
    filt='[0:v][1:v]overlay=format=yuv420:shortest=1,format=yuv420p[final]'
    cmd=[ff,'-loglevel','error','-y','-nostdin','-filter_complex_threads','5','-i',str(work/'base.mp4'),
         '-f','rawvideo','-s','1920x1080','-pix_fmt','rgba','-r','30','-i','pipe:0','-i',str(work/'mix.wav'),
         '-filter_complex',filt,'-map','[final]','-map','2:a:0',*encoder(gpu,True),*COLOR,
         '-c:a','aac','-b:a','320k','-ar','48000','-map_metadata','-1','-metadata','title='+p['title'],
         '-movflags','+faststart',str(dest)]
    proc=sp.Popen(cmd,stdin=sp.PIPE)
    clear=bytes(1920*1080*4)
    prev=None
    buf=clear
    try:
        for i in range(p['frames']):
            im=g.overlay(i/30)
            panel=player.overlay(i)
            if panel is not None:
                # Keep chapter artwork, transitions and captions in front. Cached
                # overlay images belong to their renderers, so never mutate them.
                im=panel if im is None else Image.alpha_composite(panel,im)
            if im is not prev:
                buf=im.tobytes() if im is not None else clear
                prev=im
            if len(buf)!=len(clear):raise ValueError('Bad graphics dimensions')
            proc.stdin.write(buf)
            if i%900==0:print('Rendered',i//30,'s',flush=True)
    finally:
        proc.stdin.close()
        status=proc.wait()
    if status:raise RuntimeError('FFmpeg encode failed')
    dest.replace(root/'Vlog.mp4')

def tc(t):
    n=round(t*1000)
    return f'{n//3600000:02d}:{n//60000%60:02d}:{n//1000%60:02d},{n%1000:03d}'

def publish(root,p,g):
    for num in (1,2):
        g.cover(num).convert('RGB').save(root/f'Cover-{num}.jpg',quality=94,subsampling=0,optimize=True)
    lines=list(p['captions'])
    for card in p['cards']:
        lines.append(dict(start=card['start'],end=card['start']+card['dur'],
                          zh='\n'.join(filter(None,[card['title'],card['sub']])),
                          en='\n'.join(filter(None,[card['english'],card['translation']]))))
    for key,lang in [('zh','zh-Hans'),('en','en')]:
        strings=[]
        for c in sorted(lines,key=lambda v:v['start']):
            if not c[key]:continue
            s=(c.get('time','')+'  '+c[key]).strip()
            strings.append(f"{len(strings)+1}\n{tc(c['start'])} --> {tc(c['end'])}\n{s}\n")
        (root/f'Vlog.{lang}.srt').write_text('\n'.join(strings),encoding='utf8')
    chapters=[f"{int(c['start'])//60:02d}:{int(c['start'])%60:02d}  {c['title']}" for c in p['chapters']]
    credits=list(dict.fromkeys(p.get('credits',{}).get(t['id'],Path(t['path']).stem) for t in p['tracks']))
    copy=[p['publish_title'] or p['title'],p['description'],'\n'.join(chapters)]
    if credits:copy.append('配乐\n'+'\n'.join(credits))
    (root/'YouTube.txt').write_text('\n\n'.join(filter(None,copy))+'\n',encoding='utf-8')

def preview(root,ff,name,start_frame,n):
    run(ff,['-ss',f'{start_frame/30:.8f}','-i',root/'Vlog.mp4',
            '-vf',f'trim=end_frame={n},scale=1280:720,fade=t=out:s={max(0,n-7)}:n=7',
            '-af',f'atrim=end_sample={n*1600},afade=t=out:st={max(0,n-7)/30:.6f}:d=0.233333',
            '-c:v','libx264','-preset','fast','-crf',18,'-c:a','aac','-b:a','224k',
            '-movflags','+faststart',root/name])

def render(root,p,ff,fp,cpu,jobs):
    from player import MusicPlayer

    work=root/'work'
    work.mkdir(exist_ok=True)
    gpu=not cpu and can_gpu(ff)
    print('Encoding with','NVENC' if gpu else 'libx264',flush=True)
    with cf.ThreadPoolExecutor(1) as pool:
        audio=pool.submit(mix,p,work/'mix.wav',ff)
        g=assemble(work,p,ff,fp,gpu,jobs)
        audio.result()
    player=MusicPlayer(p,work/'base.mp4',ff,g.stills)
    paint(root,p,g,player,ff,gpu)
    publish(root,p,g)
    n=min(p['frames'],15*30)
    preview(root,ff,'Preview.mp4',0,n)
    if p.get('players'):
        first=min(p['players'],key=lambda x:x['start'])
        end=round((first['start']+first['dur'])*30)
        if end>n:
            a=max(0,round(first['start']*30)-30)
            b=min(p['frames'],end+30)
            if b>a: preview(root,ff,'PlayerPreview.mp4',a,b-a)
    check(root,p,ff,fp)

def check(root,p,ff,fp):
    dest=root/'Vlog.mp4'
    v,a=probe(fp,dest)
    if (v['width'],v['height'],v['avg_frame_rate'],int(v['nb_frames']),a['channels'],int(a['sample_rate']))!=(1920,1080,'30/1',p['frames'],2,48000):
        raise ValueError('Unexpected video or audio format / frame count')
    if abs(float(a['duration'])-p['duration'])>.034:raise ValueError('A/V duration mismatch')
    work=root/'work'
    log=work/'check.log'
    with log.open('wb') as f:
        sp.run([ff,'-nostdin','-hide_banner','-nostats','-xerror','-i',str(dest),
                '-vf','scale=384:-2,blackdetect=d=0.20:pix_th=0.06,freezedetect=n=-54dB:d=1.2',
                '-af','silencedetect=n=-54dB:d=0.65,ebur128=peak=true:framelog=verbose',
                '-f','null','-'],stderr=f,check=True)
    report=log.read_text(encoding='utf8',errors='replace')
    print('\n'.join(line.strip() for line in report.splitlines() if re.search('black_start|freeze_start|freeze_end|silence_| LUFS| dBFS',line)))
    times={p['duration']*i/21 for i in range(1,21)}
    for r in p.get('players',[]):
        times.update(r['start']+r['dur']*x for x in (.08,.5,.91))
    for r in p['cards']:times.add(r['start']+.64*r['dur'])
    for r in p['shots']:
        if r['fx']!='cut':times.add(r['start']-.067)
    for c in p['captions']:times.add((c['start']+c['end'])*.5)
    times=sorted({max(0,min(p['frames']-1,round(t*30)))/30 for t in times})
    def grab(t):
        buf=run(ff,['-ss',f'{t:.8f}','-threads','2','-i',dest,'-frames:v','1','-vf','scale=384:216',
                    '-c:v','png','-threads','1','-f','image2pipe','-'])
        return Image.open(BytesIO(buf)).convert('RGB')
    with cf.ThreadPoolExecutor(4) as ex:
        imgs=list(ex.map(grab,times))
    for page in range(0,len(times),16):
        count=min(16,len(times)-page)
        sheet=Image.new('RGB',(1536,238*((count+3)//4)),'#151515')
        draw=ImageDraw.Draw(sheet)
        for i in range(count):
            x,y=(i%4)*384,(i//4)*238
            sheet.paste(imgs[page+i],(x,y))
            draw.text((x+5,y+217),tc(times[page+i]),fill='#ffe9ab',font=ImageFont.load_default(size=15))
        sheet.save(work/f'QC-{page//16+1:02d}.jpg',quality=91)
    print(dest)
