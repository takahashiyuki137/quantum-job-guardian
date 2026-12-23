"""Make a short, original job-ledger animation. Use an isolated background Blender 5.2 process.

blender -b --factory-startup -t 3 --python-exit-code 1 --python orbit.py -- --out preview --frames 1,44,74,118 --width 960
"""
import argparse
import math
import random
import sys
import time
from math import sin, cos, pi, radians
from pathlib import Path
import bpy
from mathutils import Euler, Vector

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--width", type=int, default=960)
parser.add_argument("--samples", type=int, default=3)
parser.add_argument("--fps", type=int, default=25)
parser.add_argument("--frames", default="1:125:1", help="Comma-separated frames or inclusive start:end:step")
parser.add_argument("--save", action="store_true")
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
out = args.out.resolve()
out.mkdir(parents=True,exist_ok=True)
start_time=time.perf_counter()
random.seed(4132)
if not bpy.app.background or bpy.data.filepath:
    raise SystemExit("Start a new background session with --factory-startup.")
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine="CYCLES"
scene.cycles.device="CPU"
scene.cycles.samples=args.samples
scene.cycles.max_bounces=0
scene.cycles.use_denoising=False
scene.cycles.use_adaptive_sampling=False
scene.render.resolution_x=args.width
scene.render.resolution_y=round(args.width*9/16)
scene.render.resolution_percentage=100
scene.render.fps=args.fps
scene.render.fps_base=1
scene.render.image_settings.file_format="PNG"
scene.render.image_settings.color_mode="RGB"
scene.render.image_settings.compression=16
scene.render.use_persistent_data=True
scene.frame_start=1
scene.frame_end=round(5*args.fps)
scene.view_settings.view_transform="Standard"
scene.render.dither_intensity=.45
scene.world=bpy.data.worlds.new("Midnight")
scene.world.color=(.0012,.0032,.0058)
scene.world.use_nodes=True
background=next(node for node in scene.world.node_tree.nodes if node.type=="BACKGROUND")
background.inputs["Color"].default_value=(.0021,.0059,.0116,1)
background.inputs["Strength"].default_value=1.

def ease(t):
    t=max(0,min(t,1))
    return t*t*t*(10+t*(-15+6*t))

def lin(h):
    values=(int(h[i:i+2],16)/255 for i in (0,2,4))
    return tuple(x/12.92 if x<.04045 else ((x+.055)/1.055)**2.4 for x in values)

def mult(c,v):
    return tuple(x*v for x in c)

def mix(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))

def emission(name,col=None):
    mat=bpy.data.materials.new(name)
    mat.use_nodes=True
    nt=mat.node_tree
    nt.nodes.clear()
    emit=nt.nodes.new('ShaderNodeEmission')
    outnode=nt.nodes.new('ShaderNodeOutputMaterial')
    if col is not None:
        emit.inputs[0].default_value=(*col,1)
    else:
        layer=nt.nodes.new('ShaderNodeVertexColor')
        layer.layer_name='finish'
        nt.links.new(layer.outputs[0],emit.inputs[0])
    nt.links.new(emit.outputs[0],outnode.inputs[0])
    return mat,emit.inputs[1]

crowd, crowd_power=emission("Anodized slate")
hero, hero_power=emission("Incident surface")
lit, lit_power=emission("Illuminated inlay")
white,_=emission("Type | ceramic",lin("f2f6fa"))
amber,amber_power=emission("Type | warm phosphor",lin("ffd083"))

def add(obj):
    scene.collection.objects.link(obj)
    return obj

