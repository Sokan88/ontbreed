// Local historical preservation view. Never a scientific release or model tool.
//
// Patch 7R-Fix — DSH desktop protocol compatibility.
// The real DSH Electron renderer runs under the privileged custom scheme
// `dsh-app://app`. For `/plugin/ontbreed-v2/*` DSH forwards the request to this
// Node host via `forwardWebRequest()`, which deletes `host`, `origin`, `cookie`
// and `sec-fetch-site` from the browser headers, rewrites Host to the loopback
// listener, forwards the Referer unchanged (`dsh-app://app/plugin/...`), and
// stamps the Host-issued authentication cookie.
//
// Therefore the http-only data checks (Sec-Fetch-Site: same-origin + an
// http://127.0.0.1 Referer) can never hold in the desktop renderer, and the
// Referer/Recovery header are forgeable by any local process. This build does
// NOT trust those headers as host identity. Instead it reuses DSH's trusted
// internal request authentication: `ctx.connection.requestRejection()` returns
// `undefined` only when the request carries a valid signed host/browser
// credential (a per-process secret minted via the launch-token handshake) and
// passes DSH's Host/Origin trust checks. The caller passes that decision in as
// `trustedHost`. Every hard invariant (loopback socket + loopback Host, no
// forwarding headers, acceptable Origin/Sec-Fetch-Site, GET only, wrong page
// path rejection) still applies, plus the exact asset SHA256 / local display
// authorization checks below. No authorization, export or redistribution rule
// is relaxed.
import { readFileSync, realpathSync, statSync } from 'node:fs';
import { join, dirname, isAbsolute, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
const here = dirname(fileURLToPath(import.meta.url));
const plugin = realpathSync(join(here, '..'));
const prefix = '/plugin/ontbreed-v2';
const PAGE_PATH = /^\/plugin\/ontbreed-v2\/(network_ui|network_ui_decoupled|breeding_ui|breeding_ui_decoupled)$/;
const pins = Object.freeze({
  tree: {file:'graph.json', bytes:3252313, sha:'a3db1bd4cdc1082ad259d1c254f6c74bbcfcc561743542ea44e2efb5e9986695', counts:{nodes:733,links:1522,sources:358,library:297,tables:33,observations:58}},
  graph: {file:'breeding_graph.json', bytes:1022379, sha:'1d6689da3947e10ee474b34e6ba8eb184c6a5acfb6d9118a572ebe4a5edd9d14', counts:{nodes:280,links:378,sources:48,routes:19,dossiers:19,research_tables:25,stages:8}},
  passages: {file:'passages.json', bytes:13470463, sha:'61afe67cd85b3502f7e1a777a99b2c39448a7b22c16f8558403580b7649f8ccd', counts:{}}
});
const hash = b => createHash('sha256').update(b).digest('hex');
const inside = (root,p) => {const r=relative(root,p);return r==='' || (!r.startsWith('..') && !isAbsolute(r));};
// Hard invariants always enforced. `data` enables the http-only data checks,
// which are skipped when the DSH desktop host already authenticated the request
// (trustedHost); the forgeable Referer/Recovery header then stop being identity.
function localDenials(req, data=false) {
  const h=req.headers||{}, reasons=[];
  if (!['127.0.0.1','::1','::ffff:127.0.0.1'].includes(req.socket?.remoteAddress)) reasons.push('SOCKET_NOT_LOOPBACK');
  if (!/^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?$/i.test(h.host||'')) reasons.push('HOST_NOT_LOOPBACK');
  if (h.forwarded || h['x-forwarded-for'] || h['x-forwarded-host']) reasons.push('FORWARDED_HEADER_PRESENT');
  if (h.origin && !['http://'+h.host,'https://'+h.host].includes(h.origin)) reasons.push('ORIGIN_MISMATCH');
  if (h['sec-fetch-site'] && !['same-origin','none'].includes(h['sec-fetch-site'])) reasons.push('FETCH_SITE_NOT_ALLOWED');
  if(data) {
    if(h['x-ontbreeding-recovery']!=='local-view-v1') reasons.push('RECOVERY_HEADER_MISSING_OR_INVALID');
    if(h['sec-fetch-site']!=='same-origin') reasons.push(h['sec-fetch-site']?'FETCH_SITE_NOT_SAME_ORIGIN':'FETCH_SITE_MISSING');
    if(!h.referer) reasons.push('REFERER_MISSING');
    else try {const u=new URL(h.referer);if(u.host!==h.host || !['http:','https:'].includes(u.protocol)) reasons.push('REFERER_ORIGIN_MISMATCH');else if(!PAGE_PATH.test(u.pathname)) reasons.push('REFERER_PATH_MISMATCH');} catch {reasons.push('REFERER_INVALID');}
  }
  return reasons;
}
function rights() {
  if(process.env.ONTBREED_P7R_LOCAL_VIEW!=='1') throw Error('LOCAL_VIEW_NOT_ENABLED');
  const root0=process.env.ONTBREED_P7R_ASSETS;
  if(!root0 || !isAbsolute(root0)) throw Error('LOCAL_ASSETS_NOT_CONFIGURED');
  const root=realpathSync(root0);
  if(inside(plugin,root) || inside(root,plugin)) throw Error('ASSETS_MUST_BE_OUTSIDE_PLUGIN');
  const file=join(root,'display_authorization.local.json');
  if(realpathSync(file)!==file || statSync(file).size>16384) throw Error('AUTHORIZATION_INVALID');
  const a=JSON.parse(readFileSync(file,'utf8'));
  if(a.schema!=='ontbreed.p7r.local-display/1' || a.local_display_only!==true || a.external_model_transfer!==false || a.redistribution!==false || a.approval_ref?.trim?.().length<1 || typeof a.approval_ref!=='string' || typeof a.approved_by!=='string' || !a.approved_by.trim()) throw Error('AUTHORIZATION_INVALID');
  return {root,a};
}
function load(kind, config=rights()) {
  const {root,a}=config, p=pins[kind];
  const grant=a.assets?.[kind];
  if(!grant || grant.local_display!==true || grant.sha256!==p.sha || typeof grant.basis!=='string' || !grant.basis.trim()) throw Error('DISPLAY_RIGHTS_NOT_ESTABLISHED');
  const path=join(root,p.file);
  if(realpathSync(path)!==path || statSync(path).size!==p.bytes) throw Error('ASSET_IDENTITY_MISMATCH');
  const raw=readFileSync(path);
  if(raw.length!==p.bytes || hash(raw)!==p.sha) throw Error('ASSET_IDENTITY_MISMATCH');
  const d=JSON.parse(raw.toString('utf8'));
  if(kind==='passages') {if(!Array.isArray(d)||d.length!==13094)throw Error('ASSET_SCHEMA_MISMATCH');}
  else for(const [k,n] of Object.entries(p.counts)) {const v=d[k];if(!v || (Array.isArray(v)?v.length:Object.keys(v).length)!==n)throw Error('ASSET_SCHEMA_MISMATCH');}
  return raw;
}
function response(res,status,body,type='application/json; charset=utf-8') {
  res.statusCode=status;res.setHeader('Content-Type',type);res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');res.setHeader('Cross-Origin-Resource-Policy','same-origin');res.setHeader('Referrer-Policy','same-origin');res.setHeader('X-OntBreeding-Recovery','HISTORICAL_LOCAL_VIEW_NOT_SCIENTIFIC_RELEASE');
  if(type.startsWith('text/html')) res.setHeader('Content-Security-Policy',"default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; font-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'; object-src 'none'");
  res.end(Buffer.isBuffer(body)||typeof body==='string'?body:JSON.stringify(body));
}
const safeReason=e=>/^[A-Z_]+$/.test(e?.message||'')?e.message:'ASSET_OR_AUTHORIZATION_UNAVAILABLE';
function blockedPage(res,reason,status=503) {return response(res,status,`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>OntBreeding 7R</title><h1>历史知识视图暂不可用</h1><p id="p7r-blocked">${reason}</p><p>需要本地资产哈希核验和逐资产显示授权。动态资源接口及原有科学门禁保持不变。未使用空图谱冒充恢复。</p></html>`,'text/html; charset=utf-8');}
export function serveP7R(req,res,path, trustedHost=false) {
  const pages={ '/network_ui':'tree','/network_ui_decoupled':'tree','/breeding_ui':'graph','/breeding_ui_decoupled':'graph' };
  const endpoints={'/p7r_tree':'tree','/p7r_graph':'graph','/p7r_passages':'passages'};
  const page=Object.hasOwn(pages,path), data=Object.hasOwn(endpoints,path);
  if(!page&&!data&&path!=='/p7r_status')return false;
  res.setHeader('X-OntBreeding-Gate-Revision','7R-wb-fix-4f1205d2');
  res.setHeader('X-OntBreeding-Compat', trustedHost ? 'dsh-desktop-host-v1' : 'http-same-origin');
  // trustedHost === true only when ctx.connection.requestRejection() accepted the
  // request's signed host credential. In that case the http-only data checks are
  // skipped (the desktop forwarder strips them), the loopback/forwarded/Origin
  // invariants still apply, and a data request whose (forwarded) Referer names a
  // wrong page path is still rejected.
  const strictData = data && !trustedHost;
  const denials=localDenials(req, strictData);
  if(req.method!=='GET')denials.unshift('METHOD_NOT_GET');
  if(data && trustedHost){
    // Cookie-authenticated desktop data request. The signed host cookie (verified by
    // ctx.connection.requestRejection → trustedHost) is the identity proof and is
    // unforgeable without this process's secret. The real renderer/forwarder emits
    // NO Referer, so a missing Referer is ALLOWED here — requiring it would reject
    // legitimate authenticated traffic. If a Referer IS present it must be the DSH
    // desktop scheme (dsh-app://app) or this listener's own http(s) authority,
    // naming a known page path; a foreign/wrong one is still rejected.
    const ref = req.headers && req.headers.referer;
    if(ref){
      try {
        const u=new URL(ref);
        const sameHttpHost = ['http:','https:'].includes(u.protocol) && u.host === ((req.headers && req.headers.host) || '');
        const dshDesktop = u.protocol === 'dsh-app:' && u.host === 'app';
        if(!sameHttpHost && !dshDesktop) denials.push('REFERER_ORIGIN_MISMATCH');
        else if(!PAGE_PATH.test(u.pathname)) denials.push('REFERER_PATH_MISMATCH');
      } catch { denials.push('REFERER_INVALID'); }
    }
  }
  if(denials.length){response(res,403,{status:'BLOCKED',reason:'LOCAL_BROWSER_ONLY',diagnostics:denials});return true;}
  if(path==='/p7r_status') {
    const assets={};for(const k of Object.keys(pins)){try{load(k);assets[k]='VERIFIED_LOCAL_DISPLAY';}catch(e){assets[k]=safeReason(e);}}
    response(res,200,{status:'HISTORICAL_LOCAL_VIEW',assets,exact_network_original:false,scientific_acceptance:false,external_model_transfer:false,dynamic_resources:'SEPARATE_EXISTING_ENDPOINTS'});return true;
  }
  try {
    const kind=page?pages[path]:endpoints[path];const raw=load(kind);
    if(data) response(res,200,raw);
    else {
      const html=readFileSync(kind==='tree'?join(here,'index_decoupled.html'):join(plugin,'breeding_runtime','index_decoupled.html'));
      response(res,200,html,'text/html; charset=utf-8');
    }
  }catch(e){const reason=safeReason(e);if(page)blockedPage(res,reason);else response(res,403,{status:'BLOCKED',reason});}
  return true;
}
