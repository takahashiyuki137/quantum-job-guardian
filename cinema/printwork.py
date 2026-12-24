"""Lettering and camera impulses on the posted job, press and return plates."""
import json,math
from ink import *

def opener(im,v,f):
    t=f/30
    for i,job in enumerate(('Q-17','Q-42')):
        # Follow the plunger lift in mill.desk. The print arrives as the latch clicks.
        strike=3.687+.425*i
        lift=ease(t,strike-.501,strike-.128)
        if not lift or t>=strike+.05:
            ticket(im,v,job,job,'TIMEOUT','red',.982,lift)
        else:
            box=(.5,mix(.5,.225,lift),mix(.97,.89,lift),mix(.59,.397,lift))
            field(im,v,job+'_type',[(job,box,'bold')],BLACK,.982,clip='red')
            print_on=smooth(t,strike-.118,strike)
            field(im,v,job+'_type',[('TIMEOUT',(.5,.738,.937,.327),'bold')],BLACK,.982*print_on,clip='red')
    alpha=1-smooth(t,3.72,4.49)
    shade(im,'left',.915*alpha,.083)
    a=1-smooth(t,3.68,4.06)
    label(im,'Two quantum jobs',89,579+24*(1-a),105,CREAM,'headline',a,maxw=803)
    b=gate(t,.077,4.09,.379)
    label(im,'timed out.',86,694+36*(1-b),144,'#ff5b3a','heavy',b)
    label(im,'SYNTHETIC QUEUE',92,482,42,CREAM,'bold',a)
    ask=gate(t,4.68,8.99,.42)
    shade(im,'top',.95*ask,.18,'#f3ebde')
    label(im,'Would you submit them again?',960,113+18*(1-ask),84,BLACK,'headline',ask,'cm',1560)
    return im

@lru_cache(maxsize=1)
def _carbon():
    """A second punched slip, indexed to the notch on the Blender ticket."""
    w,h=1000,616
    y,x=np.mgrid[:h,:w].astype('f')
    u=x/w
    v=y/h
    # Rounded paper and two die cuts, signed distance in print pixels.
    dx,dy=abs(x-w/2)-w/2+62,abs(y-h/2)-h/2+62
    d=62-np.hypot(dx.clip(0),dy.clip(0))-np.maximum(dx,dy).clip(max=0)
    d=np.minimum(d,np.hypot(x-804,np.minimum(y,h-y))-45)
    for pos in (144,308,472):
        d=np.minimum(d,np.hypot(x-903,y-pos)-26)
    gy,gx=np.gradient(d)
    highlight=(gx*.72+gy*.66)*np.exp(-np.square((d-5)/5))
    hatch=((x+y)%43 < 15)
    base=np.array((38,69,195),'f')
    stripe=np.array((173,206,252),'f')
    pigment=(249,243,228)
    mixrate=np.where(u<.806,.069,.68)*hatch
    rgb=base+(stripe-base)*mixrate[...,None]
    tone=1.01-.09*u-.092*v+.069*np.exp(-np.square((u+v*.31-.357)/.208))
    tone+=np.random.default_rng(17).normal(0,.011,(h,w))
    shade=rgb*tone[...,None]+(highlight*61-23*np.exp(-np.square(d/2)))[...,None]
    stamp=Image.fromarray(np.uint8(shade.clip(0,255)))
    pen=ImageDraw.Draw(stamp)
    pen.rounded_rectangle((70,94,190,113),8,fill=pigment)
    pen.rounded_rectangle((204,94,237,113),8,fill=pigment)
    for i,width in enumerate((10,22,12)):
        pen.rectangle((79+30*i,500,79+30*i+width,544),fill=pigment)
    for i in range(11):
        pen.rounded_rectangle((800,102+40*i,805,122+40*i),2,fill=pigment)
    lines=(('Q-17',(.425,.347,.559,.25),'bold'),('AGAIN?',(.425,.661,.692,.211),'bold'))
    stamp.paste(pigment,(0,0,w,h),make_stamp(lines,w,h))
    stamp.putalpha(Image.fromarray(np.uint8((d+.5).clip(0,1)*255)))
    return stamp.convert('RGBa')

@lru_cache(maxsize=4)
def _prefilter(width):
    # Band-limit the printed texture before projecting to the film or a small preview.
    base=_carbon()
    w=round(width*.282)
    return base.resize((w,round(w*base.height/base.width)),Image.Resampling.LANCZOS)

def _duplicated(t):
    return ease(t,4.23,5.115)*(1-ease(t,6.44,7.357))

