"""Entry point. All edits and intermediate files live in the specified project directory."""
import argparse
import importlib
import json
import os
import shutil
import sys
import subprocess as sp
from pathlib import Path

sys.dont_write_bytecode=True
from timeline import rough, compile_plan

def tool(name):
    key = 'VLOG_' + name.upper()
    path = shutil.which(os.getenv(key) or name)
    if not path:
        raise SystemExit(f'{name} missing. Install it on PATH or set {key} to its absolute path.')
    return path


def doctor():
    """Summarize dependencies, encoders and typefaces in a single report."""
    errors = []
    print(f'Python {sys.version.split()[0]} ({sys.executable})')
    packages = {}
    for name in ('numpy', 'scipy', 'PIL', 'cv2', 'av'):
        try:
            packages[name] = importlib.import_module(name)
            print(name, packages[name].__version__)
        except (ImportError, OSError) as exc:
            if name == 'av':
                print('Optional PyAV unavailable. Using FFmpeg for contact sheets.')
            else:
                errors.append(f'{name} unavailable: {exc}. Install requirements.txt.')
    if {'numpy','PIL'} <= packages.keys():
        from graphics import font
        for role in ('zh', 'en', 'bold', 'serif'):
            try:
                f = font(role, 32, 700 if role == 'bold' else 350)
                print(f'Font {role}:', *f.getname())
            except (OSError, ValueError) as exc:
                errors.append(str(exc))
    for name in ('ffmpeg', 'ffprobe'):
        try:
            path = tool(name)
            version = sp.check_output([path, '-version'], text=True, errors='replace')
            print(version.splitlines()[0])
            if name == 'ffmpeg':
                encoders = sp.check_output([path, '-hide_banner', '-encoders'], text=True, errors='replace')
                available = {line.split()[1] for line in encoders.splitlines() if len(line.split()) > 1}
                for codec in ('libx264', 'aac', 'png'):
                    if codec not in available:
                        errors.append(f'Missing FFmpeg encoder {codec}.')
                if not available.intersection({'libmp3lame', 'libshine', 'mp3'}):
                    errors.append('The listen command needs an FFmpeg MP3 encoder.')
        except (OSError, sp.CalledProcessError, SystemExit) as exc:
            errors.append(str(exc))
    if errors:
        raise SystemExit('\n'.join(errors))
    print('Ready to edit.')

def write(dest,obj):
    dest.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')

def read(dest):
    return json.loads(dest.read_text(encoding='utf-8-sig'))

def prepare(args,ff,fp):
    from ingest import scan
    from music import analyze
    from songinfo import inspect_song
    root=args.out.resolve()
    inbox = Path(os.getenv('VLOG_INBOX') or 'VlogInbox')
    inputs = [x.expanduser().resolve() for x in args.inputs or [inbox]]
    if any(not x.exists() for x in inputs):raise SystemExit('Input missing: '+str([str(x) for x in inputs if not x.exists()]))
    if any(root==x or root in x.parents for x in inputs):raise SystemExit('Use a separate output directory.')
    if root.exists() and any(root.iterdir()):raise SystemExit('Use an empty output directory. To revise, edit story.json then run plan or render.')
    root.mkdir(parents=True,exist_ok=True)
    db=scan(inputs,root/'work'/'review',ff,fp)
    good=[]
    for m in db['music']:
        try:
            result=analyze(m['path'],ff)
            m.update(result)
            m.update(inspect_song(m['path'],ff,fp))
            print(m['id'],Path(m['path']).name,'BPM',m['bpm'],'phase',m['phase'],'drops',m['drops'][:5],flush=True)
            good.append(m)
        except Exception as e:
            db['skipped'].append({'path':m['path'],'reason':str(e)[:300]})
    db['music']=good
    write(root/'media.json',db)
    print(len(db['videos']),'videos,',len(good),'tracks,',len(db['sheets']),'review pages')
    for skip in db['skipped']:print('SKIPPED',skip)
    if not db['videos']:raise SystemExit('No readable video in this input. See media.json.')
    story=rough(db)
    story['credits']={m['id']:' — '.join(filter(None,(m['artist'],m['title']))) or m['id'] for m in good}
    write(root/'story.json',story)
    print(root/'story.json')
    print('Review work/review sheets and music. Replace the rough assembly with editorial choices.')

def plan_at(root):
    plan=compile_plan(read(root/'media.json'),read(root/'story.json'))
    write(root/'timeline.json',plan)
    print(f"{plan['frames']} frames, {plan['duration']:.3f}s, {len(plan['shots'])} shots, {len(plan['tracks'])} music cues")
    for w in plan['warnings']:print('CHECK',w)
    return plan

def main():
    sub=argparse.ArgumentParser()
    actions=sub.add_subparsers(required=True,dest='cmd')
    p=actions.add_parser('prepare',help='Scan files and build the editable assembly in a fresh project')
    p.add_argument('inputs',type=Path,nargs='*')
    p.add_argument('--out',type=Path,required=True)
    for mode in ('plan','render','check','listen'):
        p=actions.add_parser(mode)
        p.add_argument('project',type=Path)
        if mode=='render':
            p.add_argument('--cpu',action='store_true')
            p.add_argument('--jobs',type=int,default=3)
        if mode=='listen':
            p.add_argument('source',help='V001, M01 or final')
            p.add_argument('start',type=float)
            p.add_argument('seconds',type=float,nargs='?',default=8.)
    actions.add_parser('doctor')
    a=sub.parse_args()
    if a.cmd=='doctor':
        return doctor()
    if a.cmd=='plan':
        return plan_at(a.project.resolve())
    ff,fp=tool('ffmpeg'),tool('ffprobe')
    if a.cmd=='prepare':return prepare(a,ff,fp)
    root=a.project.resolve()
    if a.cmd=='listen':
        db=read(root/'media.json')
        files={m['id']:m['path'] for m in db['videos']+db['music']}
        files['final']=str(root/'Vlog.mp4')
        if a.source not in files:raise SystemExit('Unknown source. Choose an ID from media.json or final.')
        path=files[a.source]
        (root/'work').mkdir(exist_ok=True)
        dest=root/'work'/f'{a.source}-{a.start:.3f}.mp3'
        sp.run([ff,'-v','error','-nostdin','-y','-ss',str(a.start),'-i',path,'-t',str(a.seconds),
                '-vn','-ac','2','-ar','44100','-b:a','160k',str(dest)],check=True)
        print(dest)
        return
    if a.cmd=='check':
        from export import check
        return check(root,read(root/'timeline.json'),ff,fp)
    p=plan_at(root)
    if a.cmd=='render':
        from export import render
        render(root,p,ff,fp,a.cpu,max(1,min(6,a.jobs)))

if __name__=='__main__':main()
