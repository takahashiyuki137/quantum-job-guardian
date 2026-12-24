"""Second unit for the mechanical desk. All shots share the lens and material library.

Run in a background Blender with shoot.py --insert. The output is a clean plate
and a per-frame perspective map for the print. Only the printed layer uses data.
"""
import os, sys, math, json, time, hashlib, re
from pathlib import Path
from math import sin, cos, exp, pi, radians
import bpy
from mathutils import Vector
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import mill as m
from mill import Mill, mark_ticket, ease, mix, smooth, sat, camera
COUNTS = {'signal':270, 'fork':540, 'witness':180, 'batch':300, 'decision':90}
STUDIES = {'signal':[0,47,106,137,176,226,268], 'fork':[16,87,179,237,286,369,440,512],
           'batch':[0,83,126,186,260], 'witness':[0,35,69,104,121,163], 'decision':[0,12,47,78,88]}
args=m.ap.parse_args(sys.argv[sys.argv.index('--')+1:])
m.args=args
assert re.fullmatch('[a-zA-Z0-9_-]{1,50}',args.out)
OUT=ROOT/args.out
assert OUT.resolve().parent==ROOT
OUT.mkdir(exist_ok=True)
FPS=30

def rect(d,name,x,y,z,w,h):
    for key,dx,dy in [('TL',-1,1),('TR',1,1),('BR',1,-1),('BL',-1,-1)]:
        d[name+'_'+key]=(x+dx*w*.5,y+dy*h*.5,z)
    d[name]=(x,y,z)

def ring(d, pos, r, depth, mat):
    d.stud(pos,r,depth,mat,b=depth*.17,segments=42)

def spring(dt,amp=.011):
    return amp*exp(-dt*16)*sin(dt*34) if dt>=0 else 0.

def signal():
    # Continue on the last dolly mark. The reader drops away under a
    # separate transfer carriage while the caller's red pair stays in view.
    pose0=m.desk('opening')
    pose0(9.)
    rack=[]
    for ob in m.scene.objects:
        if ob.name.startswith(('Machined rack','Queue ','Lift ')):
            rack.append((ob,ob.location.copy()))
    caller=[m.scene.objects[n] for n in ('Q-17','Q-42')]
    queue=[m.add('Receipt '+str(i),m.ticket('Reply '+str(i),mat,i+1,True))
           for i,mat in enumerate((m.blue,m.paper))]
    casing=Mill()
    casing.slab((-.32,0,-.235),8.16,4.82,.294,m.sleeve,.267,.078)
    casing.slab((-.32,0,-.085),8.10,4.74,.090,m.alloy,.219,.038)
    casing.slab((-.32,0,-.026),8.08,4.72,.086,m.ink,.211,.036)
    for y in [-.67,.67]:
        casing.slab((.025,y,.018),4.085,1.182,.069,m.black,.125,.027)
        for sign in [-1,1]:
            casing.slab((0,y+sign*.565,.06),4.01,.046,.02,m.alloy,.019,.006)
            casing.slab((0,y+sign*.33,.064),4.034,.11,.054,m.slide,.032,.009)
            casing.slab((0,y+sign*.334,.097),4.03,.048,.012,m.silver,.021,.004)
        for x in [-3.30,2.837]:
            casing.screw(x,y,.023,.058,3.8+x,True)
        for x in [-.92,.92]:
            casing.slab((x,y,.147),1.41,.914,.133,m.edge,.053,.015)
            casing.slab((x,y,.295),1.238,.789,.221,m.sleeve,.048,.017)
            casing.slab((x,y,.413),1.32,.808,.026,m.silver,.061,.006)
        casing.slab((-2.674,y-.262,.022),.887,.021,.009,m.alloy,.009,.002)
        for i in range(4):
            casing.slab((2.289+.096*i,y,.027),.044,.445,.036,m.black,.022,.009)
    for x in (-4.04,3.365):
        casing.slab((x,0,.052),.322,4.71,.122,m.silver,.108,.043)
        casing.slab((x,0,.113),.068,4.37,.009,m.sleeve,.023,.002)
    for y in (-1.83,1.83):
        casing.slab((-.33,y,.022),6.95,.028,.01,m.black,.008,.003)
        for x in (-3.49,2.855):casing.screw(x,y-.138,.024,.069,x,True)
    tray=casing.place('Transfer carrier')
    # A break between the return path and the ticket bed. The two
    # undercarriage rollers continue independently.
    wheels=[]
    for i in range(2):
        ringbase=Mill()
        ring(ringbase,(0,0,0),.132,.026,m.black)
        ring(ringbase,(0,0,.015),.103,.022,m.alloy)
        for j in range(6):
            a=pi*j/3
            ringbase.stud((.074*cos(a),.074*sin(a),.028),.014,.009,m.ink,segments=9)
        ringbase.screw(0.,0.,.029,.041)
        wheels.append(ringbase.place('Register wheel '+str(i)))
    def pose(t):
        marks={}
        sink=ease(t,.08,1.94)
        travel=ease(t,.55,2.46)
        elevate=ease(t,-.03,2.95)
        rise=ease(t,1.63,2.97)
        slide=ease(t,6.54,8.59)
        push=ease(t,7.21,9.2)
        # Return the caller pair to the registration marks on the replay page.
        # Hold the queue on its lower rail while the reader tracks up to the client.
        align=ease(t,7.20,8.96)
        for ob,base in rack:ob.location=base+Vector((.15*travel,0,-2.65*sink))
        tray.location=(0,5.2*(1-travel),-.82*(1-rise)-.11)
        for i,wh in enumerate(wheels):
            wh.location=tray.location+Vector((1.52 if i else -1.52,0,.12))
            wh.rotation_euler.z=(1 if i else -1)*(t*.9+rise*2.3)
        for i,s in enumerate([-1,1]):
            c=caller[i]
            c.location=(s*(.8455+.0745*travel-.0635*align),.67*travel+.48*slide,
                        .636+.153*ease(t,0,1.2)-.268*rise+spring(t-2.97))
            mark_ticket(marks,c.name,*c.location)
            begin=1.54+i*.64
            p=ease(t,begin,begin+1.63)
            q=queue[i]
            q.location=(s*(.92+3.92*(1-p)),-.67+.599*slide*(1-align),
                        .521-.399*(1-rise)+.137*slide*(1-align)+spring(t-begin-1.63))
            mark_ticket(marks,'queue'+str(i),*q.location)
        for k,y in [('client',.67),('queue',-.67)]:
            rect(marks,k+'Label',-2.64,y,.06+tray.location.z,.91,.244)
        look=(mix(0,-.377,elevate)+.375*push,mix(0,.017,elevate)-.138*push,.614-.212*elevate+.223*push)
        eye=tuple(mix(a,b,align) for a,b in zip(look,(0.,1.15,.521)))
        focus=(0,mix(-.3*slide,1.15,align),mix(.636-.105*rise+.116*push,.521,align))
        camera(eye,mix(6.87+3.13*elevate-3.05*push,6.84,align),-5.66+5.66*elevate,
               mix(66+21*elevate+2.4*push,89.8,align),focus,.192+.191*elevate-.153*slide)
        return marks
    return pose

