"""Camera edit for Quantum Job Guardian. Offline. Each cut is an integer frame.

Private previsualization can hold an earlier plate at its own projection. The
delivery path requires a unique full resolution plate at every scheduled index.
Only the declared 60-frame end hold is repeated in a production export.
"""
import argparse, bisect, hashlib, json, os, subprocess, sys, time
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageFilter
import facts, captions, printwork
from ink import ease, mix, smooth, gate, label, shade, BLUE, BLACK, CREAM

FPS=30
SHOTS=[(0,270,'opening'),(270,540,'signal'),(540,930,'requestUI'),
       (930,1350,'boundary'),(1350,1440,'decision'),(1440,1500,'proofUI'),(1500,2040,'fork'),
       (2040,2280,'reportUI'),(2280,2460,'witness'),(2460,2760,'batch'),
       (2760,2910,'return'),(2910,2970,'hold')]
PAPER=('opening','boundary','return')
ACTIVE=('signal','fork','witness','batch','decision')
CHANGES={'requestUI':[(540,'request'),(681,'ledger'),(731,'ids'),(774,'get1'),(845,'match')],
         'proofUI':[(1428,'get2')],'reportUI':[(2040,'handoff')]}
# x, y, width on a 1280 x 720 CSS pixel viewport. No UI copy is retyped.
PATHS={
    'requestUI':[(540,210,187,860),(564,0,0,1280),(588,0,0,1280),
                 (612,212,183,837),(662,212,183,837),(686,0,0,1280),(729,0,0,1280),
                 (766,211,110,901),(839,211,110,901),(865,211,110,901),
                 (895,0,0,1280),(909,0,0,1280),(930,213,239,460)],
    'proofUI':[(1440,0,0,1280),(1458,0,0,1280),
               (1479,845,477,421),(1501,845,477,421)],
    'reportUI':[(2040,212,191,862),(2074,212,191,862),(2105,0,0,1280),
                (2185,0,0,1280),(2220,641,281,608),(2268,641,281,608),(2284,641,281,608)]
}

def camera(which,n):
    path=PATHS[which]
    for (a,*p),(b,*q) in zip(path,path[1:]):
        if n<=b:return tuple(mix(x,y,ease(n,a,b)) for x,y in zip(p,q))
    return path[-1][1:]

def read(path):
    return json.loads(path.read_bytes())

