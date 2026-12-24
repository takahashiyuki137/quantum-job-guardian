"""A three-leaf audit stack with independent feed wheels and a common stamp."""
from math import pi, sin, cos
from mathutils import Vector

def decision(m,rect,spring):
    """A live-action-style macro of an engraved paper feed. Text is a log extract."""
    case=m.Mill()
    case.slab((0,0,-.91),38,37,1,m.stone,.23,.06)
    case.slab((0,0,-.281),10.7,6.25,.463,m.sleeve,.217,.097)
    case.slab((0,0,-.037),10.3,6.18,.094,m.alloy,.185,.024)
    case.slab((0,0,.006),9.94,5.63,.041,m.ink,.117,.018)
    for side in (-1,1):
        y=2.092*side
        case.slab((0,y,.071),9.495,.436,.27,m.slide,.11,.045)
        case.slab((0,y,.204),9.014,.293,.075,m.silver,.072,.021)
        case.slab((0,y,.245),8.911,.107,.032,m.alloy,.031,.011)
        case.slab((0,side*1.724,.091),9.341,.085,.11,m.black,.036,.019)
        for s in (-1,1):case.screw(4.19*s,y,.255,.078,s*y,True)
        for i in range(6):
            case.slab((0,side*(.207+.225*i),.105),9.337,.105,.081,m.slide,.043,.019)
    case.place('Log track')
    note=m.Mill()
    note.slab((0,0,-.067),7.079,3.238,.132,m.linen,.161,.036,(2.784,.114),steps=16)
    note.slab((0,0,.0),7.091,3.254,.077,m.paper,.17,.034,(2.784,.11),steps=16)
    note.slab((-3.234,.057,.038),.088,2.473,.012,m.red,.039,.004)
    for i in range(21):note.slab((2.784,1.334-.133*i,.038),.012,.086,.008,m.edge,.005,.003,steps=3,bs=1)
    for j in range(3):note.stud((3.153,(j-1)*.785,.039),.125,.009,m.black,.004,segments=32)
    for y in [ .748,-.786 ]:
        note.slab((-.257,y,.039),5.58,.012,.007,m.edge,.005,.002,steps=3,bs=1)
    slip=note.place('Network record')
    def pose(t):
        marks={}
        lock=m.ease(t,-.436,.239)
        away=m.ease(t,2.712,3.36)
        x=-3.74*(1-lock)+3.7*away+spring(t-.239,.018)
        slip.location=x,0,.354
        for key,y,w,h in [('event',1.077,5.345,.326),('kind',.274,5.34,.477),
                          ('route',-.378,5.365,.263),('verdict',-1.138,5.356,.368)]:
            rect(marks,key,x-.229,y,.399,w,h)
        pan=m.ease(t,-.37,2.86)
        m.camera((-.032-.12*pan+.24*away,0,.37),14.12-.919*pan,
                 -6.35+8.78*pan,61.53+15.*pan,(0,0,.399),.445)
        return marks
    return pose

