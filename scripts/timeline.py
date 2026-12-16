"""Compile an editorial sequence to absolute clock and frame times. No episode-specific EDL."""
import math

FPS = 30


def rough(db):
    """Only a starting point: choose candidate shots in capture order, vary cut lengths."""
    videos = [v for v in db['videos'] if v['duration'] > .27]
    tracks = list(db['music'])
    if not videos:
        raise ValueError('No usable video. Check media.json and inputs.')
    # A long unbroken camera take must not dominate the first assembly.
    choices = []
    for v in videos:
        n = min(6, max(1, round(math.sqrt(v['duration']/12))))
        for i in range(n):
            size = v['duration']/n
            window = [s for s in v['samples'] if i*size <= s['t'] < (i+1)*size]
            best = max(window, key=lambda s:s['score'], default={'t': (i+.5)*size})
            choices.append((v,best['t'],size))
    if len(choices)>96:
        choices=[choices[round(i*(len(choices)-1)/95)] for i in range(96)]
    seq=[]
    period=.5
    remain=0
    ix=0
    def cue(m):
        nonlocal period,remain,ix
        bpm=m.get('bpm') or 120
        period=60/bpm
        src=m.get('phase',0) or 0.
        if src+1.0>=m['duration']:src=0.
        seq.append(dict(music=m['id'],src=round(src,5)))
        remain=m['duration']-src
        ix+=1
    if tracks:cue(tracks[0])
    def place(obj,seconds,limit=None):
        nonlocal remain
        if ix < len(tracks) and remain < .22 and 'music' not in seq[-1]: cue(tracks[ix])
        b=max(.5,round(seconds/period*2)/2)
        if limit is not None:b=min(b, math.floor(limit/period*2)/2)
        if b<=0:obj['seconds']=round(min(seconds,limit),3)
        else:obj['beats']=b
        seq.append(obj)
        remain-=obj.get('seconds',period*b)
    def take(v,t,size,want,**extra):
        if seq and seq[-1].get('music'):
            want = min(5.5, max(3.0, round(5.5 / (period * 2)) * period * 2))
        s = dict(video=v['id'],**extra)
        place(s,want,min(v['duration']-.10, size))
        span=s.get('seconds',period*s.get('beats',1))
        s['src']=round(max(0,min(t-.43*span,v['duration']-span-.09)),3)
    if len(choices)>=8:
        for x in [0,.51,.83,1]:
            take(*choices[round(x*(len(choices)-1))],.8)
        place(dict(card='orange',title='这一天',english='A DAY IN MOTION'),3.9)
    if len(tracks)>=3 and ix==1 and len(choices)>=8:cue(tracks[1])
    start_ix=ix
    changes=len(tracks)-ix+1
    for i,(v,t,size) in enumerate(choices):
        if ix < len(tracks) and ix < start_ix+int(i*changes/len(choices)):cue(tracks[ix])
        if len(choices)>=18 and i==len(choices)//2 and 'music' not in seq[-1]:
            place(dict(card='blue',title='后来',english='LATER'),3.6)
        fx='cut'
        if len(choices)>10 and i>0 and i%(max(10,len(choices)//4))==0:
            fx=['wipe','bands','shutter'][i//max(10,len(choices)//4)%3]
        take(v,t,size,[1.7,2.3,1.5,1.7,3.6,2.2][i%6],fx=fx)
    if len(choices)>=4:place(dict(card='end',title='这一天',english='END OF THE DAY'),4.8)
    return dict(title='这一天',english='A DAY IN MOTION',date='',episode='01',player={'enabled':True},
                cover_index=0,sequence=seq,captions=[],voices=[],chapters=[],
                publish_title='',description='')


def compile_plan(db, story):
    video={v['id']:v for v in db['videos']}
    music={m['id']:m for m in db['music']}
    p={k:story.get(k,'') for k in ('title','english','date','episode','description','publish_title')}
    p.update(fps=FPS,players=[],count=len(video),raw_duration=sum(v['duration'] for v in video.values()),
             shots=[],cards=[],tracks=[],voices=[],captions=[],chapters=[],events=[],warnings=[],
             cover_index=int(story.get('cover_index',0)))
    if story.get('cover_title'):p['cover_title']=story['cover_title']
    p['credits']=story.get('credits',{})
    frame=0
    clock=0.
    period=.5
    cue=0.
    src=0.
    current=None
    labels={}
    def warn(msg):
        if msg not in p['warnings']:p['warnings'].append(msg)
    def end_music():
        if current is not None:
            track=p['tracks'][-1]
            available=current['duration']-track['src']
            length=frame/FPS-track['start']
            if length<=0:raise ValueError('Music cues need intervening picture rows')
            track['dur']=min(available,length)
            if available+.06<length:warn(f"{track['id']} ends {length-available:.2f}s before next cue or end. Fill or confirm room tone.")
    for n,row in enumerate(story['sequence']):
        tag=f'sequence[{n}]'
        if 'intro' in row:
            warn('Dropped legacy intro. Recheck unlabelled timestamps and music in points.')
            continue
        kinds=[x for x in ['music','card','video'] if x in row]
        if len(kinds)!=1:raise ValueError(tag+' needs exactly one of music/card/video')
        start=frame/FPS
        if 'label' in row:
            if row['label'] in labels:raise ValueError(tag+' duplicate label')
            labels[row['label']]=start
        if 'music' in row:
            end_music()
            current=music.get(row['music'])
            cue=clock=start
            if row['music'] is None:
                period=.5
                continue
            if not current:raise ValueError(tag+' unknown track '+str(row['music']))
            src=float(row.get('src',current.get('phase',0) or 0))
            if not 0<=src<current['duration']:raise ValueError(tag+' invalid music in point')
            bpm=float(row.get('bpm') or current.get('bpm') or 120.)
            if not 10<=bpm<=600:raise ValueError(tag+' invalid bpm')
            if (current.get('confidence') or 0)<.35 and not row.get('bpm'):warn(f"{current['id']} tempo uncertain. Check onsets and listen.")
            period=60/bpm
            p['tracks'].append(dict(id=row['music'],path=current['path'],start=start,src=src,
                                     bpm=bpm,gain=float(row.get('gain',0)),player=row.get('player',{})))
            p['tracks'][-1].update({k:float(row[k]) for k in ('fade_in','fade_out') if k in row})
            continue
        dkeys=[k for k in ('beats','seconds','until') if k in row]
        if len(dkeys)!=1:raise ValueError(tag+' needs beats, seconds or until (music source seconds)')
        if 'until' in row:
            if not current:raise ValueError(tag+' until needs a track')
            clock=cue+float(row['until'])-src
        elif 'beats' in row:clock+=float(row['beats'])*period
        else:clock+=float(row['seconds'])
        target=clock
        if row.get('snap') and current:
            hits=current.get('hits',[])
            if hits:
                hit=min((cue+t-src for t in hits),key=lambda u:abs(u-clock))
                if abs(hit-clock)<=.065:target=hit
        last=round(target*FPS)
        frames=last-frame
        if frames<2:raise ValueError(f'{tag} needs at least two frames. Check until and cue boundaries.')
        event=dict(start=start,dur=frames/FPS,frame=frame,frames=frames,kind=kinds[0],index=n)
        if current:event.update(song=current['id'],song_time=round(start-cue+src,5))
        if 'video' in row:
            v=video[row['video']]
            s={**event,'id':row['video'],'path':v['path'],'has_audio':v['has_audio']}
            s.update({k:v.get(k) for k in ('color_transfer','stream_index','width','height')})
            for key,default in dict(src=0,speed=1,ambience=0,zoom=1,x=.5,y=.5,light=0).items():
                s[key]=float(row.get(key,default))
            s['fx']=row.get('fx','cut')
            s['fit']=row.get('fit','contain' if v['width']/max(1,v['height'])<1.28 else 'crop')
            s['grade']=row.get('grade','day')
            if s['grade'] not in ('day','dusk','night','blue','none') or s['fit'] not in ('crop','contain'):
                raise ValueError(tag+' unknown grade or fit')
            if s['fx'] not in ('cut','wipe','bands','shutter'):raise ValueError(tag+' unknown fx')
            if not 0<=s['x']<=1 or not 0<=s['y']<=1 or not 1<=s['zoom']<=4 or not -.25<=s['light']<=.25:
                raise ValueError(tag+' invalid framing / light')
            reach=s['src']+s['dur']*s['speed']
            if s['src']<0 or s['speed']<=0 or reach>v['duration']+.002:
                raise ValueError(f"{tag} {s['id']} source out {reach:.3f} / {v['duration']:.3f}s. Reduce src, speed or beats.")
            if abs(s['speed']-1)>.05 and 'ambience' not in row:s['ambience']=-99.
            event['id']=s['id']
            p['shots'].append(s)
        elif 'card' in row:
            if row['card'] not in ('orange','blue','end'):raise ValueError(tag+' bad card')
            card={k:row.get(k,'') for k in ('title','english','sub','translation')}
            card.update(event,style=row['card'])
            p['cards'].append(card)
            event['id']=card['title']
        p['events'].append(event)
        frame=last
    end_music()
    p.update(duration=frame/FPS,frames=frame,labels=labels)
    if not 0<=p['cover_index']<len(p['shots']):raise ValueError('Check cover_index and at least one video')
    def when(item):
        pos=item['at']
        base=labels[pos] if isinstance(pos,str) else float(pos)
        t=round((base+float(item.get('offset',0)))*FPS)/FPS
        if not 0<=t<p['duration']:raise ValueError(f'Bad time {t} {item}')
        return t
    for key in ['captions','voices','chapters']:
        for item in sorted(story.get(key,[]),key=when):
            start=when(item)
            if key=='chapters':
                p[key].append(dict(start=start,title=item['title']))
                continue
            dur=float(item['dur'])
            if dur<=0 or start+dur>p['duration']+.001:raise ValueError(f'Bad duration {item}')
            if key=='voices':
                v=video[item['video']]
                source=float(item['src'])
                if not v['has_audio'] or source<0 or source+dur>v['duration']+.002:raise ValueError(f'Bad voice {item}')
                p[key].append(dict(start=start,dur=dur,path=v['path'],src=source,gain=float(item.get('gain',0))))
                p[key][-1].update({k:float(item[k]) for k in ('fade_in','fade_out','duck') if k in item})
            else:
                c=dict(start=start,end=start+dur,zh=item.get('zh',''),en=item.get('en',''),kind=item.get('kind','sub'),time=item.get('time',''))
                if c['kind']=='route':
                    stops=item['stops']
                    if not 2<=len(stops)<=6 or not all(len(pair)==2 for pair in stops):raise ValueError('Use 2 to 6 bilingual waypoints')
                    c.update(stops=stops,zh=' → '.join(z[0] for z in stops),en=' → '.join(z[1] for z in stops))
                if c['kind'] not in ('loc','sub','route') or not c['zh']:raise ValueError(f'Bad caption {item}')
                if p[key] and p[key][-1]['end']>start+.0001:raise ValueError(f'Overlapping captions {item}')
                for r in p['events']:
                    if r['kind']!='video' and start+dur>r['start']+.001 and start<r['start']+r['dur']-.001:
                        raise ValueError(f'Caption overlaps {r["kind"]} {item}')
                p[key].append(c)
    for m in music:
        if not any(t['id']==m for t in p['tracks']):warn('Unused music '+m)
    if not p['captions']:warn('No editorial captions. Review story.json before delivery.')
    if not p['description'] or not p['chapters']:warn('Review release copy and chapter markers.')
    schedule_players(p,music,story.get('player',{}),warn)
    return p


def schedule_players(plan, music, settings, warn):
    """Overlay music information without adding frames or changing music timing."""
    def options(value):
        if isinstance(value,bool):return {'enabled':value}
        if not isinstance(value,dict):raise ValueError('player must be a boolean or an object')
        return value

    shown=set()
    for i, cue in enumerate(plan['tracks']):
        opts={**options(settings),**options(cue['player'])}
        mid=cue['id']
        if not opts.get('enabled',True) or (mid in shown and not opts.get('repeat',False)):
            continue
        if mid not in music:continue
        beat=60/cue['bpm']
        natural=max(4., min(6.,round(5.4/(2*beat))*2*beat))
        hold=float(opts.get('dur',natural))
        if hold<=0 or not math.isfinite(hold):raise ValueError('player dur must be positive')
        first=round(cue['start']*FPS)
        stop=first+math.floor(cue['dur']*FPS+.00001)
        # A chapter page owns its full frame. Prefer to place the song cue on live footage.
        for card in plan['cards']:
            a=round(card['start']*FPS)
            b=a+round(card['dur']*FPS)
            if a<=first<b:
                first=b
            elif first<a<stop:
                stop=a
        start=first/FPS
        n=min(round(hold*FPS),stop-first)
        if n<2:
            warn(f'{mid} starts under a chapter card. Move the cue to live footage.')
            continue
        if start>cue['start']+.01:warn(f'{mid} player delayed to avoid a chapter card.')
        if n<2*FPS:warn(f'{mid} player has less than two seconds of live footage.')
        if opts.get('foreground') and len(opts['foreground'])<3:
            raise ValueError('foreground needs a polygon of at least three points')
        meta=music[mid]
        plan['players'].append(dict(id=mid,track=i,start=start,dur=n/FPS,frame=round(start*FPS),frames=n,
            src=cue['src']+start-cue['start'],total=meta['duration'],
            title=opts.get('title') or meta.get('title') or mid,
            artist=opts.get('artist',meta.get('artist','')),options=opts))
        shown.add(mid)
