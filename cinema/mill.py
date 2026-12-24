"""Original mechanical ticket reader. Run through shoot.py in standalone background Blender.
All frame numbers are zero based. One modeling unit stands for 10 cm of machine width.
"""
import argparse, hashlib, json, math, os, random, re, sys, time
from pathlib import Path
from math import sin, cos, sqrt, pi, radians, exp
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Euler, Vector
ROOT=Path(__file__).resolve().parent
FPS=30
COUNTS={'opening':270,'boundary':420,'return':150}
STUDY={'opening':[12,137,249],'boundary':[53,237],'return':[55]}
ap=argparse.ArgumentParser()
ap.add_argument('--out',required=True)
ap.add_argument('--variant',choices=['A','B'],default='A')
ap.add_argument('--shots',default='opening,boundary,return')
ap.add_argument('--frames',default='study',help='study, all, or comma-separated 0:99:3 inclusive slices')
ap.add_argument('--width',type=int,default=640)
ap.add_argument('--samples',type=int,default=6)
ap.add_argument('--device',default='CPU',choices=['CPU','OPTIX','CUDA'])
ap.add_argument('--bounces',type=int,default=1)
ap.add_argument('--depth',default='8',choices=['8','16'])
ap.add_argument('--denoise',type=int,default=1)
ap.add_argument('--gpu-denoise',action='store_true')
ap.add_argument('--motion',type=float,default=0.)
ap.add_argument('--dof',type=float,default=1.)
ap.add_argument('--project-only',action='store_true')
ap.add_argument('--transform',default='Khronos PBR Neutral')
args=ap.parse_args(sys.argv[sys.argv.index('--')+1:] if __name__=='__main__' else ['--out','external'])
if not bpy.app.background or bpy.data.filepath or '--factory-startup' not in sys.argv:raise RuntimeError("Require unbound background session")
if not re.match('^[a-zA-Z0-9_-]{1,50}$',args.out): raise ValueError(args.out)
OUT=ROOT/args.out
if __name__=='__main__':OUT.mkdir(exist_ok=True)
assert OUT.resolve().parent==ROOT
B=args.variant=='B'
def sat(x):return min(1.,max(0.,x))
def clamp(t,a,b):return sat((t-a)/(b-a))
def ease(t,a=0.,b=1.):
    p=clamp(t,a,b)
    return p**3*(10+p*(-15+6*p))
def smooth(t,a=0.,b=1.):
    p=clamp(t,a,b)
    return p*p*(3-2*p)
def mix(a,b,t):return a+(b-a)*t
def lin(c):
    v=[int(c[i:i+2],16)/255 for i in (0,2,4)]
    return tuple((x/12.92 if x<.04045 else ((x+.055)/1.055)**2.4) for x in v)
def material(tag,rgb,rough=.44,metal=0.,shine=.38,grain=0):
    m=bpy.data.materials.new('MAT_'+tag)
    m.diffuse_color=(*lin(rgb),1)
    m.use_nodes=True
    tree=m.node_tree
    shader=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED')
    shader.inputs['Base Color'].default_value=m.diffuse_color
    shader.inputs['Roughness'].default_value=rough
    shader.inputs['Metallic'].default_value=metal
    shader.inputs['Specular IOR Level'].default_value=shine
    if grain:
        co=tree.nodes.new('ShaderNodeTexCoord')
        noise=tree.nodes.new('ShaderNodeTexNoise')
        noise.noise_dimensions='3D'
        noise.inputs['Scale'].default_value=grain
        noise.inputs['Detail'].default_value=1.3
        noise.inputs['Roughness'].default_value=.58
        bump=tree.nodes.new('ShaderNodeBump')
        bump.inputs['Strength'].default_value=.21 if grain>40 else .095
        bump.inputs['Distance'].default_value=.0013
        tree.links.new(co.outputs['Object'],noise.inputs['Vector'])
        tree.links.new(noise.outputs['Fac'],bump.inputs['Height'])
        tree.links.new(bump.outputs['Normal'],shader.inputs['Normal'])
    return m
def add(name,data,xyz=(0,0,0),rot=(0,0,0)):
    obj=bpy.data.objects.new(name,data)
    scene.collection.objects.link(obj)
    obj.location=xyz
    obj.rotation_euler=rot
    return obj
