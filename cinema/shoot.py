"""Run an isolated Cycles take with its temporary files in the plate directory."""
import argparse, datetime, json, os, pathlib, re, subprocess, sys, time, shutil
ROOT=pathlib.Path(__file__).resolve().parent
BIN=os.environ.get('BLENDER_BIN') or shutil.which('blender')
def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name',help='New take directory, or existing matching take to resume')
    parser.add_argument('--threads',type=int,default=4,choices=range(1,17))
    parser.add_argument('--device',default='CPU',choices=['CPU','OPTIX','CUDA'])
    parser.add_argument('--interval',type=float,default=3)
    parser.add_argument('--insert',action='store_true',help='Use the tracking and comparison camera rig')
    args,scene_args=parser.parse_known_args()
    if not BIN:parser.error('Set BLENDER_BIN to the Blender executable or put blender on PATH')
    if not re.match('^[a-zA-Z0-9_-]{1,50}$',args.name): raise ValueError(args.name)
    dest=ROOT/args.name
    dest.mkdir(exist_ok=True)
    temporary=ROOT/'scratch'/args.name
    temporary.mkdir(parents=True,exist_ok=True)
    env=os.environ.copy()
    env.update({'TMP':str(temporary),'TEMP':str(temporary),'BLENDER_USER_RESOURCES':str(temporary/'resources'),
                'PYTHONDONTWRITEBYTECODE':'1','OMP_NUM_THREADS':str(args.threads),'OPENBLAS_NUM_THREADS':'1',
                'MKL_NUM_THREADS':'1','CUDA_CACHE_PATH':str(temporary/'cuda_cache'),
                'OPTIX_CACHE_PATH':str(temporary/'optix_cache')})
    if args.device=='CPU':env['CUDA_VISIBLE_DEVICES']='-1'
    now=datetime.datetime.now().astimezone()
    serial=now.strftime('%Y%m%d-%H%M%S-%f')
    cmd=[BIN,'-b','--factory-startup','--disable-autoexec','-t',str(args.threads),'--python-exit-code','1',
         '--python',str(ROOT/('inserts.py' if args.insert else 'mill.py')),'--','--out',args.name,'--device',args.device,*scene_args]
    lines=[]
    def sample():
        if os.environ.get("QJG_DEVICE_SAMPLING")!="1": return
        try:
            vals=subprocess.check_output(['nvidia-smi','--query-gpu=timestamp,memory.used,utilization.gpu,temperature.gpu','--format=csv,noheader,nounits'],
                                         encoding='utf8',timeout=3,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).splitlines()[0].split(',')
            lines.append([vals[0], *[int(x) for x in vals[1:]]])
        except (ValueError,OSError,subprocess.TimeoutExpired,subprocess.CalledProcessError,IndexError): pass
    sample()
    start=time.perf_counter()
    log=dest/(serial+'.log')
    with open(log,'wb') as outf:
        p=subprocess.Popen(cmd,env=env,stdout=outf,stderr=subprocess.STDOUT,cwd=ROOT,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
        print(f'Logging {args.device} take {p.pid} to {log.name}',flush=True)
        while p.poll() is None:
            try:p.wait(timeout=max(1.,args.interval))
            except subprocess.TimeoutExpired: sample()
        sample()
    duration=round(time.perf_counter()-start,3)
    rec={'command':cmd,'started':now.isoformat(),'duration_s':duration,'exitcode':p.returncode,
         'metric':'Whole-device readings, not attributable to this process',
         'traces':['local_time','used_MiB','utilization_pct','temperature_C'],
         'samples':lines,'baseline_MiB':lines[0][1] if lines else None,'peak_MiB':max(x[1] for x in lines) if lines else None}
    (dest/(serial+'.json')).write_text(json.dumps(rec,indent=1),encoding='utf8')
    saved=log.read_text(encoding='utf-8',errors='replace')
    if p.returncode:print(saved[-3000:])
    else:print('\n'.join(s for s in saved.splitlines() if s.startswith('PLATE'))[-2300:])
    print('Seconds',duration,'GPU device-wide baseline/peak MiB',rec['baseline_MiB'],rec['peak_MiB'])
    return p.returncode
if __name__=='__main__':sys.exit(run())

