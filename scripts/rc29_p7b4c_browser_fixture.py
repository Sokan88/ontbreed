#!/usr/bin/env python3
"""Real browser DOM fixture with pinned original mechanism HTML/JSON.
Not a DSH protocol, authentication, shell, or restart acceptance test.
No network server, no screenshots/graph data exported.
"""
import argparse,json,re,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from engine.p7b4c_workbench import load_projection
from engine.p7b3_linkage import GRAPH_PIN,read_pinned
HTML_PIN='48144550e81248c8f40589106346df338e319bdbac7200d5be37549d3cc27c26'

def run(summary,chromium):
    from playwright.sync_api import sync_playwright
    graph=ROOT/'breeding_runtime'/'breeding_graph.json';data=load_projection(summary,graph);g=read_pinned(graph,GRAPH_PIN,2*1024*1024)
    original=(ROOT/'breeding_runtime'/'index_decoupled.html').read_bytes()
    if hashlib.sha256(original).hexdigest()!=HTML_PIN:raise ValueError('historical page pin mismatch')
    # Inject exact pinned data solely in a browser fixture, not a runtime change or auth bypass.
    safe=json.dumps(g,ensure_ascii=True).replace('<','\\u003c')
    html=original.decode('utf-8');anchor='<script id="data" type="application/json">{}</script><script src="/plugin/ontbreed-v2/runtime_data_loader.js" data-kind="graph" data-data="/plugin/ontbreed-v2/p7r_graph"></script>'
    if html.count(anchor)!=1:raise ValueError('fixture anchor mismatch')
    html=html.replace(anchor,'<script id="data" type="application/json">'+safe+'</script><script>window.__p7rBlocked=false;</script>')
    template=(ROOT/'workbench_runtime'/'p7b4c_panel.template.js').read_text(encoding='utf-8').split('    function P7B4CPreview() {',1)[0]
    js="const API='/plugin/ontbreed-v2';\n"+template.replace('/*__P7B4C_DATA__*/',json.dumps(data,ensure_ascii=True))
    with sync_playwright() as p:
        args={'headless':True,'args':['--no-sandbox']} if sys.platform.startswith('linux') else {'headless':True}
        if chromium:args['executable_path']=chromium
        b=p.chromium.launch(**args)
        try:
            page=b.new_page(viewport={'width':1600,'height':1000});page.route('**/*',lambda r:r.abort());errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.set_content('<iframe id="fixture" sandbox="allow-scripts allow-same-origin" style="width:100%;height:900px"></iframe>')
            page.evaluate('(html)=>document.getElementById("fixture").srcdoc=html',html)
            page.frame_locator('#fixture').locator('#routes button.route.active').wait_for(timeout=30000)
            page.add_script_tag(content=js)
            result=page.evaluate('''() => {
                const actual=document.getElementById('fixture');
                const loc={protocol:'dsh-app:',host:'app',pathname:API+'/breeding_ui'};
                const own={protocol:'dsh-app:',host:'app'};
                const facade={contentWindow:{location:loc,__p7rBlocked:actual.contentWindow.__p7rBlocked},contentDocument:actual.contentDocument};
                const selected=[];
                for(const route of P7B4C.routes){
                  const x=p7b4cSelect(facade,route.id,own);
                  const head=actual.contentDocument.querySelector('#detail h2');
                  selected.push({id:route.id,pass:x.id===route.id&&x.status==='ROUTE_DETAIL_MATCH'&&head.textContent.trim()===route.title});
                }
                // Check reverse observation on an actual nav click.
                Array.from(actual.contentDocument.querySelectorAll('#groups button')).find(b=>b.textContent.trim()==='全部').click();
                const inactive=p7b4cActive(facade,own);
                const acid=P7B4C_BY_ID.get('acid');Array.from(actual.contentDocument.querySelectorAll('#routes button.route')).find(b=>b.textContent.trim()===acid.title).click();
                const reverse=p7b4cActive(facade,own);
                const blocked={...facade,contentWindow:{...facade.contentWindow,__p7rBlocked:true}};
                const wrong={...facade,contentWindow:{...facade.contentWindow,location:{...loc,host:'evil'}}};
                const tree={...facade,contentWindow:{...facade.contentWindow,location:{...loc,pathname:API+'/network_ui'}}};
                return {selected,reverse:reverse.id==='acid'&&reverse.status==='ROUTE_DETAIL_MATCH',inactive:inactive.status==='NO_UNIQUE_ACTIVE_ROUTE',blocked:p7b4cSelect(blocked,'acid',own).status==='HISTORICAL_VIEW_NOT_READY',wrong_origin:p7b4cSelect(wrong,'acid',own).status==='FRAME_ORIGIN_UNAVAILABLE',tree_unmapped:p7b4cSelect(tree,'acid',own).status==='TREE_READY_NO_NODE_MAPPING',wrong_route:p7b4cSelect(facade,'not-registered',own).status==='UNKNOWN_ROUTE'};
            }''')
            summary_result={'scope':'PINNED_ORIGINAL_DOM_IN_SRCDOC_WITH_LOCATION_FACADE_NOT_DSH','route_clicks_passed':sum(x['pass'] for x in result['selected']),'route_clicks_total':19,'checks':{k:v for k,v in result.items() if k!='selected'},'page_error_count':len(errors),'real_dsh_workbench':'NOT_TESTED','real_authentication':'NOT_TESTED','full_process_restart':'NOT_TESTED'}
            if summary_result['route_clicks_passed']!=19 or not all(summary_result['checks'].values()) or errors:raise RuntimeError('fixture checks failed: '+json.dumps(summary_result))
            return summary_result
        finally:b.close()
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--summary',required=True);a.add_argument('--chromium');x=a.parse_args();print(json.dumps(run(x.summary,x.chromium),ensure_ascii=False,indent=2))