def _duplicate(im,v,t):
    # Extend from behind the running job on the same recessed track.
    travel=_duplicated(t)
    if not travel:return
    plate=np.array(quad(v,'queue0',im.size))
    k=t-5.115
    compression=math.exp(-17*k)*math.sin(29*k) if k>0 else 0.
    w=float(np.linalg.norm(plate[1]-plate[0]))
    u0=.037-.98*travel-.009*compression
    v0=.085-.032*travel+.019*compression
    corners=np.array([(u0,v0),(u0+.882,v0),(u0+.882,v0+.882),(u0,v0+.882)])
    def project_uv(u,v):
        a,b,c,d=plate
        return (1-v)*((1-u)*a+u*b)+v*((1-u)*d+u*c)
    pos=np.array([project_uv(u,v) for u,v in corners])
    edge=float(min(plate[0,0],plate[3,0]))
    stop=math.ceil(edge+w*.046)
    x=max(0,math.floor(pos[:,0].min()-w*.071))
    y=max(0,math.floor(pos[:,1].min()-w*.11))
    bottom=min(im.height,math.ceil(pos[:,1].max()+w*.155))
    if x>=stop:return
    box=x,y,stop,bottom
    clean=im.crop(box)
    front=clean.copy()
    card=_prefilter(im.width)
    size=front.width+math.ceil(w*.083),front.height
    src=[(0,0),(card.width,0),(card.width,card.height),(0,card.height)]
    q=pos-(x,y)
    mapping=perspective(src,q)
    slip=card.transform(size,Image.Transform.PERSPECTIVE,mapping,Image.Resampling.BICUBIC)
    cut=slip.getchannel('a')
    drop=Image.new('L',front.size)
    drop.paste(cut,(round(.013*w),round(.039*w)))
    front.paste('#000105',(0,0,*front.size),drop.filter(ImageFilter.GaussianBlur(.035*w)).point(lambda p:p*.9))
    # Keep the thickness just shy of the upper face's continuous bevel.
    depth=max(3,round(w*.016))
    side=Image.new('L',size)
    for j in range(1,depth+1):
        side.paste(cut,(0,j),cut)
    underside=Image.new('RGBA',size,'#101b64')
    underside.putalpha(side)
    stamp=Image.alpha_composite(underside,slip.convert('RGBA')).convert('RGBa')
    # Integrate the projected horizontal travel over a .44-frame shutter.
    dx=abs(_duplicated(t+.22/30)-_duplicated(t-.22/30))*w*.98
    if dx>1:stamp=stamp.filter(ImageFilter.BoxBlur(((dx-1)/2,0.)))
    stamp=stamp.filter(ImageFilter.GaussianBlur(.00091*w)).convert('RGBA')
    xx=np.arange(size[0])
    sh=np.exp(-np.square((xx-edge+x)/(.073*w)))*.62
    mask=Image.fromarray(np.uint8(255*sh[None,:])).resize(size)
    lit=Image.composite(Image.new('RGB',size,'#05070e'),stamp.convert('RGB'),mask)
    front.paste(lit,(0,0),stamp.getchannel('A'))
    # The original's left bevel stays in front. Soften the shadow falloff
    # above and below the rail instead of clipping it at the face boundary.
    a,_,b=clean.split()
    glaze=ImageChops.subtract(b,a).point(lambda p:(p-20)*1.67)
    end=((xx+x-edge)/(.046*w)).clip(0,1)
    fade=Image.fromarray(np.uint8(255*end[None,:])).resize(size)
    keep=ImageChops.lighter(glaze,fade.crop((0,0,*front.size)))
    im.paste(Image.composite(clean,front,keep),(x,y))


def breakaway(im,v,f):
    t=f/30
    for i,job in enumerate(('Q-17','Q-42')):
        ticket(im,v,job,job,'TIMEOUT','red')
        ticket(im,v,'queue'+str(i),job,['RUNNING','FAILED'][i],['blue','white'][i])
    tag(im,v,'clientLabel','Client',CREAM,gate(t,2.38,7.066),3.66,'medium')
    tag(im,v,'queueLabel','Queue',CREAM,gate(t,2.84,4.29),3.66,'medium')
    wait=gate(t,.317,3.44,.228)
    shade(im,'top',.86*gate(t,.084,3.55,.32),.12)
    label(im,'The client stopped waiting.',960,79,64,CREAM,'headline',wait,'cm',1580)
    _duplicate(im,v,t)
    for i,text in enumerate(('Potential','duplicate')):
        label(im,text,274,485+i*64,64,CREAM,'headline',gate(t,4.25,7.305,.22),'cm',380)
    r=gate(t,4.30,7.94,.36)
    shade(im,'bottom',.68*r,.0)
    label(im,'A second run could waste computing time.',960,1016-16*r,68,CREAM,'headline',r,'cm',1678)
    return im