class Cut:
    def __init__(self,opts):
        self.a=opts
        self.size=(opts.width,opts.width*9//16)
        self.repo=opts.repo.resolve()
        self.folders={}
        self.proj={}
        self.plates={}
        self.inputs=set()
        self.stamp={}
        self.timings={}
        self.last=None
        self.at=-2
        self.lastview=None
        if opts.ledger:
            facts.validate(self.repo,opts.ledger.resolve())
            self.timings=read(opts.ledger/'timing.json')
            if not opts.preview and read(opts.ledger/'source.json')['probe']:raise ValueError('Probe capture')
        else:facts.validate(self.repo)
        if opts.preview and opts.preview_gap:
            self.patched=opts.preview_gap
        else:self.patched=None

    def load(self,shot):
        if shot in self.folders:return
        d=(self.a.extra if self.a.extra and shot in ACTIVE else self.a.plates)/shot
        if self.a.preview and self.a.proofs and (self.a.proofs/shot/'take.json').exists():
            d=self.a.proofs/shot
        geom=read(d/'take.json')
        lo,hi,_=next(v for v in SHOTS if v[2]==shot)
        if geom['shot']!=shot or geom['fps']!=30 or geom['width']<self.a.width:raise ValueError((shot,geom['width']))
        self.folders[shot]=d
        self.proj[shot]={int(r['f']):r['uv'] for r in read(d/'projection.json')}
        self.plates[shot]=sorted(int(p.stem) for p in d.glob('????.png') if p.stem.isdigit())
        if not self.a.preview:
            if self.plates[shot]!=list(range(hi-lo)) or sorted(self.proj[shot])!=self.plates[shot]:
                raise ValueError('Missing full frame or projection in '+shot)
        check={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (d/'projection.json',d/'take.json')}
        self.stamp[shot]=check
        if self.patched and shot=='boundary':
            self.override={k['f']:k['uv'] for k in read(self.patched/'projection.json')}

    @lru_cache(maxsize=3)
    def ui(self,name):
        with Image.open(self.a.ledger/name) as im:return im.convert('RGB')

    def live(self,which,n):
        lo,item=max((start,key) for start,key in CHANGES[which] if start<=n)
        step=n-lo
        image_name=item+(f'-{step:02d}' if step<self.timings[item]['frames'] else '')+'.png'
        img=self.ui(image_name)
        x,y,w=camera(which,n)
        s=img.width/1280.
        h=w*9./16.
        if not (x>=0 and y>=0 and x+w<=1280.01 and y+h<=720.01):raise ValueError((n,x,y,w))
        box=(s*x,s*y,s*(x+w),s*(y+h))
        title=gate(n,605,668,7) if which=='requestUI' else 0
        cover=gate(n,591,682,12) if which=='requestUI' else 0
        key=image_name,box,title,cover
        if self.lastview==key and n==self.at+1:return self.last
        self.lastview=key
        # Band-limit fine print on a downsample. The marks come from the real page.
        if s*w>=self.size[0]*1.075:
            out=img.resize(self.size,Image.Resampling.LANCZOS,box=box,reducing_gap=2)
        else:
            out=img.transform(self.size,Image.Transform.EXTENT,box,Image.Resampling.BICUBIC)
        if cover:
            shade(out,'header',cover,1.87,'#f6f3eb')
            label(out,'OpenClaw Skill   /   Qwen3 4B',960,55,60,BLACK,'headline',title,'cm',1370)
            label(out,'RUN REPLAY   v1.0.0    ·    RETIMED    ·    7 COMMANDS IN ONE SANDBOX',960,124,37,BLUE,'bold',title,'cm',1760)
        return out

    def picture(self,shot,f,n):
        if shot=='hold':shot,f='return',149
        if shot in CHANGES:return self.live(shot,n)
        self.load(shot)
        folder=self.folders[shot]
        index=f
        if self.patched and shot=='boundary' and 320<=f<=332:
            uv=self.override[f]
            folder=self.patched
        else:
            if self.a.preview:
                k=bisect.bisect_right(self.plates[shot],f)-1
                if k<0 or f-self.plates[shot][k]>self.a.stride-1:raise ValueError((shot,f,'Preview gap'))
                index=self.plates[shot][k]
            uv=self.proj[shot][index]
        self.inputs.add((shot,index))
        key=shot,index,str(folder)
        if self.lastview==key and n==self.at+1:return self.last
        self.lastview=key
        with Image.open(folder/f'{index:04d}.png') as p:
            if p.width*9!=16*p.height or p.width<self.size[0]:raise ValueError((shot,f,p.size))
            out=p.convert('RGB')
        if out.size!=self.size:out=out.resize(self.size,Image.Resampling.LANCZOS)
        return printwork.imprint(shot,out,uv,index)

    def frame(self,n):
        lo,hi,shot=next(r for r in SHOTS if r[0]<=n<r[1])
        im=self.picture(shot,n-lo,n)
        self.last=im
        self.at=n
        return im

def produce(opts):
    cut=Cut(opts)
    if opts.frames:
        opts.out.mkdir(parents=True,exist_ok=True)
        for n in map(int,opts.frames.split(',')):
            cut.frame(n).save(opts.out/f'{n:04}.png')
        return
    begin,last=round(opts.start*FPS),round(opts.end*FPS)
    if not (0<=begin<last<=2970):raise ValueError('Invalid interval')
    delivery=not opts.preview
    if delivery and (not opts.audio or opts.width!=1920 or (begin,last)!=(0,2970)):
        raise ValueError('Publication export requires the full mix and all frames.')
    name=opts.out
    if name.exists() or name.suffix!='.mp4':raise FileExistsError(name)
    name.parent.mkdir(parents=True,exist_ok=True)
    partial=name.with_suffix('.part.mp4')
    cmd=['ffmpeg','-n','-nostdin','-v','error','-f','rawvideo','-pixel_format','rgb24','-video_size',
         '%dx%d'%cut.size,'-framerate','30','-i','pipe:0']
    if opts.audio:
        cmd.extend(['-ss',f'{begin/FPS:.8f}','-i',str(opts.audio),'-map','0:v:0','-map','1:a:0',
                   '-c:a','aac','-b:a','384k','-ar','48000','-ac','2'])
    cmd.extend(['-t',f'{(last-begin)/FPS:.8f}','-map_metadata','-1','-map_chapters','-1','-vf',
                'scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p',
                '-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709',
                '-c:v','libx264','-threads',str(opts.threads),'-crf',str(opts.crf),'-g','60',
                '-profile:v','high','-level:v','4.1','-preset','slow' if delivery else 'veryfast',
                '-maxrate','6400k','-bufsize','9000k','-movflags','+faststart',str(partial)])
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    start=time.perf_counter()
    try:
        for n in range(begin,last):
            im=cut.frame(n)
            proc.stdin.write(im.tobytes())
            if n==begin or n%150==149:
                print('FRAME',n+1,'/',last,'elapsed',round(time.perf_counter()-start,2),flush=True)
        proc.stdin.close()
        if proc.wait():raise RuntimeError('Encoding failed')
        if delivery and len(cut.inputs)!=2220:raise ValueError('Unexpected exposure count')
        subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(partial),'-f','null','-'],check=True)
        partial.rename(name)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
    details=dict(preview=opts.preview,exposures=len(cut.inputs),from_frame=begin,through_frame=last-1,
                 width=opts.width,elapsed_s=round(time.perf_counter()-start,3),plates=cut.stamp,
                 digest=hashlib.sha256(name.read_bytes()).hexdigest())
    name.with_suffix('.json').write_text(json.dumps(details,indent=2)+'\n')
    if (begin,last)==(0,2970):captions.create(name.with_suffix('.en.vtt'))
    print('OK',len(cut.inputs),'plates',name.stat().st_size,'bytes',details['elapsed_s'],'s')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('out',type=Path)
    ap.add_argument('--plates',type=Path,required=True)
    ap.add_argument('--extra',type=Path)
    ap.add_argument('--ledger',type=Path)
    ap.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[1])
    ap.add_argument('--preview',action='store_true')
    ap.add_argument('--preview-gap',type=Path)
    ap.add_argument('--proofs',type=Path,help='Replace specific proof shots in the rehearsal only')
    ap.add_argument('--stride',type=int,choices=(1,2,3),default=2)
    ap.add_argument('--start',type=float,default=0)
    ap.add_argument('--end',type=float,default=99)
    ap.add_argument('--frames')
    ap.add_argument('--audio',type=Path)
    ap.add_argument('--width',type=int,choices=(640,960,1280,1920),default=1920)
    ap.add_argument('--threads',type=int,default=5)
    ap.add_argument('--crf',type=int,default=16)
    produce(ap.parse_args())
