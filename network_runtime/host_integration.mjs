import {createProductionBridge} from './production_bridge.mjs';
import {readFile} from 'node:fs/promises';
// Mount ONLY behind existing authenticated local Harness plugin boundary.
export async function networkData(body){
 if(!body || !['validate','query','neighbors'].includes(body.op))return {status:'BLOCKED',reason:'operation not allowed'};
 if(!process.env.ONTBREED_GRAPH_SNAPSHOT||!process.env.ONTBREED_GRAPH_BINDINGS)return {status:'BLOCKED',reason:'local snapshot/bindings not configured'};
 return createProductionBridge({python:process.env.ONTBREED_GRAPH_PYTHON||'python',snapshot:process.env.ONTBREED_GRAPH_SNAPSHOT,config:process.env.ONTBREED_GRAPH_BINDINGS}).execute(body.op,body.params||{});
}
export async function networkHtml(res){const html=await readFile(new URL('./index.html',import.meta.url));res.statusCode=200;res.setHeader('Content-Type','text/html; charset=utf-8');res.setHeader('Cache-Control','no-store');res.end(html);}
