"""Lettering and camera impulses on the posted job, press and return plates."""
import json,math
from ink import *

def opener(im,v,f):
    t=f/30
    for i,job in enumerate(('Q-17','Q-42')):
        ticket(im,v,job,job,'TIMEOUT','red',.982,smooth(t,3.23+.423*i,3.58+.423*i))
    alpha=1-smooth(t,3.72,4.49)
    shade(im,'left',.89*alpha,.082)
    a=gate(t,-.08,4.06,.38)
    label(im,'Two quantum jobs',89,579+24*(1-a),105,CREAM,'headline',a,maxw=803)
    b=gate(t,.50,4.09,.42)
    label(im,'timed out.',86,694+31*(1-b),133,CREAM,'heavy',b)
    label(im,'SYNTHETIC QUEUE',92,488,38,CREAM,'bold',a)
    ask=gate(t,4.68,8.99,.42)
    shade(im,'top',.95*ask,.18,'#f3ebde')
    label(im,'Would you submit them again?',960,113+18*(1-ask),84,BLACK,'headline',ask,'cm',1560)
    return im

def breakaway(im,v,f):
    t=f/30
    for i,job in enumerate(('Q-17','Q-42')):
        ticket(im,v,job,job,'TIMEOUT','red')
        ticket(im,v,'queue'+str(i),job,['RUNNING','FAILED'][i],['blue','white'][i])
    # The blue ticket passes over the queue legend on its way to the right.
    for key,msg,arrival in [('client','Client',2.38),('queue','Queue',2.84)]:
        tag(im,v,key+'Label',msg,CREAM,gate(t,arrival,7.066),3.66,'medium')
    wait=gate(t,.317,3.44,.228)
    shade(im,'top',.86*gate(t,.084,3.55,.32),.12)
    label(im,'The client stopped waiting.',960,79,64,CREAM,'headline',wait,'cm',1580)
    r=gate(t,4.30,7.94,.36)
    shade(im,'bottom',.68*r,.0)
    label(im,'Sending Q-17 again could run it twice.',960,1016-16*r,67,CREAM,'headline',r,'cm',1678)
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
    sub='GET only · One path' if t<4.13 else 'Test write · Counter only' if t<7.5 else 'Test write blocked' if t<10.48 else 'Read again'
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
                          ('0 POSTs received',(.71,.5,.566,.881),'headline')],BLACK,.99,14.554,clip='light')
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
    label(im,'Try the demo on GitHub Pages',x+4,838,43,BLACK,'headline',a,maxw=854)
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
    label(im,'The mock received zero POSTs in both runs.',960,108,80,BLACK,'headline',intro,'cm',1768)
    label(im,'RECORDED RUNS   /   DIFFERENT BUILDS',960,216,37,BLACK,'medium',intro,'cm')
    # Hold long enough to read the contrast while the probe reaches the bar.
    alpha=gate(t,5.385,8.695,.28)
    shade(im,'bottom',.914*alpha,.24)
    label(im,'One run claimed “unchanged” after one read.',960,969,62,CREAM,'headline',alpha,'cm',1708)
    alpha=gate(t,8.91,12.02,.25)
    shade(im,'bottom',.954*alpha,.232)
    label(im,'Only one tested the security boundary.',960,970,72,CREAM,'headline',alpha,'cm',1697)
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

def register(im,v,f):
    t=f/30
    # The registration pattern corresponds to the scheduled order, column by column.
    head=smooth(t,2.22,3.14)
    sub=smooth(t,3.26,4.18)
    shade(im,'left',.96*head,.032,'#f5eee1')
    label(im,'OPENCLAW   /   SEPARATE READ-ONLY DRILLS',96,125,38,BLACK,'bold',head,maxw=816)
    label(im,'15 requests.',87,294+37*(1-head),124,BLACK,'heavy',head,maxw=805)
    label(im,'87 commands.',87,453+41*(1-sub),124,BLACK,'heavy',sub,maxw=819)
    last=smooth(t,5.12,5.98)
    label(im,'12 rechecks found 3 completions.',95,657+25*(1-last),54,'#ad300a','headline',last,maxw=843)
    proof=smooth(t,6.65,7.25)
    label(im,'15 of 15 handoffs verified.',95,782,54,BLACK,'headline',proof,maxw=798)
    label(im,'Fixed Python finished faster.',95,902,44,BLACK,'book',proof,maxw=805)
    return im

def imprint(shot,im,v,f):
    return {'opening':opener,'signal':breakaway,'boundary':press,'return':closing,
            'fork':compare,'batch':register,'witness':witnesses,'decision':decision}[shot](im,v,f)
