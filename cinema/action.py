"""Independent two-track physical reader and command count register."""
from math import sin,cos,pi,exp,radians

def fork(m,rect,spring):
    ease,mix,smooth=m.ease,m.mix,m.smooth
    body=m.Mill()
    body.slab((0,0,-.95),90,90,.32,m.stone,.6,.125)
    body.slab((0,-.22,-.42),7.92,7.77,.894,m.alloy,.483,.113)
    body.slab((0,-.22,-.152),7.85,7.703,.477,m.ivory,.431,.127)
    body.slab((0,-3.786,.086),6.821,.021,.008,m.alloy,.008,.002)
    # Two record transports share a housing. Their counters never roll.
    transport=[]
    for idx,x in enumerate((-1.67,1.67)):
        for s in (-1,1):
            body.screw(x+1.456*s,2.427,.088,.066,s*3.41+x)
            body.screw(x+1.456*s,-3.406,.088,.066,s*3.04-x)
        for j in range(4):
            body.slab((x-1.25+.13*j,2.413,.082),.06,.273,.034,m.linen,.027,.01)
        # Recess and two brushed rails, with fine registration marks.
        body.slab((x,-1.108,.083),2.216,4.381,.042,m.ink,.154,.017)
        body.slab((x,-1.112,.103),2.101,4.246,.023,m.black,.135,.01)
        for s in [-1,1]:
            body.slab((x+s*.826,-1.04,.15),.152,4.247,.153,m.slide,.038,.018)
            body.slab((x+s*.836,-1.04,.225),.047,4.139,.023,m.silver,.018,.005)
            body.slab((x+s*.468,-1.04,.144),.069,4.247,.104,m.sleeve,.015,.012)
            body.slab((x+s*1.028,-1.043,.124),.029,4.139,.032,m.brass,.013,.006)
            for i in range(15):
                body.slab((x+s*1.213,-.246-i*.196,.09),.137 if i%5==0 else .069,.015,.008,m.edge,.005,.002,steps=2,bs=1)
        # Soft black drums behind ground-metal trim. The type is printed
        # later so each 0 and its session ID come from the public evidence.
        body.slab((x,1.232,.396),3.074,2.119,.512,m.linen,.196,.084)
        body.slab((x,1.187,.643),3.11,2.031,.172,m.alloy,.155,.067)
        body.slab((x,1.173,.747),3.085,2.012,.168,m.ivory,.149,.063)
        body.slab((x,1.343,.826),1.424,1.384,.096,m.sleeve,.185,.048)
        body.slab((x,1.343,.875),1.297,1.292,.036,m.black,.153,.016)
        body.slab((x,1.343,.906),1.215,1.211,.033,m.ink,.126,.015)
        for sign in (-1,1):
            for j in range(6):
                body.slab((x+sign*1.115,1.089+.1*j,.836),.23 if j==3 else .14,.018,.014,
                          m.edge,.009,.004,steps=3,bs=1)
            body.screw(x+sign*1.284,.451,.836,.055,idx+.8*sign,False)
            # A mock gate exists on both tracks. Only one is approached.
            body.slab((x+sign*1.034,-1.53,.205),.436,.72,.216,m.sleeve,.107,.039)
            body.slab((x+sign*1.084,-1.53,.397),.284,.476,.294,m.slide,.074,.032)
            body.slab((x+sign*1.084,-1.53,.554),.249,.408,.052,m.silver,.042,.016)
            body.slab((x+sign*1.084,-1.53,.585),.136,.29,.021,m.ink,.039,.008)
        # The shutter recess spans both rails at the release station.
        body.slab((x,-1.53,.179),1.793,.202,.113,m.black,.049,.017)
        blade=m.Mill()
        blade.slab((0,0,-.292),1.886,.174,.584,m.sleeve,.038,.014)
        blade.slab((0,0,-.017),1.848,.162,.052,m.brass,.029,.009)
        blade.slab((0,0,.01),1.79,.143,.032,m.red,.026,.011)
        blade.slab((0,0,.027),1.48,.03,.009,m.ivory,.013,.003)
        lever=blade.place('Safety stop '+str(idx))
        # Hidden below an aperture until the initial read reaches its stop.
        read=m.add('Read '+str(idx),m.ticket('Read ticket '+str(idx),m.blue,1,True))
        transport.append((read,lever))
    body.place('Comparator')
    post=m.add('Probe',m.ticket('Empty counter probe',m.red,2,True))
    folio=m.Mill()
    for j in range(4):
        folio.slab(((3-j)*.011,.069*(3-j),-.109+.039*j),1.736,1.044,.042,
                   [m.alloy,m.linen,m.pale,m.paper][j],.072,.018,(.57,.059))
    for j in range(3):
        folio.stud((.727,.28*(j-1),.032),.043,.012,m.edge,.006)
    for i,w in enumerate((.11,.03,.024,.07,.025,.068)):
        folio.slab((-.692+i*.125,.378,.032),w,.035,.006,m.blue,.009,.002)
    stack=folio.place('Handoff')
    for i,x in enumerate([-3.97,3.97]):
        for j in range(2):
            shade=m.slab('Shade '+str(i)+str(j),(x*3.38+j*.69,2.5,5.3),6.625,.54 if j else 18,.25,m.black)
            shade.rotation_euler.z=radians(15.)
            shade.visible_camera=False
            shade.visible_glossy=False
    def pose(t):
        marks={}
        spread=ease(t,2.12,5.37)
        track=ease(t,5.96,11.53)
        follow=ease(t,10.95,13.59)
        settle=ease(t,13.6,15.1)
        dolly=ease(t,15.35,18.19)
        for i,x in enumerate((-1.67,1.67)):
            read,lever=transport[i]
            start=3.11+i*.1
            arrive=ease(t,start,start+1.68)
            retract=ease(t,5.71,7.) if i else 0.
            again=ease(t,11.03,13.1) if i else 0.
            postread=ease(t,13.68,14.18) if i else 0.
            y=1.13-1.95*arrive+1.95*retract-3.546*again
            z=.531+spring(t-start-1.68)-.912*postread
            read.location=(x,y,z)
            mark='left' if not i else 'right'
            m.mark_ticket(marks,mark,x,y,z)
            # A recheck can pass once the contact has fully retracted.
            up=(ease(t,6.65,7.22)-ease(t,10.33,10.93)) if i else 0
            lever.location=(x,-1.53,.183+.462*up)
            rect(marks,mark+'count',x,1.343,.925,.979,.995)
            rect(marks,mark+'id',x,.437,.842,2.284,.281)
            rect(marks,mark+'top',x,2.752,.086,2.89,.361)
            rect(marks,mark+'out',x,-2.48,.219,1.514,1.214)
            marks[mark+'contact']=(x,-1.441,.565)
        approach=ease(t,7.12,9.10)
        # Accelerate into contact, stop exactly on the sill, then rebound.
        u=m.clamp(t,7.12,9.1)
        a=.36*approach+.64*u*u
        py=1.15-2.097*a+spring(t-9.1,.027)+2.12*ease(t,9.88,10.94)
        post.location=(1.67,py,.531)
        if t<6.35 or t>11.05:post.location.z=-.42
        if 6.89<t<11.04:transport[1][0].location.z=-.42
        m.mark_ticket(marks,'probe',1.67,py,.531)
        # The output sheets rise only after the recheck reached the end.
        stack.location=(1.67,-2.49-.05*settle,-.32+.963*ease(t,14.18,14.93)+spring(t-14.93,.021))
        rect(marks,'files',1.542,-2.525,stack.location.z+.036,1.161,.607)
        room=ease(t,2.56,5.88)-ease(t,11.23,14.03)
        center=(.078*sin(t*.673)-.129*(1-spread)+1.624*dolly,
                1.533-1.356*spread-.39*track-.85*follow-.43*settle-.975*dolly+.172*room,
                .857-.487*spread+.211*dolly)
        dist=9.76+3.57*spread+.3*track-1.05*follow-1.19*settle-6.17*dolly+1.37*room
        f=1-spread
        m.camera(center,dist,6.2*f-2.2*spread+2*follow+7*dolly,
               55+27*spread-7.8*track+11*follow-17*dolly,
               (0.,1.343-2.169*spread-.63*track-1.051*follow,.925-.388*spread+.089*settle),
               .124+.196*spread+.172*track-.22*dolly)
        return marks
    return pose