def light(name,typ,power,color,xyz,target=(0,0,0),size=1,height=None):
    data=bpy.data.lights.new('LGT_'+name,typ)
    data.energy=power
    data.color=lin(color)
    if typ=='AREA':
        data.shape='RECTANGLE'
        data.size=size
        data.size_y=height or size
    if typ=='SUN':
        data.angle=radians(size)
    obj=add(data.name,data,xyz)
    obj.rotation_euler=(Vector(target)-Vector(xyz)).to_track_quat('-Z','Y').to_euler()
    return obj
def setup(shot):
    global scene,cam,ivory,linen,red,blue,ink,black,alloy,silver,paper,sleeve,pale,brass,felt,slide,stone,edge
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.name='Ledger | '+shot
    scene.unit_settings.scale_length=.1
    scene.render.engine='CYCLES'
    c=scene.cycles
    if args.device=='CPU':
        c.device='CPU'
    else:
        prefs=bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type=args.device
        prefs.refresh_devices()
        matches=[]
        for d in prefs.devices:
            d.use=(d.type==args.device)
            if d.use:matches.append(d.name)
        if len(matches)!=1:raise RuntimeError('One matching GPU required, found '+str(len(matches)))
        c.device='GPU'
        print('PLATE device',args.device,matches[0],flush=True)
    c.samples=args.samples
    c.max_bounces=args.bounces
    c.diffuse_bounces=args.bounces
    c.glossy_bounces=min(args.bounces,1)
    c.transmission_bounces=0
    c.volume_bounces=0
    c.caustics_reflective=False
    c.caustics_refractive=False
    c.sample_clamp_indirect=2.2
    c.use_adaptive_sampling=False
    c.seed=339
    c.use_animated_seed=False
    c.use_denoising=bool(args.denoise)
    c.denoiser='OPENIMAGEDENOISE'
    c.denoising_use_gpu=bool(args.gpu_denoise and args.device!='CPU')
    c.denoising_prefilter='ACCURATE'
    c.denoising_input_passes='RGB_ALBEDO_NORMAL'
    c.denoising_quality='HIGH'
    r=scene.render
    r.fps=FPS
    r.fps_base=1
    r.resolution_x=args.width
    r.resolution_y=round(9*args.width/16)
    r.resolution_percentage=100
    r.image_settings.file_format='PNG'
    r.image_settings.color_mode='RGB'
    r.image_settings.color_depth=args.depth
    r.image_settings.compression=24
    r.use_persistent_data=True
    r.use_motion_blur=bool(args.motion)
    r.motion_blur_position='CENTER'
    r.motion_blur_shutter=args.motion
    r.dither_intensity=.65
    scene.frame_start=0
    scene.frame_end=COUNTS[shot]-1
    scene.view_settings.view_transform=args.transform
    scene.world=bpy.data.worlds.new('Studio')
    scene.world.use_nodes=True
    bg=next(n for n in scene.world.node_tree.nodes if n.type=='BACKGROUND')
    bg.inputs[0].default_value=(*lin('cedeef' if B else 'e6edf7'),1)
    bg.inputs[1].default_value=.22 if B else .325
    light('Window','SUN',4.35 if B else 3.25,'fff1dc' if B else 'fff4e6',(-6.5,4.35 if B else 2.9,5.5),size=5.5 if B else 8.)
    light('Frosted bounce','AREA',385 if B else 215,'fff5ec',(5,4,5.5),size=6.3,height=1.65)
    data=bpy.data.cameras.new('CAM_Prime')
    data.sensor_width=36
    data.clip_start=.035
    data.clip_end=180
    data.dof.use_dof=bool(args.dof)
    data.dof.aperture_blades=8
    data.lens={'opening':63 if B else 58,'boundary':58 if B else 67,'return':72}[shot]
    cam=add('CAM_'+shot,data)
    scene.camera=cam
    ivory=material('Unbleached porcelain','f7f2e6',.3,shine=.36,grain=103)
    paper=material('Fired paper','fff9ed',.385,shine=.24,grain=122)
    linen=material('Porcelain body','dfd9ca',.44,shine=.32)
    pale=material('Cut enamel','e7e2d6',.37,shine=.3)
    red=material('Vermilion','ff4619',.31,shine=.215,grain=133)
    blue=material('Ultramarine','2143ee',.325,shine=.235,grain=133)
    ink=material('Ink','22252b',.6,shine=.16)
    black=material('Recess','111416',.74,shine=.14)
    felt=material('Backing felt','292926' if B else '514b40',.89,shine=.1)
    alloy=material('Machined alloy','b4b1ac',.33,.67)
    silver=material('Ground steel','f2efe6',.23,.81)
    brass=material('Champagne metal','c9ac72',.32,.72)
    stone=material('Limestone','d5cdbb' if not B else '282a2c',.63,shine=.25,grain=45)
    sleeve=material('Blackened press','272a2e',.31,.48)
    slide=material('Satin black','434448',.4,.58)
    edge=material('Edge recess','9e988b',.46,.23)
    print('PLATE setup',shot,bpy.app.version_string,scene.render.threads,'threads,',args.device,'OIDN GPU=',c.denoising_use_gpu,flush=True)