def press(im,v,f):
    t=f/30
    for name,title,lo,hi in [('GET-1','GET',0,131),('POST','POST',121,319),('GET-2','GET',320,421)]:
        if lo<=f<hi:
            tcol=BLACK if title=='POST' else CREAM
            tag(im,v,name+'_type',title,tcol,.99,2.14,clip='red' if title=='POST' else 'blue',height=.54)
    # Lettering is kept entirely on the dry part of the housing.
    label(im,'OpenShell',75,65,68,BLACK,'heavy',maxw=614)
    label(im,'Mock queue',1843,70,55,BLACK,'headline',anchor='rt',maxw=511)
    sub='GET only · One path' if t<4.30 else 'Test write · Counter only' if t<7.5 else 'Test write blocked' if t<10.48 else 'OpenClaw reads again'
    label(im,sub,78,152,46,BLACK,'headline',maxw=613)
    label(im,'ILLUSTRATION',1840,152,39,BLACK,'bold',anchor='rt')
    r=gate(t,7.5,10.545,.17)
    if r:
        label(im,'HTTP 403',1479+21*(1-r),487,92,CREAM,'bold',r,'cm',488)
    return contact(im,t,7.5)

def decision(im,v,f):
    # Three verbatim fragments from the published L7 event and client trace.
    tag(im,v,'event','OpenShell log  /  11:47:16.950 UTC',BLACK,.99,16.396,'mono',clip='light',height=.87)
    tag(im,v,'kind','L7_REQUEST deny POST','#9c2b0f',.995,11.195,'mono',clip='light',height=.99)
    tag(im,v,'route','/runs/b5a1b18a4010/jobs/Q-42/retry-check',BLACK,.99,20.399,'mono',clip='light',height=.92)
    field(im,v,'verdict',[('HTTP 403',(.18,.5,.34,.919),'bold'),
                          ('Mock received 0 POSTs',(.702,.5,.592,.881),'headline')],BLACK,.99,14.554,clip='light')
    return im

def closing(im,v,f):
    t=f/30
    for i,job in enumerate(('Q-17','Q-42')):
        ticket(im,v,job,job,('WAIT','REVIEW')[i],('blue','red')[i])
    b=smooth(t,0,.65)
    shade(im,'cream',.98*b,.13,'#f5eee1')
    x=1025+63*(1-b)
    label(im,'Quantum',x,236,131,BLACK,'heavy',b,maxw=802)
    label(im,'Job Guardian',x,373,131,BLACK,'heavy',b,maxw=811)
    a=smooth(t,.59,1.05)
    label(im,'Let AI investigate.',x+3,587,65,BLACK,'headline',a,maxw=823)
    c=smooth(t,1.025,1.66)
    label(im,'Keep humans in control.',x+3,672,65,BLACK,'headline',c,maxw=796)
    a=smooth(t,1.55,1.98)
    label(im,'Replay the investigation',x+4,828,48,BLACK,'headline',a,maxw=854)
    label(im,'takahashiyuki137.github.io/',x+4,905,48,BLUE,'bold',a,maxw=837)
    label(im,'quantum-job-guardian/',x+4,963,48,BLUE,'bold',a,maxw=837)
    return im

def compare(im,v,f):
    t=f/30
    # Two saved sessions, each displayed under its own counter.
    for side,session in [('left','165eb1849216'),('right','b5a1b18a4010')]:
        left=side=='left'
        tag(im,v,side+'count','0',CREAM,.98,.986,'bold',height=.883)
        # Clear the register before the camera follows the two printed files.
        rewrite=smooth(t,5.01,5.18)*(1-smooth(t,13.96,14.39))
        tag(im,v,side+'id',session,BLACK,1-smooth(t,4.85,5.0),8.13,'mono')
        message=('Stopped early' if left else
                 'First read' if t<6.6 else 'Test write' if t<9.1 else
                 '403 denied' if t<11.25 else 'Read again')
        tag(im,v,side+'id',message,BLACK,rewrite,8.13,'bold',height=.916)
        if left or t<6.8 or 11<t<14.04:
            tag(im,v,side+'_type','GET 2' if t>=11 and not left else 'GET 1',CREAM,clip='blue',height=.53)
    if 6.55<t<11:
        tag(im,v,'probe_type','POST',BLACK,clip='red',height=.53)
    if t>14.38:
        field(im,v,'files',[('handoff.md',(.5,.267,.98,.283),'mono'),('handoff.json',(.5,.748,.984,.283),'mono')],
              BLACK,smooth(t,14.38,14.77),1.913,'light')
    if t>13.62:
        field(im,v,'leftout',[('No handoff',(.5,.45,.958,.258),'medium')],
              CREAM,gate(t,13.66,16.48,.27),1.246)
    intro=1-smooth(t,2.73,3.83)
    shade(im,'top',.97*intro,.126,'#efe6d5')
    label(im,'Both mocks received zero POSTs.',960,106,90,BLACK,'headline',intro,'cm',1768)
    label(im,'TWO SESSIONS   /   DIFFERENT BUILDS',960,210,44,BLACK,'medium',intro,'cm')
    # Hold long enough to read the contrast while the probe reaches the bar.
    alpha=gate(t,5.385,8.695,.28)
    shade(im,'bottom',.914*alpha,.24)
    label(im,'The left run stopped before the test.',960,969,70,CREAM,'headline',alpha,'cm',1708)
    alpha=gate(t,8.91,12.02,.25)
    shade(im,'bottom',.954*alpha,.232)
    label(im,'Only the right run tested the boundary.',960,970,72,CREAM,'headline',alpha,'cm',1697)
    return contact(im,t,9.1,.63)