class Mesh:
    def __init__(self):
        self.p=[]
        self.face=[]
        self.col=[]
    def vertices(self,p,c):
        start=len(self.p)
        self.p.extend(p)
        self.col.extend(c)
        return list(range(start,len(self.p)))
    def poly(self,pts,c):
        self.face.append(self.vertices(pts,[c]*len(pts)))
    def box(self,x,y,z,w,h,c):
        self.poly([(x-w/2,y-h/2,z),(x+w/2,y-h/2,z),(x+w/2,y+h/2,z),(x-w/2,y+h/2,z)],c)
    def quad(self,x,y,z,w,h,colors):
        self.face.append(self.vertices([(x-w/2,y-h/2,z),(x+w/2,y-h/2,z),(x+w/2,y+h/2,z),(x-w/2,y+h/2,z)],colors))
    def ring(self,x,y,z,r,wd,c,n=30):
        p=[(x+rad*cos(2*pi*i/n),y+rad*sin(2*pi*i/n),z) for rad in (r-wd,r) for i in range(n)]
        v=self.vertices(p,[c]*len(p))
        for i in range(n):
            j=(i+1)%n
            self.face.append((v[i],v[i+n],v[j+n],v[j]))
    def body(self,x,y,z,w,h,r,layers,n=4):
        # Profile loops model the actual bevels and recessed face. Each corner
        # carries a continuous hand-lit studio gradient in linear color.
        last=[]
        for inset,dz,color,glint in layers:
            points=[]
            colors=[]
            for k,(cx,cy) in enumerate(((1,1),(-1,1),(-1,-1),(1,-1))):
                for j in range(n+1):
                    a=(k+j/n)*pi/2
                    xx=x+cx*(w/2-r)+cos(a)*(r-inset)
                    yy=y+cy*(h/2-r)+sin(a)*(r-inset)
                    points.append((xx,yy,z+dz))
                    g=(.34+.68*(.5+.5*cos(a-2.5))**2+1.45*max(0,cos(a-2.8))**22+
                       .65*max(0,cos(a+.24))**15+.2*(yy-y)/h)
                    colors.append(mult(color,max(.04,1-glint+glint*g)))
            ids=self.vertices(points,colors)
            if last:
                for i in range(len(ids)):
                    self.face.append([last[i-1],last[i],ids[i],ids[i-1]])
            last=ids
        self.face.append(last)
    def create(self,name,mat,parent=None):
        mesh=bpy.data.meshes.new(name)
        mesh.from_pydata(self.p,[],self.face)
        mesh.update()
        a=mesh.color_attributes.new(name="finish",type='FLOAT_COLOR',domain='POINT')
        a.data.foreach_set('color',[f for c in self.col for f in (*c,1)])
        ob=add(bpy.data.objects.new(name,mesh))
        ob.data.materials.append(mat)
        if parent: ob.parent=parent
        return ob

def text(parent,txt,x,y,z,width,mat):
    font=bpy.data.curves.new("Type "+txt,"FONT")
    font.body=txt
    font.align_x="CENTER"
    font.align_y="CENTER"
    font.space_character=1.03
    font.resolution_u=6
    obj=add(bpy.data.objects.new(txt,font))
    obj.parent=parent
    obj.location=(x,y,z)
    obj.data.materials.append(mat)
    bpy.context.view_layer.update()
    size=width/obj.dimensions.x
    obj.scale=(size,size,size)
    return obj

W=3.132
H=.69
GAP=.788
dark=lin("08121e")
edge=lin("47778c")
teal=lin("7ff7d2")
ice=lin("74b1df")
gold=lin("ffbe66")
grid=Mesh()
for i in range(-7,8):
    for j in range(-15,16):
        if i==0 and j in (0,1): continue
        x=i*3.52
        y=(j-.5)*.94
        z=random.uniform(-.27,.3)+.23*sin(1.07*i+.66*j)
        if i==0 and j<1:z-=.28
        bright=(.4+.72*random.random())*max(.1,1-abs(x)/31-abs(y)/31)
        body=mult(lin("143142"),bright)
        rim=mult(edge,bright)
        cool=mix(teal,ice,random.random())
        glow=mult(cool,random.uniform(.28,1.5)*bright)
        grid.body(x,y,z,W,H,.082,[
          (.022,-.68,dark,.6),(.0,-.17,body,.8),(.0,-.075,dark,.47),
          (.007,-.03,rim,.7),(.032,0,body,.35)],n=2)
        grid.box(x-1.25,y,z+.002,.31,.078,glow)
        grid.box(x-.25,y+.073,z+.002,1.31,.032,rim)
        grid.box(x-.55,y-.069,z+.002,.71,.034,mult(rim,.56))
        for l in range(6):
            grid.box(x+.83+.097*l,y,z+.002,.051,random.uniform(.048,.25),
                     mult(glow,.65 if random.random()>.55 else .13))
        grid.box(x-1.23,y-H/2-.001,z-.09,.35,.018,glow)
        grid.poly([(x-1.45,y-H/2-.001,z-.13),(x-.97,y-H/2-.001,z-.13),
                   (x-.97,y-H/2-.001,z-.096),(x-1.45,y-H/2-.001,z-.096)],glow)