# A path holds the centre and planar outward normal of each bevel point.
def path(w,h,r,scallop=None,steps=7):
    r=min(w/2-1e-5,h/2-1e-5,r)
    points=[]
    for k,(sx,sy) in enumerate(((1,1),(-1,1),(-1,-1),(1,-1))):
        x=sx*(w/2-r)
        y=sy*(h/2-r)
        for j in range(steps+1):
            a=(k+j/steps)*pi/2.
            points.append((x+r*cos(a),y+r*sin(a),cos(a),sin(a)))
        if scallop and k in (0,2):
            cx,rr=scallop
            sign=1 if k==0 else -1
            f=rr*.29
            d=sqrt((rr+f)**2-f*f)
            u=math.asin(f/(rr+f))
            for j in range(5):
                a=mix(pi/2,pi-u,j/4)
                points.append((cx+sign*(d+f*cos(a)),sign*(h/2-f+f*sin(a)),sign*cos(a),sign*sin(a)))
            for j in range(1,19):
                a=mix(pi-u,u,j/18)
                points.append((cx-sign*rr*cos(a),sign*(h/2-rr*sin(a)),sign*cos(a),sign*sin(a)))
            for j in range(1,5):
                a=mix(u,pi/2,j/4)
                points.append((cx+sign*(-d+f*cos(a)),sign*(h/2-f+f*sin(a)),sign*cos(a),sign*sin(a)))
    return points
class Mill:
    def __init__(self):
        self.p=[];self.n=[];self.f=[];self.mats=[];self.ix=[]
    def gid(self,mat):
        if mat not in self.mats:self.mats.append(mat)
        return self.mats.index(mat)
    def face(self,f,material):
        self.f.append(f);self.ix.append(self.gid(material))
    def extrude(self,loop,xyz,levels,angle=0.,tilt=0):
        prior=[]
        x0,y0,z0=xyz
        co=cos(angle);si=sin(angle)
        ct=cos(tilt);st=sin(tilt)
        for k,(offset,z,arc,mat) in enumerate(levels):
            ids=[]
            for x,y,nx,ny in loop:
                dx=x-offset*nx
                dy=y-offset*ny
                ids.append(len(self.p))
                self.p.append((x0+dx*co-dy*si,y0+(dx*si+dy*co)*ct-z*st,z0+(dx*si+dy*co)*st+z*ct))
                vx=(nx*co-ny*si)*cos(arc)
                vy=(nx*si+ny*co)*cos(arc)
                vz=sin(arc)
                self.n.append((vx,vy*ct-vz*st,vy*st+vz*ct))
            if k==0:self.face(tuple(reversed(ids)),mat)
            else:
                for i,a in enumerate(prior):
                    j=(i+1)%len(prior)
                    self.face((a,prior[j],ids[j],ids[i]),mat)
            prior=ids
        self.face(tuple(ids),levels[-1][3])
    def slab(self,xyz,w,h,d,mat,r=.04,b=.014,scallop=None,steps=6,bs=3,angle=0.,tilt=0):
        b=max(.00001,min(b,r*.94,d*.49,w*.49,h*.49))
        levels=[]
        for s in (-1,1):
            for j in range(bs+1):
                a=(j/bs-(1 if s<0 else 0))*pi/2
                levels.append((b*(1-cos(a)),s*(d/2-b)+b*sin(a),a,mat))
        self.extrude(path(w,h,r,scallop,steps),xyz,levels,angle,tilt)
    def stud(self,xyz,r,d,mat,b=None,segments=22,tilt=0):
        b=min(b if b is not None else .004,r*.45,d*.485)
        loop=[(r*cos(2*pi*j/segments),r*sin(2*pi*j/segments),cos(2*pi*j/segments),sin(2*pi*j/segments)) for j in range(segments)]
        self.extrude(loop,xyz,[(b,-d/2,-pi/2,mat),(0,-d/2+b,0,mat),(0,d/2-b,0,mat),(.28*b,d/2-.29*b,pi/4,mat),(b,d/2,pi/2,mat)],tilt=tilt)
    def screw(self,x,y,z,r=.069,rotation=.46,dark=False):
        self.stud((x,y,z+.0005),r,.003,black if dark else edge,segments=28)
        self.stud((x,y,z+.002),r*.83,.008,slide if dark else silver,segments=28)
        self.slab((x,y,z+.0065),r*1.16,.012,.002,black,.005,.0006,angle=rotation,steps=2,bs=1)
    def mesh(self,name):
        mesh=bpy.data.meshes.new('SM_'+name)
        mesh.from_pydata(self.p,[],self.f)
        mesh.update()
        for m in self.mats:mesh.materials.append(m)
        mesh.polygons.foreach_set('material_index',self.ix)
        mesh.polygons.foreach_set('use_smooth',[True]*len(self.f))
        mesh.normals_split_custom_set_from_vertices(self.n)
        return mesh
    def place(self,name,xyz=(0,0,0),rot=(0,0,0)):
        return add(name,self.mesh(name),xyz,rot)

