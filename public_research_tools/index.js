// Mount only in actual dedicated agent preset, never globally or in the formal profile.
import {publicSearchTool,TOOL} from '../workbench_runtime/p7b5b3_public.mjs';
export const inject=['tools'];
export function apply(ctx){
 const tools=ctx.tools||ctx.get?.('tools');
 if(typeof ctx.effect!=='function'||['register','restrict','guard'].some(k=>typeof tools?.[k]!=='function'))throw Error('PUBLIC_PRESET_NATIVE_SCOPE_REQUIRED');
 // Native scoped restrict throws if used globally. Never fall back to a weaker guard.
 const cleanup=[];
 const add=(dispose)=>{if(typeof dispose!=='function')throw Error('PUBLIC_PRESET_DISPOSER_REQUIRED');cleanup.push(dispose);};
 try{
  const restriction=tools.restrict({allow:[]});
  // Reported native contract does not specify a return; scope disposal remains mandatory.
  if(restriction!==undefined)add(restriction);
  add(tools.guard(exec=>exec?.name===TOOL?undefined:'PUBLIC_RESEARCH_PRESET_DENIES_TOOL'));
  add(tools.register(publicSearchTool()));
  ctx.effect(()=>()=>{for(const off of cleanup.splice(0).reverse()){try{off();}catch{}}});
 }catch(e){for(const off of cleanup.splice(0).reverse()){try{off();}catch{}}throw e;}
}
