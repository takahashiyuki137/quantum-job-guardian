"""Mix three existing original Sound recordings, with frame-accurate foley edits.

The input recordings are a 99 s instrumental, 19 s close mechanical effects
and 17 s surface movement effects. Publication carries the synchronized mix in
the film. No input files or account-specific continuation files are required
to review the film or run the product.
"""
from pathlib import Path
import json, math, sys, subprocess, hashlib
import numpy as np
from scipy.io import wavfile
from scipy import signal

RATE=48000
LENGTH=99
DIGESTS={
    'bed':'bfa624b7e2d8b3b3b59625ed2fbef7cd42ed93150eedd4356be6ca78e4704e81',
    'fx':'8ba580dd96ae5648ab9ed39aa577f9dd77ab396e9bfa98860109367fb88f5562',
    'moves':'ca70b7557f9009ab94d672f5992e8878f10f39d6645857ff68edd1d4f55e2aa7'
}
# Source, in, sync point, out. Sync is the attack of a cut for impacts.
CUTS={
  'ceramic':('fx',.024,.085,.28),'latch':('fx',4.005,4.070,4.32),
  'drawer':('fx',6.08,6.512,6.79),'stop':('fx',7.965,8.055,8.59),
  'bearing':('fx',11.126,11.39,12.06),'key':('fx',13.03,13.15,13.55),
  'sheet':('fx',15.06,15.16,15.63),'ink':('fx',17.034,17.12,17.52),
  'glide':('moves',.18,1.105,3.88),'swish':('moves',4.34,4.82,5.075),
  'turn':('moves',5.20,5.65,6.012),'slide':('moves',6.17,6.565,7.08),
  'servo':('moves',8.47,9.915,10.65),'ratchet':('moves',12.506,12.74,15.61)
}

def take(p,check=True):
    if check and hashlib.sha256(p.read_bytes()).hexdigest()!=DIGESTS[p.stem]:
        raise ValueError(p.name)
    sr,x=wavfile.read(p)
    assert sr==RATE and x.shape[1]==2 and x.dtype==np.int16
    return x.astype('float32')/32768.

def db(v):return 10**(v/20.)