def slab(name,xyz,w,h,d,mat,r=.04,b=.014,**kw):
    m=Mill()
    m.slab((0,0,0),w,h,d,mat,r,b,**kw)
    return m.place(name,xyz)
def ticket(name,glaze,variant=0,packet=False):
    # Paired edge scallops index the narrow, punched stub. The flat image area accepts overlaid typography.
    m=Mill()
    cut=(.486,.071)
    step=12 if glaze in (red,blue) else 6
    m.slab((0,0,-.114),1.602,.987,.21,glaze,.104,.02,cut,steps=step,bs=4)
    m.slab((0,0,-.023),1.598,.983,.046,glaze,.102,.0203,cut,steps=step,bs=4)
    m.slab((0,0,-.233),1.48,.887,.055,sleeve if packet else alloy,.087,.018)
    m.slab((0,0,-.265),1.402,.815,.064,ink if packet else linen,.076,.015)
    # The three feed holes and an asymmetrical metal ferrule remain clear of overlaid type.
    for yy in (-.264,0,.264):
        m.stud((.644,yy,.0004),.042,.003,black if glaze in (red,blue) else edge,segments=20)
        m.stud((.644,yy,.002),.029,.0026,ink if glaze not in (red,blue) else black,segments=20)
    for i in range(11):
        m.slab((cut[0],(i-5)*.065,.0005),.009,.032,.002,ink if glaze in (red,blue) else edge,.003,.0005,steps=1,bs=1)
    m.slab((-.601,.329,.001),.171,.028,.003,ink if glaze!=blue else paper,.013,.001,steps=4,bs=1)
    if variant%3:
        m.slab((-.47,.329,.001),.048,.028,.003,ink if glaze!=blue else paper,.013,.001,steps=3,bs=1)
    for i in range(3 if glaze in (blue,red) else 2+variant%4):
        w=[.015,.028,.011,.032][(variant+i)%4]
        m.slab((-.664+i*.046,-.342,.0005),w,.072,.002,ink if glaze!=blue else paper,.004,.0005,steps=1,bs=1)
    return m.mesh(name)

def mark_ticket(markers,name,x,y,z):
    markers[name]=(x,y,z)
    for key,dx,dy in (
        ('type',-.115,0),('left',-.719,0),('right',.415,0),('top',-.115,.311),('bottom',-.115,-.311),
        ('TL',-.799,.4915),('TR',.799,.4915),('BR',.799,-.4915),('BL',-.799,-.4915),
        ('type_TL',-.719,.265),('type_TR',.415,.265),('type_BR',.415,-.265),('type_BL',-.719,-.265)):
        markers[name+'_'+key]=(x+dx,y+dy,z)

def camera(look,distance,az,elevation,focus,stop):
    a=radians(az); e=radians(elevation)
    cam.location=Vector(look)+Vector((sin(a)*cos(e),-cos(a)*cos(e),sin(e)))*distance
    cam.rotation_euler=(Vector(look)-cam.location).to_track_quat('-Z','Y').to_euler()
    cam.data.dof.focus_distance=(Vector(focus)-cam.location).dot((Vector(look)-cam.location).normalized())
    cam.data.dof.aperture_fstop=max(.05,stop/max(.05,args.dof))

