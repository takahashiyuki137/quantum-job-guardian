"""Project printed matter from a logical ticket to a moving camera in pixel space."""
from functools import lru_cache
import math, os
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageFilter, ImageColor

BLACK='#17191d'
CREAM='#fff9ed'
BLUE='#2143ee'
RED='#ff4619'

def unit(t,a,b):
    return min(1,max(0,(t-a)/(b-a)))

def smooth(t,a=0,b=1):
    p=unit(t,a,b)
    return p*p*(3-2*p)

def ease(t,a=0,b=1):
    p=unit(t,a,b)
    return p**3*(10+p*(-15+6*p))

def gate(t,a,b,d=.27):
    return smooth(t,a,a+d)*(1-smooth(t,b-d,b))

def mix(a,b,t):
    return a+(b-a)*t

@lru_cache(maxsize=70)
def face(size,weight):
    # These are system fonts used for raster output. No font files are bundled.
    files={'din':('bahnschrift.ttf','DejaVuSans.ttf'),
           'bold':('bahnschrift.ttf','DejaVuSans-Bold.ttf'),
           'medium':('bahnschrift.ttf','DejaVuSans.ttf'),
           'mono':('consolab.ttf','DejaVuSansMono-Bold.ttf'),
           'book':('segoeui.ttf','DejaVuSans.ttf'),
           'headline':('seguisb.ttf','segoeuib.ttf','DejaVuSans-Bold.ttf'),
           'heavy':('segoeuib.ttf','DejaVuSans-Bold.ttf')}[weight]
    for name in files:
        try:
            font=ImageFont.truetype(name,size)
            if name.startswith('bahnschrift'):
                font.set_variation_by_name(dict(din='Regular',bold='Bold',medium='SemiBold')[weight])
            return font
        except OSError:
            continue
    raise FileNotFoundError(files)

@lru_cache(maxsize=150)
def bitmap(msg,weight='bold',size=180):
    font=face(size,weight)
    left,top,right,bottom=font.getbbox(msg)
    im=Image.new('L',(right-left+8,bottom-top+8))
    ImageDraw.Draw(im).text((4-left,4-top),msg,font=font,fill=255)
    return im.crop(im.getbbox())

@lru_cache(maxsize=44)
def make_stamp(fields,w,h):
    """Keep type proportions fixed in the plane of the physical surface."""
    im=Image.new('L',(w,h))
    for line,box,weight in fields:
        x,y,width,height=box
        source=bitmap(str(line),weight,260)
        scale=min(w*width/source.width,h*height/source.height)
        mask=source.resize((max(1,round(source.width*scale)),max(1,round(source.height*scale))),Image.Resampling.LANCZOS)
        im.paste(mask,(round(w*x-mask.width/2),round(h*y-mask.height/2)))
    return im

def perspective(src,dst):
    # dst quad in output coordinates -> source plane, for inverse sampling.
    x,y=np.asarray(dst,dtype=np.float64).T
    s,t=np.asarray(src,dtype=np.float64).T
    z,o=0*x,np.ones(4)
    A=np.column_stack((x,y,o,z,z,z,-s*x,-s*y))
    B=np.column_stack((z,z,z,x,y,o,-t*x,-t*y))
    return tuple(np.linalg.solve(np.vstack((A,B)),np.hstack((s,t))))

def project(image,source,quad,color=None,strength=1.,clip=None):
    if strength<=.001:return
    q=np.array(quad,float)
    x,y=np.maximum(0,np.floor(np.min(q,axis=0)-2)).astype(int)
    a,b=np.minimum(image.size,np.ceil(np.max(q,axis=0)+2)).astype(int)
    if x>=a-1 or y>=b-1:return
    q-=np.array([x,y])
    # Filter the ink near the delivered size before warping the small rectangle.
    goal=int(1.68*max(np.linalg.norm(q[0]-q[1]),np.linalg.norm(q[2]-q[3])))
    if goal<source.width*.82 and goal>5:
        source=source.resize((goal,max(1,int(source.height*goal/source.width))),Image.Resampling.LANCZOS)
    w,h=source.size
    aa=2 if color is not None and (a-x)*(b-y)<850000 else 1
    inverse=perspective([(0,0),(w,0),(w,h),(0,h)],q*aa)
    mark=source.transform(((a-x)*aa,(b-y)*aa),Image.Transform.PERSPECTIVE,inverse,Image.Resampling.BICUBIC)
    if aa!=1:mark=mark.resize((a-x,b-y),Image.Resampling.LANCZOS)
    if color is None:
        image.paste(mark,(x,y),mark.getchannel('A'))
        return
    if clip:
        r,g,blue=image.crop((x,y,a,b)).split()
        if clip=='blue':
            sel=ImageChops.subtract(blue,r)
        elif clip=='red':
            sel=ImageChops.subtract(r,g)
        elif clip=='light':
            sel=g
        else:
            sel=ImageChops.invert(g)
        mask=sel.point(lambda p:(p-25)*2.8)
        mark=ImageChops.multiply(mark,mask)
    if strength<.999:mark=mark.point(lambda p:p*strength)
    image.paste(color,(x,y,a,b),mark)

