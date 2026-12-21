#!/usr/bin/env python3
"""48 actual HTTP requests and 26 real host service tool calls on EMPTY profile.
Do not interpret HTTP 200 or tool return as business/scientific acceptance.
"""
import argparse,hashlib,http.client,json,os,time
from pathlib import Path
from urllib.parse import urlsplit,urlencode
CASES=json.loads(Path(__file__).with_name('p7b_host_cases.json').read_text(encoding='utf-8'))
MAX=16*1024*1024

def run(url,secret):
    u=urlsplit(url)
    if u.scheme!='http' or u.hostname not in ('127.0.0.1','::1') or not u.port or u.path not in ('','/') or u.username or u.password or u.query or u.fragment or len(secret)<32:raise ValueError('isolated loopback URL and test secret required')
    def request(path,method='GET',payload=None):
        conn=http.client.HTTPConnection(u.hostname,u.port,timeout=40);t=time.monotonic()
        headers={'Accept':'*/*','Connection':'close'}
        if path=='/p7b_host_probe':headers['X-P7B-Test-Secret']=secret
        if payload is not None:headers['Content-Type']='application/json'
        try:
            conn.request(method,'/plugin/ontbreed-v2'+path,json.dumps(payload) if payload is not None else None,headers)
            r=conn.getresponse();b=r.read(MAX+1);out={'http_status':r.status,'bytes':len(b),'elapsed_s':time.monotonic()-t,'sha256':hashlib.sha256(b).hexdigest() if len(b)<=MAX else None,'content_type':str(r.getheader('Content-Type') or '').split(';')[0]}
            if len(b)>MAX:return {**out,'execution':'RESPONSE_TOO_LARGE'},None
            try:obj=json.loads(b)
            except (ValueError,UnicodeError):obj=None
            return {**out,'execution':'HTTP_RESPONSE_REVIEW_REQUIRED'},obj
        except (OSError,http.client.HTTPException) as e:return {'execution':'TRANSPORT_ERROR','error_type':type(e).__name__},None
        finally:conn.close()
    # Authorize via actual diagnostic endpoint before *any* regular HTTP case.
    pre,obj=request('/p7b_host_probe','POST',{'name':'ont_find_gene'})
    if pre.get('http_status')!=200 or not isinstance(obj,dict) or obj.get('status')!='HOST_TOOL_RETURNED_REVIEW_REQUIRED' or obj.get('scope')!='EMPTY_PROFILE_NOT_SCIENTIFIC_PARITY':
        return {'status':'BLOCKED_PROFILE_OR_TOOL_SERVICE','preflight':pre,'http':[],'tools':[],'full_host_parity':'NOT_TESTED'}
    tool_rows=[];host_pid=obj.get('host_pid')
    for name in CASES['tools']:
        r,x=(pre,obj) if name=='ont_find_gene' else request('/p7b_host_probe','POST',{'name':name})
        out={'id':'tool:'+name,**r}
        if isinstance(x,dict):
            out.update({k:x[k] for k in ('status','name','call_id','host_pid','elapsed_ms','input_sha256','output_sha256','output_bytes','host_error','business_status','business_ok','scope') if k in x})
        tool_rows.append(out)
    http_rows=[]
    for path,args in CASES['http'].items():
        q=urlencode(args);r,x=request(path+('?' +q if q else ''))
        y={'id':'route:'+path,'input_sha256':hashlib.sha256(json.dumps(args,sort_keys=True).encode()).hexdigest(),**r}
        if isinstance(x,dict):
            y['json_object']=True;y['business_ok']=x.get('ok') if type(x.get('ok')) is bool else None;y['business_status']=x.get('status') if isinstance(x.get('status'),str) and x.get('status') in ('OK','UNKNOWN','DATA_GAP','BLOCKED','PARTIAL_OR_BLOCKED') else None
            y['error_present']='error' in x
        http_rows.append(y)
    post,obj2=request('/p7b_host_probe','POST',{'name':'ont_find_gene'})
    consistent=isinstance(obj2,dict) and obj2.get('host_pid')==host_pid and post.get('http_status')==200 and all(x.get('host_pid')==host_pid for x in tool_rows if x.get('status')=='HOST_TOOL_RETURNED_REVIEW_REQUIRED')
    return {'status':'EMPTY_PROFILE_EXECUTION_CAPTURED_REVIEW_REQUIRED','host_pid_consistent':consistent,'http':http_rows,'tools':tool_rows,'http_response_count':sum(x['execution']=='HTTP_RESPONSE_REVIEW_REQUIRED' for x in http_rows),'tool_service_return_count':sum(x.get('status')=='HOST_TOOL_RETURNED_REVIEW_REQUIRED' for x in tool_rows),'full_host_parity':'NOT_TESTED','scientific_parity':'NOT_TESTED','browser_interaction':'NOT_TESTED','mcp_protocol':'NOT_TESTED','model_transfer':'NOT_TESTED','public_release':'BLOCKED'}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--url',required=True);p.add_argument('--out',required=True);p.add_argument('--confirm-isolated-empty-profile',action='store_true');a=p.parse_args()
    if not a.confirm_isolated_empty_profile:p.error('explicit isolated EMPTY profile confirmation required')
    result=run(a.url,os.environ.get('ONTBREED_P7B_TEST_SECRET',''))
    with Path(a.out).open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,ensure_ascii=False)
    print(result['status']);raise SystemExit(2)