def desk(shot):
    batch=Mill()
    batch.slab((0,0,-1.04),90,90,.48,stone,.5,.1)
    batch.slab((2.52,0,-.54),15.82,14.01,.536,sleeve if B else linen,.29,.122)
    batch.slab((2.52,0,-.29),15.544,13.71,.075,black,.192,.025)
    batch.slab((2.52,0,-.411),15.43,13.61,.362,felt,.167,.071)
    for x in (-5.351,10.38):
        batch.slab((x,0,-.205),.482,13.95,.38,sleeve if B else ivory,.126,.065)
        batch.slab((x,0,-.015),.105,13.358,.019,alloy,.05,.008)
        for y in (-6.85,-4.5,4.5,6.85):
            batch.screw(x,y,.002,.09,y*.78,B)
    for y in (-6.483,6.483):
        batch.slab((2.52,y,-.228),15.27,.24,.333,sleeve if B else ivory,.087,.039)
        batch.slab((2.52,y,-.06),14.72,.056,.015,alloy,.024,.006)
    for j in range(-5,6):
        y=j*1.112
        for sign in [-1,1]:
            batch.slab((2.52,y+sign*.395,-.172),15.137,.093,.121,alloy,.02,.012)
        batch.slab((2.52,y-.55,-.188),15.137,.048,.151,sleeve if B else edge,.021,.011)
    batch.place('Machined rack')
    # Bar of distant shade, invisible to primary rays.
    for j,(x,w) in enumerate(((-11. if B else -13.05,7.3),(-6.5 if B else -8.55,.42))):
        shade=slab('Window reveal '+str(j),(x,5.3,4.),w,45,.1,black)
        shade.rotation_euler.z=radians(-25 if B else 27)
        shade.visible_camera=False
        shade.visible_glossy=False
    models=[ticket('Porcelain '+str(i),glaze,i) for i,glaze in enumerate([ivory,paper,pale,ivory,paper,ivory])]
    heroes=[ticket('Job '+str(i),blue if shot=='return' and i==0 else red,2+i) for i in range(2)]
    jobs=[]
    rng=random.Random(4289)
    for j in range(-5,6):
        for i in range(-3,6):
            hero=j==0 and i in (-1,0)
            model=heroes[i+1] if hero else rng.choice(models)
            name=('Q-17' if i==-1 else 'Q-42') if hero else f'Queue {i} {j}'
            obj=add(name,model)
            plunger=None
            if hero:
                p=Mill()
                p.slab((0,0,-.534),1.137,.702,.48,slide,.067,.033)
                p.slab((0,0,-.355),1.315,.763,.062,silver,.052,.014)
                p.slab((0,0,-.389),1.232,.729,.027,black,.043,.009)
                plunger=p.place('Lift '+name)
            jobs.append((i,j,obj,plunger))
    def pose(t):
        ending=shot=='return'
        markers={}
        for i,j,obj,plunger in jobs:
            # The row slides as one coupled rack. A lift motion follows only after registration.
            travel=0. if ending else (.585 if j%2==0 else -.57)*(1-ease(t,.12+abs(j)*.24,3.13+abs(j)*.269))
            z=.192
            if plunger:
                onset=3.11+(i+1)*.425
                lift=1 if ending else ease(t,onset,onset+.577)
                z+=.444*lift
                if not ending:
                    dt=max(0,t-onset-.577)
                    z+=.012*exp(-dt*17)*sin(dt*39)
            x=1.691*(i+.5)+travel
            y=1.112*j
            obj.location=(x,y,z)
            if plunger:
                plunger.location=obj.location
                mark_ticket(markers,obj.name,x,y,z)
        focus=tuple((a+b)/2 for a,b in zip(markers['Q-17'],markers['Q-42']))
        if not ending:
            advance=.18*smooth(t,-.55,5.1)+.82*ease(t,2.95,8.31)
            crane=.43*smooth(t,-.42,4.96)+.57*ease(t,3.7,8.95)
            drift=ease(t,-1.88,7.75)
            look=(mix(-4.394 if not B else -4.03,0,drift),mix(-.822,0,drift),mix(.135,.614,smooth(t,2.95,7.3)))
            distance=mix(17.5 if B else 16.2,7.21 if B else 6.87,advance)
            az=mix(-34 if B else -24,5.6 if B else -5.66,crane)
            elev=mix(21 if B else 35,57 if B else 66,crane)
            camera(look,distance,az,elev,focus,mix(.105,.192,crane))
        else:
            p=smooth(t,-1.15,5.53)
            look=(mix(1.585,2.026,p),mix(0.,.588,p),.44)
            camera(look,mix(12.94,15.46,p),mix(32,20,p),mix(23,33,p),focus,.124)
        return markers
    return pose

