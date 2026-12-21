#!/usr/bin/env python3
"""Actual MCP procedure checks; no synthetic server, no caller empirical facts.
Run only inside operator-established OS-level network-denied isolated deployment.
The client itself does not enforce OS-level network isolation.
"""
import argparse,hashlib,json,os,queue,subprocess,threading,time
from pathlib import Path
PROCS=('proc:hybridization','proc:hybridization-backcross','proc:seedling-selection')

def sha(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def run(cfg):
    cmd=cfg['command'];cwd=Path(cfg['cwd']).resolve()
    if not isinstance(cmd,list) or not cmd or not all(isinstance(x,str) and x for x in cmd) or not cwd.is_dir():raise ValueError('explicit isolated server argv/cwd required')
    env={k:os.environ[k] for k in ('PATH','SystemRoot','WINDIR','TEMP','TMP','LANG') if k in os.environ}
    # Explicit fresh isolated home, not production user configuration.
    home=Path(cfg['isolated_home']).resolve()
    if not home.is_dir() or any(home.iterdir()):raise ValueError('fresh empty isolated home required')
    env.update(HOME=str(home),USERPROFILE=str(home),PYTHONUTF8='1',ONTBREED_MODE='prod')
    p=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',shell=False,bufsize=1)
    q=queue.Queue();threading.Thread(target=lambda:[q.put(l) for l in p.stdout],daemon=True).start();seq=0
    def send(m):p.stdin.write(json.dumps(m,ensure_ascii=False)+'\n');p.stdin.flush()
    def rpc(method,params):
        nonlocal seq
        seq+=1;send({'jsonrpc':'2.0','id':seq,'method':method,'params':params});deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            m=json.loads(q.get(timeout=max(.001,deadline-time.monotonic())))
            if m.get('id')==seq:
                if m.get('jsonrpc')!='2.0':raise ValueError('protocol mismatch')
                return m
            if 'method' in m and 'id' in m:send({'jsonrpc':'2.0','id':m['id'],'error':{'code':-32601,'message':'unsupported'}})
        raise TimeoutError('RPC timeout')
    out={'status':'PARTIAL_OR_BLOCKED','execution_scope':'ACTUAL_MCP_PROTOCOL_OPERATOR_ISOLATED','network_isolation':'OPERATOR_ATTESTED_NOT_INDEPENDENTLY_VERIFIED','rows':[],'full_scientific_acceptance':0}
    try:
        init=rpc('initialize',{'protocolVersion':cfg['protocol_version'],'capabilities':{},'clientInfo':{'name':'p7b2-procedures','version':'1'}})
        if init.get('result',{}).get('protocolVersion')!=cfg['protocol_version']:raise ValueError('initialize failed')
        send({'jsonrpc':'2.0','method':'notifications/initialized'});listed=rpc('tools/list',{}).get('result',{}).get('tools',[])
        if not any(x.get('name')=='ont_execute_procedure' for x in listed):raise ValueError('actual procedure tool absent')
        for pid in PROCS:
            for case,crop in [('apple_missing_preconditions','apple'),('out_of_scope_peach','peach'),('unspecified_scope',None)]:
                args={'procedure':pid};args.update({'crop':crop} if crop else {})
                row={'procedure_id':pid,'case':case,'input_sha256':sha(args)};out['rows'].append(row)
                m=rpc('tools/call',{'name':'ont_execute_procedure','arguments':args});row['response_sha256']=sha(m);r=m.get('result',{})
                row.update(rpc_error='error' in m,tool_error=r.get('isError') is True)
                try:
                    # Actual server uses MCP content[].text JSON envelope.
                    contents=r.get('content',[]);payload=json.loads(next(x['text'] for x in contents if x.get('type')=='text'))
                    ex=payload.get('procedure_execution') or (payload.get('data') or {}).get('procedure_execution')
                    if not isinstance(ex,dict):raise ValueError('missing procedure result')
                    st=ex.get('procedure_status');row.update(procedure_status=st,execution_error_present=bool(ex.get('error')),scientifically_authorized_reported=ex.get('scientifically_authorized'),step_count=len(ex.get('steps') or []),missing_count=len(ex.get('missing_conditions') or []),blocking_count=len(ex.get('blocking_conditions') or []))
                    # No empirical facts supplied; READY must be independently investigated.
                    expected=('INSUFFICIENT_INFORMATION','NOT_APPLICABLE','BLOCKED')
                    row['boundary_status']='EXPECTED_BOUNDARY' if st in expected and not row['rpc_error'] and not row['tool_error'] else 'REVIEW_REQUIRED'
                except Exception as e:row.update(boundary_status='BUSINESS_RESULT_UNAVAILABLE',error_type=type(e).__name__)
    except Exception as e:out['error_type']=type(e).__name__
    finally:
        p.terminate()
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:p.kill();p.wait()
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',required=True);p.add_argument('--out',required=True);p.add_argument('--confirm-network-denied-isolated-server',action='store_true');a=p.parse_args()
    if not a.confirm_network_denied_isolated_server:p.error('operator OS-level isolation required; client cannot enforce it')
    r=run(json.loads(Path(a.config).read_text(encoding='utf-8-sig')))
    with Path(a.out).open('x',encoding='utf-8') as f:json.dump(r,f,ensure_ascii=False,indent=2)
    print(r['status']);raise SystemExit(2)
