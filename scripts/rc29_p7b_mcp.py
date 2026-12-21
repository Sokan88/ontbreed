#!/usr/bin/env python3
"""Protocol-level stdio tests of an operator-provided actual MCP server. No bundled server.
Run only in network-denied isolated test environment with empty/open approved fixtures.
No response payloads exported. Not scientific acceptance.
"""
import argparse,hashlib,json,os,queue,subprocess,threading,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
NAMES=[x.split(':',1)[1] for x in json.loads((ROOT/'baseline/feature_baseline.json').read_text(encoding='utf-8-sig'))['feature_ids'] if x.startswith('mcp_tool:')]
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def run(cfg):
    if set(cfg['cases'])!=set(NAMES):raise ValueError('exact 23 baseline names required')
    cmd=cfg['command'];cwd=Path(cfg['cwd']).resolve()
    if not isinstance(cmd,list) or not cmd or not all(isinstance(x,str) and x for x in cmd) or not cwd.is_dir():raise ValueError('explicit local server argv/cwd required')
    # Intentionally do not inherit API credentials or arbitrary environment.
    env={k:os.environ[k] for k in ('PATH','SystemRoot','WINDIR','TEMP','TMP','HOME','USERPROFILE','LANG') if k in os.environ}
    p=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',shell=False,bufsize=1)
    q=queue.Queue();threading.Thread(target=lambda:[q.put(line) for line in p.stdout],daemon=True).start();seq=0
    def send(msg):p.stdin.write(json.dumps(msg,ensure_ascii=False)+'\n');p.stdin.flush()
    def rpc(method,params):
        nonlocal seq
        seq+=1;send({'jsonrpc':'2.0','id':seq,'method':method,'params':params});until=time.monotonic()+30
        while True:
            line=q.get(timeout=max(.001,until-time.monotonic()));x=json.loads(line)
            if x.get('id')==seq:
                if x.get('jsonrpc')!='2.0':raise ValueError('invalid jsonrpc version')
                return x
            if 'method' in x and 'id' in x:send({'jsonrpc':'2.0','id':x['id'],'error':{'code':-32601,'message':'unsupported in isolated test'}})
            if time.monotonic()>until:raise TimeoutError('protocol timeout')
    rows=[];out={'status':'PARTIAL_OR_BLOCKED','scope':'OPERATOR_CONFIGURED_ISOLATED_STDIO','tools':rows,'scientific_acceptance':'NOT_TESTED','public_release':'BLOCKED'}
    try:
        init=rpc('initialize',{'protocolVersion':cfg['protocol_version'],'capabilities':{},'clientInfo':{'name':'rc29-p7b-test','version':'1'}})
        if 'error' in init or init.get('result',{}).get('protocolVersion')!=cfg['protocol_version']:raise ValueError('initialize mismatch')
        out['initialize_sha256']=sha(init);send({'jsonrpc':'2.0','method':'notifications/initialized'})
        listed={};cursor=None;seen=set()
        for _ in range(100):
            resp=rpc('tools/list',{'cursor':cursor} if cursor else {});r=resp.get('result')
            if not isinstance(r,dict):raise ValueError('tools/list failed')
            for t in r['tools']:
                if t['name'] in listed:raise ValueError('duplicate tool')
                listed[t['name']]=t
            cursor=r.get('nextCursor')
            if not cursor:break
            if cursor in seen:raise ValueError('cursor loop')
            seen.add(cursor)
        else:raise ValueError('pagination limit')
        out['registered_baseline_count']=sum(n in listed for n in NAMES)
        for n in NAMES:
            args=cfg['cases'][n];row={'id':'mcp_tool:'+n,'status':'NOT_TESTED'};rows.append(row)
            if n not in listed:row['status']='BLOCKED_TOOL_NOT_REGISTERED';continue
            row['schema_sha256']=sha(listed[n])
            if args is None:continue
            if not isinstance(args,dict):raise ValueError('case arguments must be object or null')
            result=rpc('tools/call',{'name':n,'arguments':args});row.update(input_sha256=sha(args),output_sha256=sha(result),status='PROTOCOL_RESPONSE_REVIEW_REQUIRED',rpc_error='error' in result,tool_error=result.get('result',{}).get('isError') is True)
    except Exception as e:out['error_type']=type(e).__name__
    finally:
        p.terminate()
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:p.kill();p.wait()
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',required=True);p.add_argument('--out',required=True);p.add_argument('--confirm-network-denied-isolated-server',action='store_true');a=p.parse_args()
    if not a.confirm_network_denied_isolated_server:p.error('network-denied isolation required; this script does not enforce OS network isolation')
    result=run(json.loads(Path(a.config).read_text(encoding='utf-8-sig')))
    with Path(a.out).open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,ensure_ascii=False)
    print(result['status']);raise SystemExit(2)