def shoot(shot):
    dest=OUT/shot
    dest.mkdir(exist_ok=True)
    m.setup('opening')
    if shot=='signal': pose=signal()
    elif shot=='decision':
        from witness import decision
        pose=decision(m,rect,spring)
    elif shot=='witness':
        from witness import witness
        pose=witness(m,rect,spring)
    else:
        from action import fork, batch
        pose=(fork if shot=='fork' else batch)(m,rect,spring)
    scene=m.scene
    count=COUNTS[shot]
    scene.frame_end=count-1
    if args.frames=='study': frames=STUDIES[shot]
    elif args.frames=='half': frames=list(range(0,count,2))
    else:
        m.COUNTS[shot]=count
        frames=m.frame_list(shot)
    extra=['witness.py'] if shot in ('decision','witness') else ['action.py'] if shot!='signal' else []
    identity={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in ['inserts.py','mill.py']+extra}
    const={k:v for k,v in vars(args).items() if k not in {'out','shots','frames','project_only'}}
    const.update(shot=shot,sources=identity,length=count,fps=FPS,origin='top left',blender=bpy.app.version_string)
    manifest=dest/'take.json'
    if manifest.exists() and json.loads(manifest.read_text())!=const:raise RuntimeError('Choose a new take directory')
    manifest.write_text(json.dumps(const,indent=2))
    movers=[o for o in scene.objects if o.type=='MESH' and not o.name.startswith('Window reveal')]
    trace=[]
    states={}
    for f in range(-1,count+1):
        marks=pose(f/FPS)
        if args.motion:
            for obj in movers+[m.cam]:
                for attr in ('location','rotation_euler','scale'):
                    vec=tuple(getattr(obj,attr))
                    key=(obj.name,attr)
                    if key not in states or vec!=states[key][0]:
                        if key in states and f-states[key][1]>1:
                            getattr(obj,attr)[:] = states[key][0]
                            obj.keyframe_insert(data_path=attr,frame=f-1)
                            getattr(obj,attr)[:] = vec
                        obj.keyframe_insert(data_path=attr,frame=f)
                        states[key]=(vec,f)
            for attr in ('focus_distance','aperture_fstop'):
                m.cam.data.dof.keyframe_insert(data_path=attr,frame=f)
        if 0<=f<count:
            bpy.context.view_layer.update()
            trace.append(dict(f=f,t=round(f/FPS,7),uv=m.project(marks)))
    (dest/'projection.json').write_text(json.dumps(trace,separators=(',',':')))
    print('PLATE',shot,'frames',len(frames),'objects',len(scene.objects),'faces',sum(len(mesh.polygons) for mesh in bpy.data.meshes),flush=True)
    if args.project_only:return
    for f in frames:
        final=dest/f'{f:04d}.png'
        if final.is_file() and final.stat().st_size>100:continue
        began=time.perf_counter()
        temp=dest/f'{f:04d}.part.png'
        scene.frame_set(f)
        if not args.motion:pose(f/FPS)
        bpy.context.view_layer.update()
        scene.render.filepath=str(temp)
        bpy.ops.render.render(write_still=True)
        assert temp.stat().st_size>100
        os.replace(temp,final)
        print(f'PLATE {shot} {f:04d} {time.perf_counter()-began:.3f}s {final.stat().st_size}b',flush=True)

for unit in args.shots.split(','):
    assert unit in COUNTS
    shoot(unit)