def batch(m,rect,spring):
    """Every stud represents an exec call. No Skill call is mixed into this layer."""
    # Offset from block start. Only new-error has two known preview states.
    known={3,6,14}
    base=m.Mill()
    base.slab((-1.,0,-.51),90,90,.726,m.stone,.42,.078)
    base.slab((-3.63,0,-.24),16.3,10,.454,m.ivory,.46,.18)
    base.slab((.074,0,.028),6.37,7.11,.125,m.silver,.21,.046)
    base.slab((.074,0,.104),6.284,7.028,.159,m.ink,.201,.067)
    for s in (-1,1):
        for j in range(3):
            base.screw(3.036*s,s*3.282-s*.17*j,.187,.059,j+.24,True)
    for i in range(5):
        y=(2-i)*1.213
        for s in (-1,1):base.slab((0,y+s*.494,.189),5.73,.041,.023,m.brass,.018,.007)
    base.place('Registration bed')
    q=m.Mill()
    q.slab((0,0,-.117),1.659,.958,.23,m.ivory,.088,.029,(.543,.067))
    for i in range(3):
        q.stud((.687,.226*(i-1),0),.039,.009,m.black,.004)
    for j in range(6):
        q.stud((-.634+.205*j,-.161,.001),.079,.009,m.ink,.004)
        q.stud((-.634+.205*j,-.161,.005),.063,.009,m.black,.003)
    q.slab((-.463,.283,.002),.34,.028,.004,m.edge,.014,.001)
    qmesh=q.mesh('Fifteen trials')
    def pin(col):
        stud=m.Mill()
        stud.stud((0,0,-.091),.069,.182,col,.009,segments=28)
        return stud.mesh('Register pin '+col.name)
    shared=pin(m.blue)
    extra=pin(m.red)
    jobs=[]
    for k in range(15):
        # Each column is one block from the study.
        x=(k//5-1)*1.89
        y=(2-k%5)*1.213
        obj=m.add('Trial '+str(k+1),qmesh)
        marks=[m.add('Control '+str(k+1)+' '+str(j),extra if j==5 else shared) for j in range(5 if k in known else 6)]
        jobs.append((x,y,obj,marks))
    def pose(t):
        out={}
        pull=m.ease(t,.32,3.98)
        glide=m.ease(t,3.,7.6)
        register=m.ease(t,7.46,9.98)
        for i,(x,y,obj,markers) in enumerate(jobs):
            stamp=.11+.089*i
            if i in [7,8]:stamp=-.37
            ready=m.ease(t,stamp,stamp+.58)
            z=.433-.68*(1-ready)+spring(t-stamp-.58,.028)
            obj.location=(x,y,z)
            rect(out,'job'+str(i),x-.107,y+.138,z+.007,1.062,.185)
            for j,mark in enumerate(markers):
                start=2.54+.092*i+.18*j if j<5 else 5.287+.128*i
                mark.location=(x-.634+.205*j,y-.161,z-.023+.151*m.ease(t,start,start+.277)+spring(t-start-.277))
        look=(.021-3.451*pull-.198*glide+.606*register,-.103+.061*pull+.031*glide,.417)
        m.camera(look,5.73+16.31*pull+1.321*glide-.5*register,
                 -11.2+7.7*pull+2.62*glide,44.52+28.76*pull+6.2*glide,
                 (0,0,.46),.137+.382*pull)
        return out
    return pose