def edit(folder,out):
    out.mkdir(exist_ok=False,parents=True)
    full=take(folder/'bed.wav')
    assert len(full)==LENGTH*RATE
    # Keep the recorded score intact. Ride the softer passages under close-ups.
    curves=[(0,-3),(2.4,-3),(4,0),(7.7,0),(8.6,-3),(18,-4),(28,-3),(35,-1),(37.93,-1),
            (38.37,-11),(39.42,-12),(41.91,0),(48.6,0),(49.83,-4),(51.75,-4),(55,.2),
            (58,0),(59,-5),(61,-4),(63,.3),(67,-1),(68,-4),(73,-2),(76,1),(85,1),(89,-2),
            (91.32,-4),(93,-3),(95,-3),(97,-1),(99,-10)]
    for (s,l),(e,r) in zip(curves,curves[1:]):
        a,b=round(s*RATE),round(e*RATE)
        full[a:b]*=np.linspace(db(l),db(r),b-a,dtype='float32')[:,None]
    tracks={n:take(folder/(n+'.wav')) for n in ('moves','fx')}
    effects=np.zeros_like(full)
    log=[]
    def spot(name,t,level,pan=0,speed=1.,until=None):
        key,start,sync,end=CUTS[name]
        if until is not None:end=min(end,sync+until*speed)
        clip=tracks[key][round(start*RATE):round(end*RATE)].copy()
        if speed!=1.:clip=signal.resample_poly(clip,100,round(speed*100),axis=0)
        a=round((t-(sync-start)/speed)*RATE)
        assert 0<=a<len(full)-len(clip)
        # Cut only in existing recordings. Keep the recorded stereo image.
        clip*=db(level)/np.max(np.abs(clip))
        clip[:200]*=np.linspace(0,1,200)[:,None]
        clip[-800:]*=np.linspace(1,0,800)[:,None]
        clip[:,0]*=math.sqrt(1-pan)
        clip[:,1]*=math.sqrt(1+pan)
        effects[a:a+len(clip)]+=clip
        log.append(dict(source=name,sync_s=round(t,4),frame=round(30*t),peak_dbfs=level,pan=pan,speed=speed))
    spot('glide',1.22,-25,-.03,.86)
    spot('ratchet',.46,-38,.14,1.06)
    spot('drawer',3.17,-24,-.14,1.05)
    spot('ceramic',3.687,-15,-.36)
    spot('latch',4.112,-14,.32,.92)
    spot('servo',7.456,-37,.0,.72)
    spot('glide',9.94,-21,.0,1.21)
    spot('latch',10.94,-20,.09,.88)
    spot('swish',11.61,-22,-.35,.85)
    spot('turn',12.32,-21,.33,.9)
    spot('sheet',12.17,-19,-.33)
    spot('ink',12.81,-18,.25)
    # A short carbon slip runs out of the left slot and goes back unissued.
    spot('slide',13.655,-24,-.46,1.08)
    spot('latch',14.115,-22,-.62,1.15)
    spot('swish',15.925,-25,-.37,.85)
    spot('key',16.357,-23,-.24,.92)
    spot('servo',17.32,-26,0,.8)
    spot('slide',17.92,-24)
    spot('sheet',18.04,-21)
    for i,x in enumerate((22.7,24.36667,25.8,28.16667)):
        spot('key' if i%2 else 'latch',x,-22 if i%2 else -24,(i-2)*.10,1+.04*i)
    spot('swish',26.108,-24,.2)
    spot('turn',28.483,-22,-.2)
    spot('bearing',31.085,-30,-.2,1.22)
    spot('glide',32.97,-24,-.08,1.30)
    spot('ceramic',33.5,-21)
    spot('swish',33.86,-26,.40,.78)
    spot('drawer',35.52,-23,.02,.84)
    spot('ink',35.705,-17,.01,.82)
    spot('servo',37.77,-26,-.32,.88,until=.64)
    # The jaws are fully closed when the POST hits at boundary frame 225.
    spot('stop',38.5,-9,.04,.92)
    spot('latch',38.548,-17,.11,1.03)
    spot('bearing',38.808,-31,-.08,.87)
    spot('turn',40.84,-26,-.36,.83)
    spot('drawer',41.432,-24,.0,1.12)
    spot('ceramic',41.455,-22,.0,1.08)
    spot('slide',42.618,-23,-.26,.82)
    spot('ceramic',43.,-19,.03,.92)
    spot('turn',43.503,-26,.38,.82)
    spot('sheet',45.035,-21,-.22,.86)
    spot('ink',45.239,-17,.11)
    spot('key',48.002,-21,.17)
    spot('glide',49.56,-32,.17,1.42)
    spot('servo',54.27,-28,.02,.66)
    spot('sheet',54.79,-18,-.41)
    spot('sheet',54.89,-18,.41,.90)
    spot('latch',55.12,-22,-.41)
    spot('turn',56.32,-23,.4,.78)
    spot('key',57.22,-20,.44,.86)
    spot('slide',58.52,-23,.35,.7)
    spot('stop',59.10,-12,.33,.99)
    spot('latch',59.163,-19,.34,.94)
    spot('drawer',60.93,-22,.40)
    spot('servo',62.85,-27,.37,.94)
    spot('sheet',63.10,-18,.29,.77)
    spot('ceramic',64.18,-21,.23)
    spot('swish',64.64,-23,.31)
    spot('ink',64.93,-15,.29)
    spot('glide',66.45,-31,.10,1.41)
    spot('key',68.,-20,.12)
    spot('slide',73.69,-30,.13,.94)
    for i,sw in enumerate(('swish','turn','slide')):
        t=76+.12+i*1.15+.736
        spot(sw,t-.31,-19,-.27,.94)
        spot('ink',t,-18,.17,1.-i*.07)
    spot('drawer',79.93,-24,.37,1.0)
    spot('stop',80.007,-11,.28,.83)
    spot('ceramic',80.063,-20,.2)
    spot('slide',80.592,-26,.31)
    spot('servo',83.72,-31,.19,.86)
    spot('ratchet',84.74,-26,.30,1.14)
    for i in range(15):
        # The three five-read paths have no extra pin. These are trial slots.
        if i not in (3,6,14):
            spot('latch',82+5.287+.128*i+.277,-30+.6*(i%3),.08+.164*(i//5),1+.04*(i%4))
    spot('turn',91.773,-27,-.18,.81)
    spot('sheet',92.06,-21,-.18)
    spot('ceramic',93.69,-25,.24)
    # Short stereo room reflections of the isolated effects, dry music retained.
    room=effects.copy()
    for ms,amount in ((19,-21),(36,-25),(71,-28),(99,-33)):
        n=round(ms*RATE/1000)
        room[n:]+=effects[:-n,::-1]*db(amount)
    # Keep the dry fibres present without over-accenting paper sibilance.
    dull=signal.sosfilt(signal.butter(2,4400,fs=RATE,output='sos'),room,axis=0).astype('float32')
    full+=db(-3.6)*(.71*room+.29*dull)
    full=signal.sosfilt(signal.butter(2,27,fs=RATE,btype='highpass',output='sos'),full,axis=0).astype('float32')
    full[-48000:]*=np.linspace(1.,0.,48000,dtype='float32')[:,None]
    raw=out/'edit.wav'
    wavfile.write(raw,RATE,full)
    (out/'edits.json').write_text(json.dumps(sorted(log,key=lambda r:r['sync_s']),indent=2)+'\n')
    # Two-pass programme normalization. Avoid clipping on lossy reproduction.
    def run(cmd):
        return subprocess.run(['ffmpeg','-nostdin','-hide_banner','-n',*cmd],capture_output=True,check=True).stderr.decode(errors='replace')
    target='loudnorm=I=-16:TP=-2.0:LRA=10:print_format=json'
    def measure(file):
        t=run(['-i',str(file),'-af',target,'-f','null','-'])
        return json.loads(t[t.rfind('{'):t.rfind('}')+1])
    st=measure(raw)
    opts=target+':measured_I={input_i}:measured_TP={input_tp}:measured_LRA={input_lra}:measured_thresh={input_thresh}:offset={target_offset}:linear=true'.format(**st)
    dest=out/'master.wav'
    run(['-i',str(raw),'-map_metadata','-1','-af',opts,'-ar','48000','-ac','2','-c:a','pcm_s24le',str(dest)])
    result=dict(raw=st,master=measure(dest))
    (out/'levels.json').write_text(json.dumps(result,indent=2))
    print(len(log),'edits',result,flush=True)

if __name__=='__main__':
    edit(Path(sys.argv[1]),Path(sys.argv[2]))