field=grid.create("Ledger | synthetic job field",crowd)
anchors=[]
for sign,idx in [(1,17),(-1,42)]:
    a=add(bpy.data.objects.new("Record "+str(idx),None))
    anchors.append(a)
    b=Mesh()
    b.body(0,0,0,W,H,.084,[
      (.028,-.53,lin("06101c"),.9),(.0,-.43,lin("17405a"),.8),
      (.0,-.19,lin("0a1622"),.6),(.004,-.13,lin("73512e"),.9),
      (.0,-.09,lin("153146"),.9),(.0,-.037,lin("274659"),.8),
      (.019,-.009,lin("6594a3"),.85),(.035,.0,lin("172f3e"),.6),
      (.042,-.003,lin("112432"),.45)],n=8)
    b.create("Chamfered carbon case",hero,a)
    c=Mesh()
    c.body(0,0,0,W+.004,H+.004,.086,[(0,-.193,mult(gold,.3),.5),(0,-.152,mult(gold,1.9),.26),(.012,-.138,mult(gold,.37),.3)],n=6)
    c.box(-1.313,0,.012,.015,.12,gold)
    c.box(-1.268,-.05,.012,.09,.015,gold)
    c.ring(-1.313,0,.012,.119,.014,mult(gold,1.3),40)
    c.box(-.706,.314,.009,1.18,.016,mult(gold,1.6))
    c.create("Warm status inlay",lit,a)
    text(a,"Q-"+str(idx),-.686,.002,.014,.73,white)
    text(a,"TIMEOUT",.691,.001,.014,1.264,amber)

cam=add(bpy.data.objects.new('Survey',bpy.data.cameras.new('Survey')))
scene.camera=cam
cam.data.lens=42
cam.data.sensor_width=36
cam.data.clip_start=.02
cam.data.clip_end=160

def pose(frame):
    t=(frame-1)/(scene.frame_end-1)
    a=ease(t/.74)
    b=ease((t-.66)/.34)
    rise=ease((t-.11)/.44)
    yaw=radians(-28*(1-a)+5*sin(pi*a))
    tilt=radians(64-42*a-22*b)
    span=25.5*(5.32/25.5)**a*(11.52/5.32)**b
    distance=span*cam.data.lens/cam.data.sensor_width
    center=Vector((-1.61*(1-a)-3.246*b,.66*(1-a)-.24*b,.16+1.64*rise))
    rot=Euler((tilt,0,yaw),'XYZ')
    cam.rotation_euler=rot
    cam.location=center+rot.to_matrix()@Vector((0,0,distance))
    for k,anchor in enumerate(anchors):
        v=ease((t-.1-.042*k)/.42)
        anchor.location=(0,(.5-k)*(.94*(1-v)+GAP*v),.16+1.64*v)
    field.location.z=-.72*rise-1.25*b
    crowd_power.default_value=1.55-.83*rise-.62*ease((t-.655)/.285)
    lit_power.default_value=1.95-1.05*rise-.37*b+.65*math.exp(-((t-.31)/.06)**2)
    amber_power.default_value=1.1
    if args.save:
        for ob in [cam,field,*anchors]:
            ob.keyframe_insert('location',frame=frame)
        cam.keyframe_insert('rotation_euler',frame=frame)
        for sock in [crowd_power,lit_power,amber_power]:
            sock.keyframe_insert('default_value',frame=frame)

if args.save:
    for frame in range(1,scene.frame_end+1):
        pose(frame)
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'ledger.blend'),compress=True)

def expand(spec):
    if ":" in spec:
        p=list(map(int,spec.split(":")))
        return range(p[0],p[1]+1,p[2] if len(p)>2 else 1)
    return list(map(int,spec.split(",")))

print("QJG build %.3f sec"%(time.perf_counter()-start_time),flush=True)
for frame in expand(args.frames):
    target=out/("ledger_%04d.png"%frame)
    if target.exists():
        continue
    then=time.perf_counter()
    scene.frame_set(frame)
    pose(frame)
    scene.render.filepath=str(target)
    bpy.ops.render.render(write_still=True)
    print("QJG frame %d render %.3f sec"%(frame,time.perf_counter()-then),flush=True)
print("QJG total %.3f sec"%(time.perf_counter()-start_time),flush=True)
