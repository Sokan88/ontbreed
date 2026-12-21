"""Optional real local host HTTP smoke. No host configuration, model calls or raw rows.
Only use with an already running isolated empty/open-data profile, never a restricted clone.
HTTP reachability is NOT tool execution, UI interaction or scientific parity.
"""
import argparse,hashlib,http.client,json
from urllib.parse import urlsplit
from pathlib import Path

ROUTES=('health','meta','network_ui','breeding_ui')
def smoke(url,confirmed):
    u=urlsplit(url)
    if not confirmed or u.scheme!='http' or u.hostname not in ('127.0.0.1','::1') or u.username or u.password or u.query or u.fragment or u.path not in ('','/') or not u.port:raise ValueError('explicit isolated loopback http profile and port required')
    result={}
    for route in ROUTES:
        conn=http.client.HTTPConnection(u.hostname,u.port,timeout=20)
        try:
            conn.request('GET','/plugin/ontbreed-v2/'+route,headers={'Accept':'*/*','Connection':'close'})
            r=conn.getresponse();b=r.read(4*1024*1024+1)
            result[route]={'http_status':r.status,'body_bytes':len(b),'sha256':hashlib.sha256(b).hexdigest() if len(b)<=4*1024*1024 else None,'status':'HTTP_REACHABLE_NOT_EXECUTION_PARITY' if r.status==200 and b and len(b)<=4*1024*1024 else 'BLOCKED_OR_UNREACHABLE'}
        except OSError as e:result[route]={'status':'BLOCKED_OR_UNREACHABLE','error_type':type(e).__name__}
        finally:conn.close()
    return {'status':'LOOPBACK_HTTP_SMOKE_ONLY','checks':result,'profile_isolation':'OPERATOR_ATTESTED_NOT_INDEPENDENTLY_VERIFIED','real_host_identity':'NOT_INDEPENDENTLY_VERIFIED','model_calls':0,'host_tool_execution':'NOT_TESTED','browser_interaction':'NOT_TESTED','full_scientific_parity':'NOT_TESTED','public_release':'BLOCKED'}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--url',required=True);p.add_argument('--confirm-isolated-open-profile',action='store_true');p.add_argument('--out',required=True);a=p.parse_args()
    r=smoke(a.url,a.confirm_isolated_open_profile)
    with Path(a.out).open('x',encoding='utf-8') as f:json.dump(r,f,indent=2)
