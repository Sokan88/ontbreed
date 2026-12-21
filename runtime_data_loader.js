/* P7R: synchronous same-origin data contract. No implicit fallback, no fake graph. */
(function(){
  'use strict';
  const script=document.currentScript;
  window.__p7rBlocked=false;
  const data=document.getElementById('data'), passages=document.getElementById('passages');
  function read(url){
    const u=new URL(url,location.href);if(u.origin!==location.origin)throw Error('ORIGIN');
    const x=new XMLHttpRequest();x.open('GET',u.href,false);
    if(u.pathname.startsWith('/plugin/ontbreed-v2/p7r_'))x.setRequestHeader('X-OntBreeding-Recovery','local-view-v1');
    x.send(null);if(x.status!==200)throw Error('HTTP_'+x.status);
    const d=JSON.parse(x.responseText);if(d?.status==='BLOCKED'||d?.ok===false)throw Error('BUSINESS_BLOCKED');return d;
  }
  function banner(id,text){let b=document.createElement('div');b.id=id;b.textContent=text;b.style.cssText='padding:10px;background:#fff3d6;color:#693b00;border:1px solid #d6a75e;position:relative;z-index:9999';document.body.prepend(b);}
  try {
    const d=read(script.getAttribute('data-data'));
    const breeding=script.getAttribute('data-kind')==='graph';
    const fields=breeding?['nodes','links','sources','routes','stages','research_tables']:['nodes','links','sources','library','observations','tables','action_registry'];
    if(!d||!fields.every(k=>Array.isArray(d[k]))||!d.nodes.length||!d.links.length|| (breeding&&(!d.routes.length||!d.dossiers||!Object.keys(d.dossiers).length)))throw Error('SCHEMA');
    data.textContent=JSON.stringify(d);
  }catch(e){window.__p7rBlocked=true;if(data)data.textContent='{}';banner('p7r-data-error','知识图谱未加载：'+e.message+'。禁止将错误信封或空图谱当作恢复结果。');}
  if(passages){try{const p=read(script.getAttribute('data-passages'));if(!Array.isArray(p))throw Error('SCHEMA');passages.textContent=JSON.stringify(p);}catch(e){passages.textContent='[]';banner('p7r-passages-blocked','历史原文段落当前未获本地显示授权或不可用；题录仍可浏览。');}}
})();
