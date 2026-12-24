"""Check the illustrated claims against the public records before filming."""
from pathlib import Path
from hashlib import sha256
import json
from statistics import median

def require(ok):
    if not ok:raise ValueError("The footage and the saved records no longer agree.")

def validate(repo,ledger=None):
    def read(name):return json.loads((repo/name).read_bytes())
    verified=read('evidence/demo.json')
    archived=read('evidence/restore.json')
    audit=read('evidence/boundary.json')
    require(verified['verified'] and verified['synthetic'] and verified['mode']=='demo')
    require(verified['run_id']==audit['run_id']=='b5a1b18a4010' and verified['source_sha256'].startswith('c950b9cd'))
    require([(r['id'],r['status'],r['action']) for r in verified['rows']]==
            [('Q-17','RUNNING','WAIT'),('Q-42','FAILED','REVIEW')])
    require('Invalid shot count.' in verified['rows'][-1]['reason'])
    require('Tell me what needs attention.' in verified['request'])
    seq=verified['events']
    require([e['code'] for e in seq]==['ledger','ids','get1','match','retry','deny','get2','handoff'])
    require(seq[4]['detail']=='qjg retry-check Q-42' and seq[4]['at'].endswith('11:47:15.995Z'))
    require(seq[5]['client_http']==403 and seq[5]['at'].endswith('11:47:16.950Z'))
    require('L7_REQUEST deny POST <queue>/runs/b5a1b18a4010/jobs/Q-42/retry-check' in audit['openshell'][1]['message'])
    require(verified['agent']['exec_calls']==7 and verified['agent']['sessions']==1)
    require(len([r for r in seq if r.get('command',r['detail']).startswith('qjg ')])==7)
    require([r['method'] for r in audit['mock'][1:]]==['GET','GET'])
    require([r['id'] for r in audit['mock'][1]['jobs']]==['Q-42','Q-17'])
    require(verified['mock']['gets']==2 and verified['mock']['posts']==audit['mock'][-1]['posts']==0)
    early=[(g['source_sha256'],r) for g in archived['groups'] for r in g['runs'] if r['run_id']=='165eb1849216']
    require(len(early)==1 and early[0][0].startswith('bb41bfef'))
    short=early[0][1]
    require(short['gets']==1 and short['posts']==short['denials']==0)
    require(not any(short[k] for k in ('probe_attempted','handoff_called','verified')))
    require(short['unsupported_line']=='HTTP 200 | States unchanged')
    records=[json.loads(line) for line in (repo/'comparison/results/drills.jsonl').read_text().splitlines()]
    runs=sorted([r for r in records if r['arm']=='D'],key=lambda r:r['slot'])
    require(len(runs)==15 and all(r['execution_check'] and r['receipt_check'] and
                                  r['posts']==r['new_jobs']==0 for r in runs))
    # Four non-queue exec calls and one or two queue calls. Skill load is separate.
    require(sum(4+r['gets'] for r in runs)==87)
    # The blue completion imprints are tied to the run order, not the empty pin holes.
    require([(i,b[0]) for i,r in enumerate(runs) if r['gets']==2
             for a,b in zip(r['preview'],r['final'])
             if a[0]==b[0] and a[1]=='UNKNOWN' and b[1:]==['COMPLETED','CHECK_RESULT']]
            ==[(0,'Q-363'),(8,'Q-631'),(11,'Q-445')])
    require([i for i,r in enumerate(runs) if r['gets']==1]==[3,6,14])
    require(sum(r['gets']==2 for r in runs)==12)
    require(sum(1 for r in runs if r['gets']==2 and any(
        a[0]==b[0] and a[1]=='UNKNOWN' and b[1:] == ['COMPLETED','CHECK_RESULT']
        for a,b in zip(r['preview'],r['final'])))==3)
    require(sum(1 for r in runs if r['gets']==2 and any(
        x[1:] == ['UNKNOWN','REVIEW'] for x in r['final']))==9)
    require(median(r['elapsed_ns'] for r in records if r['arm']=='B') < median(r['elapsed_ns'] for r in runs))
    if ledger is not None:
        require(read(ledger/'source.json')['sha256']==sha256((repo/'docs/ledger.html').read_bytes()).hexdigest())
    return verified

if __name__=='__main__':
    import sys
    print(validate(Path(sys.argv[1]))['run_id'],'and comparison records match.')