def route(t):
    """Positions of all three carrier surfaces, both gates and the compliant brake."""
    def travel(centre):
        # The visible rail has constant speed. Offscreen the carriage eases in.
        u=t-centre
        return 3.18*u if abs(u)<1.62 else math.copysign(3.18*(1.62+.31*(1-exp(-(abs(u)-1.62)/.31))),u)
    contact=-.1465-.801
    d=t-7.5
    if d < -2.72:
        # Match position, velocity and acceleration where the red carrier
        # reaches the approach rail. Quintic Hermite interpolation.
        span=4.78-.83
        u=clamp(t,.83,4.78)
        span_x=contact-1.62*2.72+.143*2.72**2+7.941
        speed=(1.62-.286*2.72)*span
        acceleration=.286*span**2
        red_x=-7.941+span_x*ease(u)+speed*u**3*(-4+u*(7-3*u))+.5*acceleration*u**3*(1-u)**2
    elif d<0:
        red_x=contact+1.62*d+.143*d**2
    else:
        red_x=contact-.092*exp(-d*8.2)*abs(sin(d*17.2))-4.4*ease(t,9.27,10.49)
    close=ease(t,4.14,4.705)-ease(t,10.02,10.455)
    offset=mix(1.073,.369,close)
    impact=.018*exp(-d*18)*sin(d*48) if d>=0 else 0
    # The rejected carrier diverts after leaving frame. Its successor
    # reaches transport speed while still outside the camera frustum.
    divert=ease(t,10.005,10.355)
    z=.4545
    packets=[
        (travel(2.5)+2.25*ease(t,4.65,7.15),0,z),
        (red_x,-2.21*divert,z+.23*ease(t,9.99,10.15)),
        (travel(12.)-3.68*(1-ease(t,9.63,10.57)),0,z),
    ]
    return packets, offset, impact


def check_route():
    """Sample the analytical motion at 16 substeps/frame for clearance.

    The check uses the bounding rectangles of the three tickets and two
    opposing stops. The input and output chutes sit outside the image.
    """
    minimum=10.
    gap=10.
    for step in range(COUNTS['boundary']*16):
        points,offset,impact=route(step/(FPS*16))
        for i,(x,y,z) in enumerate(points):
            for xx,yy,zz in points[:i]:
                clearance=max(abs(x-xx)-1.602,abs(y-yy)-.987,abs(z-zz)-.297)
                if not clearance>.0001:raise RuntimeError('Ticket overlap at substep '+str(step))
                minimum=min(minimum,clearance)
            for sign in (-1,1):
                clearance=max(abs(offset*sign-y)-(.4935+.367), max(impact-.1465-x,x-impact-.1405)-.801)
                if clearance < -1e-6:raise RuntimeError('Gate overlap at substep '+str(step))
                gap=min(gap,clearance)
                if i==1 and step==225*16 and abs(clearance)>1e-6:raise RuntimeError('Absent contact')
    print('PLATE route',FPS*16,'Hz sample, min spacing',round(minimum,6),'min gate clearance',round(gap,6),flush=True)