def quad(uv,name,size):
    w,h=size
    return [(uv[name+'_'+corner][0]*w,uv[name+'_'+corner][1]*h) for corner in ('TL','TR','BR','BL')]

def field(image,uv,key,lines,col=BLACK,opacity=.98,aspect=2.14,clip=None):
    if opacity<=0 or key+'_TL' not in uv:return
    q=quad(uv,key,image.size)
    dims=(max(96,round(496*aspect)),496)
    project(image,make_stamp(tuple(lines),*dims),q,col,opacity,clip)

def tag(image,uv,key,line,col=BLACK,opacity=.98,aspect=2.14,weight='bold',clip=None,height=.75):
    field(image,uv,key,[(line,(.5,.5,.97,height),weight)],col,opacity,aspect,clip)

def ticket(image,uv,key,job,status,kind,opacity=.99,issue=1.):
    clip='red' if kind=='red' else 'blue' if kind=='blue' else 'light'
    ink=CREAM if kind=='blue' else '#16181a'
    if issue>0:
        field(image,uv,key+'_type',[(job,(.5,.225,.89,.397),'bold'),
                                    (status,(.5,.738,.937,.327),'bold')],ink,opacity,clip=clip)
    else:
        tag(image,uv,key+'_type',job,ink,opacity,clip=clip,height=.59)

def label(im,string,x,y,pt,color=BLACK,weight='headline',opacity=1.,anchor='lt',maxw=0):
    """Baseline-independent ink boxes in 1920 × 1080 editorial coordinates."""
    if opacity<=.001 or not string:return
    scale=im.width/1920
    m=bitmap(string,weight,max(20,int(pt*max(1.35,scale))))
    factor=scale/max(1.35,scale)
    if maxw:factor=min(factor,maxw*scale/m.width)
    w,h=max(1,round(m.width*factor)),max(1,round(m.height*factor))
    m=m.resize((w,h),Image.Resampling.LANCZOS)
    if opacity<1:m=m.point(lambda p:p*opacity)
    x=round(x*scale-w*{'l':0,'c':.5,'r':1}[anchor[0]])
    y=round(y*scale-h*{'t':0,'m':.5,'b':1}[anchor[1]])
    im.paste(color,(x,y,x+w,y+h),m)

def shade(im,side='left',strength=.65,offset=0.,tone='#0f1014'):
    if strength<.002:return
    a,b=im.size
    x,y=np.mgrid[0:256,0:144]
    u,v=x/255,y/143
    if side=='left':t=u-.22*v
    elif side=='right':t=1-u+.18*v
    elif side=='top':t=v*1.95
    elif side=='header':t=v*13.75
    elif side=='bottom':t=(1-v)*2.7
    elif side=='cream':t=(1-u)-.084*v
    else:raise ValueError(side)
    z=(1-np.clip((t-offset)/.60,0,1))
    z*=z*(3.-2.*z)
    alpha=Image.fromarray(np.uint8(255*strength*z.T)).resize((a,b),Image.Resampling.BILINEAR)
    im.paste(tone,(0,0,a,b),alpha)

def contact(im,t,event,amp=1.):
    dt=t-event
    if dt<0 or dt>.48:return im
    # Image displacement and sound placement share the instant of contact.
    k=amp*math.exp(-11*dt)
    s=1+.017*k
    dx=6.7*math.sin(2*math.pi*7.3*dt)*k*im.width/1920
    dy=2.9*math.sin(2*math.pi*9.7*dt)*k*im.width/1920
    return im.transform(im.size,Image.Transform.AFFINE,(1/s,0,im.width*(1-1/s)/2+dx,0,1/s,im.height*(1-1/s)/2+dy),Image.Resampling.BICUBIC)