def witness(m,rect,spring):
    base=m.Mill()
    base.slab((0,0,-.54),54,48,.875,m.stone,.5,.23)
    base.slab((0,0,-.175),9.437,5.18,.416,m.silver,.337,.117)
    base.slab((0,0,.046),9.337,5.054,.125,m.sleeve,.294,.06)
    base.slab((0,0,.134),9.24,4.942,.107,m.ink,.279,.046)
    base.slab((-.146,0,.197),7.12,4.262,.054,m.black,.179,.025)
    for s in [-1,1]:
        x=s*4.247
        base.slab((x,0,.163),.667,4.967,.509,m.sleeve,.151,.062)
        base.slab((x,0,.425),.588,4.771,.148,m.silver,.102,.05)
        base.slab((x,0,.496),.457,4.566,.044,m.slide,.088,.018)
        for y in [-2.071,2.071]:
            base.screw(x,y,.518,.091,x+y,True)
        for j in range(23):
            base.slab((x,1.743-j*.161,.513),.269 if j%5==0 else .154,.037,.018,m.black,.016,.006,steps=2)
        base.slab((0,2.116*s,.199),7.526,.096,.16,m.alloy,.04,.026)
        base.slab((0,2.116*s,.281),7.44,.051,.027,m.silver,.017,.004)
        base.screw(3.585*s,s*1.844,.197,.07,x,True)
    base.place('Host inspection bed')
    sheets=[]
    for i in range(3):
        leaf=m.Mill()
        stock=[m.paper,m.ivory,m.pale][i]
        leaf.slab((0.,0.,-.033),6.526,2.118,.066,stock,.094,.018,(2.825,.067),steps=14)
        leaf.slab((-2.954,.617,.002),.086,.42,.008,[m.blue,m.red,m.ink][i],.035,.002)
        for j in range(4):
            leaf.stud((3.068,.261+j*.185,.002),.045,.007,m.ink,.003,segments=20)
        for j in range(18):
            leaf.slab((2.825,.87-j*.104,.002),.013,.067,.006,m.edge,.005,.002,steps=3,bs=1)
        for j in range(2):
            leaf.slab((-.02,.228-.026*j,.001),5.873,.011,.006,m.linen,.004,.001,steps=2,bs=1)
        sheets.append(leaf.place('Record '+str(i+1)))
    # The gripper descends vertically for registration. It withdraws sideways
    # after the hammer stroke to expose the three hole punches.
    clamp=m.Mill()
    clamp.slab((.159,.186,.191),2.057,3.813,.203,m.sleeve,.113,.037)
    clamp.slab((.19,.186,.305),1.925,3.691,.047,m.slide,.096,.019)
    clamp.slab((.176,.166,.336),1.81,3.565,.04,m.silver,.091,.017)
    clamp.slab((.181,.214,.413),1.688,3.228,.157,m.ink,.095,.036)
    for i in range(3):
        clamp.slab((.148,1.283-i*1.09,.492),1.36,.229,.038,m.edge,.082,.012)
        clamp.slab((.118,1.284-i*1.09,.515),1.317,.172,.041,m.brass,.07,.013)
    for y in (-1.497,1.865):clamp.screw(.26,y,.354,.052,1+y)
    for i in range(3):clamp.stud((.0,1.274-i*.857,.045),.1,.088,m.alloy,.006)
    stamp=clamp.place('Register press')
    def pose(t):
        marks={}
        for i,leaf in enumerate(sheets):
            start=.12+1.15*i
            u=m.ease(t,start,start+.736)
            x=-7.755*(1-u)+spring(t-start-.736,.028)
            y=.854*(1-i)
            z=.301+.076*i+.067*(1-u)+spring(t-start-.736,.009)
            leaf.location=(x,y,z)
            rect(marks,'label'+str(i),x-1.802,y+.604,z+.01,1.79,.373)
            rect(marks,'detail'+str(i),x+.986,y+.604,z+.01,3.46,.36)
            rect(marks,'time'+str(i),x-1.802,y+.389,z+.01,1.79,.126)
        rect(marks,'checked',-.177,-1.239,.468,5.114,.644)
        x=m.ease(t,3.26,3.982)-m.ease(t,4.157,4.863)
        z=m.ease(t,3.873,4.007)-m.ease(t,4.097,4.305)
        stamp.location=(3.05+3.08*(1-x),.125,1.116-.652*z+spring(t-4.007,.037))
        glide=m.ease(t,0.,3.99)
        zoom=m.ease(t,4.01,6.1)
        look=(-.164*(1-glide),.932*(1-glide)-.276*zoom,.451)
        m.camera(look,11.72+1.891*glide-2.56*zoom,-6.74+7.2*glide-3.3*zoom,
                 48+38*glide-13.2*zoom,(0.,1.22-1.97*glide,.392),.179+.318*glide-.069*zoom)
        return marks
    return pose
