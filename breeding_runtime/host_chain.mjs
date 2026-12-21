import {readFile} from 'node:fs/promises';
import {trustedRouteProjection} from './route_projection.mjs';
import {chainQuery} from './chain_service.mjs';
import {networkData} from './legacy/host_integration.mjs';
// Mount behind the actual authenticated local Harness plugin boundary only.
export async function breedingData(body){
 if(!body||typeof body!=='object')return {status:'BLOCKED'};
 if(body.op==='route_projection')return trustedRouteProjection(body.params);
 if(body.op==='production')return networkData(body.params);
 return chainQuery(body.op,body.params||{});
}
export async function breedingHtml(res,legacy=false){
 const buf=await readFile(new URL(legacy?'./legacy/index.html':'./index.html',import.meta.url));
 let html=buf.toString('utf8');
 if(!legacy){
  const inject='<script>(function(){var b=document.createElement("button");b.id="ob-submit-agent";b.textContent="提交给 Harness Agent";b.style.cssText="position:fixed;right:16px;bottom:16px;z-index:9999;padding:8px 14px;border-radius:8px;border:1px solid #3a6ea5;background:#3a6ea5;color:#fff;font:13px system-ui;cursor:pointer";b.onclick=function(){var c=null;try{c=(typeof context==="function")?context():null}catch(e){c=null}parent.postMessage({source:"ontbreed-breeding",type:"submit-context",context:{page:"breeding_ui",url:location.href,context:c}},"*")};document.documentElement.appendChild(b)})()</script>';
  html=html.replace(/<\/html>\s*$/i,inject+'</html>');
 }
 res.statusCode=200;res.setHeader('Content-Type','text/html; charset=utf-8');res.setHeader('Cache-Control','no-store');res.end(html);
}