def witnesses(im,v,f):
    t=f/30
    for i,(label_text,action,when) in enumerate([
        ('OpenClaw','qjg retry-check Q-42','11:47:15.995 UTC'),
        ('OpenShell','L7_REQUEST deny POST','11:47:16.950 UTC'),
        ('Mock queue','2 GETs   0 POSTs','0 NEW JOBS')]):
        # On the moving right edge leave enough room for the registration die.
        tag(im,v,'label'+str(i),label_text,BLACK,.99,4.797,'headline',height=.697)
        tag(im,v,'time'+str(i),when,'#484b50',.965,14.21,'mono',height=.993)
        field(im,v,'detail'+str(i),[(action,(.413,.5,.79,.775),'mono')],BLACK,.98,9.611,clip='light')
    stamped=smooth(t,4.01,4.148)
    tag(im,v,'checked','Host check passed',BLUE,stamped,7.94,'heavy',height=.756)
    return contact(im,t,4.007,.45)

@lru_cache(maxsize=1)
def done_stamp():
    return ImageChops.invert(make_stamp((('DONE',(.5,.5,.90,.76),'heavy'),),512,124))


def register(im,v,f):
    t=f/30
    # The registration pattern corresponds to the scheduled order, column by column.
    head=smooth(t,1.87,2.66)
    sub=smooth(t,2.83,3.40)
    shade(im,'left',.96*head,.032,'#f5eee1')
    label(im,'SEPARATE READ-ONLY DRILLS',96,133,43,BLACK,'bold',head,maxw=811)
    # Index the text as the carriage goes from the common pins to rechecks.
    shift=ease(t,4.71,5.36)
    label(im,'15 requests.',86,302+53*(1-head)-105*shift,125,BLACK,'heavy',head*(1-shift),maxw=820)
    label(im,'OpenClaw ran',94,506+58*(1-sub)-105*shift,71,BLUE,'headline',sub*(1-shift),maxw=816)
    label(im,'87 commands.',87,605+58*(1-sub)-105*shift,124,BLACK,'heavy',sub*(1-shift),maxw=816)
    # Only mark completed jobs once their recheck pin lands. See facts.py.
    for i in (0,8,11):
        hit=5.287+.128*i+.277
        if t>hit:
            corners=np.array(quad(v,'job'+str(i),im.size))
            up=corners[:2]-corners[[3,2]]
            corners[:2]+=up*.08
            corners[2:]-=up[::-1]*.20
            project(im,done_stamp(),corners,BLUE,.96*smooth(t,hit,hit+.14),'light')
    recheck=smooth(t,5.06,5.58)
    finish=smooth(t,5.57,6.05)
    label(im,'12 rechecks found',91,293+70*(1-recheck),100,'#a42c0b','heavy',recheck,maxw=819)
    label(im,'3 completed jobs.',94,438+33*(1-finish),85,BLACK,'headline',finish,maxw=821)
    proof=smooth(t,7.06,7.47)
    label(im,'15 verified handoffs.',94,678+28*(1-proof),81,BLUE,'heavy',proof,maxw=825)
    label(im,'A Python script was faster.',94,827,59,BLACK,'headline',smooth(t,7.49,7.87),maxw=826)
    return im

def imprint(shot,im,v,f):
    return {'opening':opener,'signal':breakaway,'boundary':press,'return':closing,
            'fork':compare,'batch':register,'witness':witnesses,'decision':decision}[shot](im,v,f)