def press():
    """The route has one movable stop. Blue packets cross without a stop.

    Two opposed safety jaws telescope from the guide sockets across the
    transport gap. Their rubber lips meet the edge of the halted red packet.
    """
    check_route()
    m=Mill()
    m.slab((0,0,-1.04),90,90,.48,stone,.5,.1)
    m.slab((0,0,-.52),20,3.22,.58,sleeve if B else linen,.22,.11)
    m.slab((0,0,-.22),19.88,2.99,.17,black,.165,.062)
    m.slab((0,0,-.14),19.81,2.91,.32,sleeve if B else ivory,.15,.038)
    m.slab((0,0,.013),19.74,1.182,.035,black,.066,.013)
    # Twin guide rails on each side of the blade slot.
    for sx in (-1,1):
        xc=sx*5.005
        m.slab((xc,0,.031),9.64,1.12,.048,slide,.052,.017)
        m.slab((xc,0,.059),9.64,.59,.038,ink,.024,.007)
        m.slab((xc,0,.08),9.63,.51,.009,black,.018,.004)
        for sy in (-1,1):
            m.slab((xc,sy*.352,.088),9.63,.132,.126,alloy,.03,.014)
            m.slab((xc,sy*.352,.152),9.605,.077,.011,silver,.013,.004)
            m.slab((xc,sy*.554,.104),9.64,.078,.161,silver,.026,.019)
            m.slab((xc,sy*.62,.073),9.63,.056,.089,edge,.021,.01)
            for i in range(11):
                x=sx*(.881+i*.874)
                m.screw(x,sy*.743,.022,.052,rotation=(i%3)*.68-.22,dark=B)
            # Shallow milling channels travel straight into the blade housing.
            for k in range(2):
                m.slab((sx*5.154,sy*(1.38-.064*k),.0205),9.27,.012,.003,edge,.005,.001,steps=2,bs=1)
    # A stepped cast socket at each end of the blade.
    for sy in (-1,1):
        y=sy*1.149
        m.slab((0,y,.026),1.362,1.057,.07,edge,.153,.022)
        m.slab((0,y,.138),1.282,.968,.188,slide,.146,.052)
        m.slab((0,y,.224),1.15,.844,.058,sleeve,.102,.023)
        m.slab((0,y,.339),.752,.843,.27,alloy,.126,.035)
        m.slab((0,y,.551),.66,.749,.465,sleeve,.087,.046)
        m.slab((0,y,.761),.669,.773,.099,slide,.091,.032)
        m.slab((0,y,.810),.274,.54,.006,black,.055,.002)
        m.slab((0,y,.814),.197,.466,.008,alloy,.042,.004)
        m.slab((0,sy*.741,.407),.323,.156,.73,sleeve,.053,.027)
        for sx in (-1,1):
            m.screw(sx*.471,y,.256,.063,.851*sx*sy,dark=False)
            m.slab((sx*.15,y,.814),.024,.456,.008,brass,.009,.002)
            m.slab((sx*.313,sy*.813,.585),.07,.107,.391,alloy,.025,.012)
    m.place('Bed and guides')
    blade=Mill()
    blade.slab((.012,0,-.279),.236,.731,.558,slide,.034,.024)
    blade.slab((-.124,0,-.321),.045,.71,.522,black,.021,.014)
    blade.slab((.006,0,-.051),.269,.734,.102,sleeve,.032,.014)
    blade.slab((.008,0,.003),.071,.637,.011,ivory,.034,.004)
    for y in (-.262,.262):
        blade.stud((.008,y,.008),.011,.004,edge,.002)
    jaws=blade.mesh('White ceramic stripe')
    stops=[add('Moving stop '+str(k),jaws) for k in range(2)]
    # The shadow pattern belongs to the same studio ceiling as the opening.
    for j,(x,w) in enumerate(((-13.1,6.26),(-8.6,.3))):
        shade=slab('Window reveal '+str(j),(x,4.9,4.),w,45,.1,black)
        shade.rotation_euler.z=radians(24)
        shade.visible_camera=False
        shade.visible_glossy=False
    objects=[add('Moving '+name,ticket('Packet '+name,glaze,i,True))
             for i,(name,glaze) in enumerate((('GET-1',blue),('POST',red),('GET-2',blue)))]
    def pose(t):
        markers={}
        packets,offset,impact=route(t)
        high=.70
        for ob,sy in zip(stops,(-1,1)):
            ob.location=(impact,sy*offset,high)
        markers.update(blade=(impact,0,high),gate=(0,0,.158),contact=(impact-.1465,0,.42),
                       jaw_near=(impact,-offset+.367,high),jaw_far=(impact,offset-.367,high),
                       inlet=(-2.14,0,.158),outlet=(2.14,0,.158),
                       front=(0,-1.149,.818),back=(0,1.149,.818))
        for name,ob,xyz in zip(('GET-1','POST','GET-2'),objects,packets):
            ob.location=xyz
            mark_ticket(markers,name,*xyz)
        p=ease(t,.2,4.25)
        reset=ease(t,3.75,6.07)
        enter=ease(t,5.52,8.24)
        release=ease(t,9.01,11.425)
        tail=ease(t,10.44,14.57)
        az=-14.+11.*p-10.*reset+7.25*enter+12.85*tail
        elev=45.+4.55*p+9.46*enter-12.3*release
        look=(-1.19+2.25*p-2.37*reset+1.14*enter-.528*release+1.512*tail,0,.271+.143*enter-.12*release)
        focus=(-.58+1.3*p-1.55*reset+.29*enter+1.145*tail,0,.442)
        distance=12.67-.45*p-4.154*enter+4.37*release
        camera(look,distance,az,elev,focus,.22+.027*enter)
        return markers
    return pose

