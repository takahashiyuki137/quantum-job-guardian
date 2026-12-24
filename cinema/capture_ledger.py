"""Film the self-contained ledger UI from the same static source as GitHub Pages.

Use a fresh offline browser context. Only the animation clock is controlled.
The stored record, styles, visible text and commands are never substituted.
"""
from pathlib import Path
import argparse, json, hashlib, sys, math, os
from playwright.sync_api import sync_playwright

NAMES=['request','ledger','ids','get1','match','deny','get2','handoff']
STEP="""(first) => {
    if (!first) document.getElementById('next').click()
    document.documentElement.getBoundingClientRect()
    const anims = document.getAnimations()
    for(const a of anims){ a.pause(); a.currentTime = 0 }
    return {event:location.hash.slice(1), time:document.getElementById('clock').dateTime,
      duration:Math.max(0,...anims.map(a=>a.effect.getComputedTiming().endTime)),
      index:document.getElementById('index').textContent}
}"""
SEEK="""(t) => {
    for(const a of document.getAnimations()){ a.currentTime = t }
    document.documentElement.getBoundingClientRect()
}"""

def capture(repo, out, channel, dsf, probe):
    src=repo/'docs'/'ledger.html'
    raw=src.read_bytes()
    signatures=dict(sha256=hashlib.sha256(raw).hexdigest(),scale=dsf,channel=channel,
                    width=1280,height=720,probe=probe)
    out.mkdir(parents=True,exist_ok=True)
    log=out/'source.json'
    if log.exists() and signatures!=json.loads(log.read_bytes()):raise SystemExit('Use a new output folder')
    log.write_text(json.dumps(signatures,indent=2))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel=channel,executable_path=os.environ.get('QJG_BROWSER'),chromium_sandbox=True,
                                   args=['--disable-gpu','--disable-background-networking','--force-color-profile=srgb'])
        ctx=browser.new_context(viewport={'width':1280,'height':720},device_scale_factor=dsf,
                                offline=True,service_workers='block',locale='en-US',reduced_motion='no-preference')
        errors=[]
        ctx.on('request',lambda r:errors.append('network') if not r.url.startswith(('file:','data:')) else None)
        page=ctx.new_page()
        page.on('pageerror',lambda _e:errors.append('script'))
        page.goto(src.resolve().as_uri()+'#request',wait_until='load')
        page.evaluate('()=>document.fonts.ready')
        results={}
        try:
            for i,name in enumerate(NAMES):
                item=page.evaluate(STEP,i==0)
                assert item['event']==name and item['index'].strip()==f'{i+1} / 8',(name,item)
                count=math.ceil(item['duration']*.030)
                item['frames']=0 if probe else count
                results[name]=item
                print(name,item['duration'],flush=True)
                for k in range(0 if probe else count):
                    page.evaluate(SEEK,1000*k/30.)
                    saved=out/f'{name}-{k:02d}.png'
                    if not saved.exists():page.screenshot(path=saved,scale='device')
                page.evaluate(SEEK,max(1100.,item['duration']+20))
                page.screenshot(path=out/(name+'.png'),scale='device')
                if len(ctx.pages)!=1 or errors:raise RuntimeError('Unexpected activity')
                page.evaluate('()=>document.getAnimations().forEach(a=>a.finish())')
            if src.read_bytes()!=raw:raise RuntimeError('Page source changed during render')
            (out/'timing.json').write_text(json.dumps(results,indent=2))
        finally:
            ctx.close()
            browser.close()

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('out',type=Path)
    ap.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[1])
    ap.add_argument('--channel',choices=['chrome','msedge'])
    ap.add_argument('--scale',type=float,default=2.0)
    ap.add_argument('--probe',action='store_true')
    a=ap.parse_args()
    capture(a.repo,a.out,a.channel,a.scale,a.probe)