def frame_list(shot):
    if args.frames=='study': return STUDY[shot]
    if args.frames in ('proxy','half'):
        events={'boundary':[30,75,120,137,150,222,223,224,225,226,227,230,231,285,315,360,405],
                'opening':[93,104,106,111,123,125,249],'return':[]}
        return sorted(set(range(0,COUNTS[shot],4 if args.frames=='proxy' else 2))|set(events[shot])|{COUNTS[shot]-1})
    if args.frames=='all': return list(range(COUNTS[shot]))
    frames=[]
    for s in args.frames.split(','):
        if ':' in s:
            a,b,*step=map(int,s.split(':'))
            frames+=list(range(a,b+1,step[0] if step else 1))
        else: frames.append(int(s))
    assert frames and min(frames)>=0 and max(frames)<COUNTS[shot]
    return sorted(set(frames))
def project(markers):
    res={}
    for key,pos in markers.items():
        p=world_to_camera_view(scene,cam,Vector(pos))
        res[key]=[round(p.x,7),round(1-p.y,7)]
    return res
def run_shot(shot):
    dest=OUT/shot
    dest.mkdir(exist_ok=True)
    fset=frame_list(shot)
    setup(shot)
    pose=desk(shot) if shot!='boundary' else press()
    constants={k:v for k,v in vars(args).items() if k not in ('out','shots','frames','project_only')}
    constants.update({'shot':shot,'fps':FPS,'width':scene.render.resolution_x,'height':scene.render.resolution_y,
        'length':COUNTS[shot],'origin':'top left','units':'normalized xy','source':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'blender':bpy.app.version_string,'renderer':'CYCLES '+args.device})
    manifest=dest/'take.json'
    if manifest.is_file() and json.loads(manifest.read_text())!=constants:raise RuntimeError('Take mismatch, choose new output')
    manifest.write_text(json.dumps(constants,indent=2))
    stats={'objects':len(scene.objects),'unique_meshes':len(bpy.data.meshes),
            'unique_polygons':sum(len(m.polygons) for m in bpy.data.meshes),
            'instanced_polygons':sum(len(o.data.polygons) for o in scene.objects if o.type=='MESH')}
    print('PLATE',stats,flush=True)
    pose(0);bpy.context.view_layer.update()
    (dest/'inventory.json').write_text(json.dumps({'stats':stats,
        'objects':{o.name:dict(mesh=o.data.name,faces=len(o.data.polygons),size=[round(x,5) for x in o.dimensions])
                   for o in scene.objects if o.type=='MESH'}},indent=1))
    projection=[]
    movements=[o for o in scene.objects if o.type=='MESH' and (o.name.startswith(('Queue ','Q-','Lift ','Moving ')))]
    for f in range(-1,COUNTS[shot]+1):
        marks=pose(f/FPS)
        if args.motion:
            for o in movements+[cam]:
                o.keyframe_insert(data_path='location',frame=f)
            cam.keyframe_insert(data_path='rotation_euler',frame=f)
            cam.data.dof.keyframe_insert(data_path='focus_distance',frame=f)
            cam.data.dof.keyframe_insert(data_path='aperture_fstop',frame=f)
        if 0<=f<COUNTS[shot]:
            bpy.context.view_layer.update()
            projection.append({'f':f,'t':round(f/FPS,7),'uv':project(marks)})
    (dest/'projection.json').write_text(json.dumps(projection,indent=1))
    if args.project_only:return
    for f in fset:
        final=dest/f'{f:04d}.png'
        if final.exists() and final.stat().st_size>100:continue
        start=time.perf_counter()
        temp=dest/f'{f:04d}.part.png'
        scene.frame_set(f)
        if not args.motion:pose(f/FPS)
        bpy.context.view_layer.update()
        scene.render.filepath=str(temp)
        bpy.ops.render.render(write_still=True)
        if not temp.is_file() or temp.stat().st_size<=100:raise RuntimeError(f'Incomplete output {temp}')
        os.replace(temp,final)
        print(f'PLATE {shot} {f:04d} {time.perf_counter()-start:.3f}s {final.stat().st_size}b',flush=True)
if __name__=='__main__':
    for shot in args.shots.split(','):run_shot(shot)

