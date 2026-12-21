    // Batch 4C1 isolated client candidate. No private evidence, DB, export, or Agent bridge.
    const P7B4C = Object.freeze(/*__P7B4C_DATA__*/);
    const P7B4C_BY_ID = new Map(P7B4C.routes.map(r => [r.id,r]));
    const P7B4C_BY_TITLE = new Map(P7B4C.routes.map(r => [r.title,r.id]));
    function p7b4cFrame(frame, ownLocation=window.location) {
      try {
        const win=frame && frame.contentWindow, d=frame && frame.contentDocument;
        if(!win || !d || win.location.protocol!==ownLocation.protocol || win.location.host!==ownLocation.host) return {status:'FRAME_ORIGIN_UNAVAILABLE'};
        const path=win.location.pathname;
        if(![API+'/breeding_ui',API+'/breeding_ui_decoupled',API+'/network_ui',API+'/network_ui_decoupled'].includes(path)) return {status:'FRAME_PATH_UNAVAILABLE'};
        // Read only the existing loader's boolean and UI navigation state, never #data or graph context.
        if(win.__p7rBlocked!==false) return {status:'HISTORICAL_VIEW_NOT_READY'};
        if(path===API+'/network_ui' || path===API+'/network_ui_decoupled') return {status:'TREE_READY_NO_NODE_MAPPING'};
        const nav=d.getElementById('routes'), groups=d.getElementById('groups');
        if(!nav || !groups || !nav.querySelector('button.route')) return {status:'MECHANISM_NAV_NOT_READY'};
        return {status:'MECHANISM_READY',doc:d,nav,groups};
      } catch { return {status:'FRAME_ACCESS_DENIED'}; }
    }
    function p7b4cActive(frame, ownLocation=window.location) {
      const f=p7b4cFrame(frame,ownLocation);
      if(f.status!=='MECHANISM_READY') return {status:f.status,id:null};
      const active=Array.from(f.nav.querySelectorAll('button.route.active'));
      const id=active.length===1 ? P7B4C_BY_TITLE.get(active[0].textContent.trim()) : null;
      if(!id) return {status:'NO_UNIQUE_ACTIVE_ROUTE',id:null};
      const head=f.doc.querySelector('#detail h2');
      return {status:head && head.textContent.trim()===P7B4C_BY_ID.get(id).title?'ROUTE_DETAIL_MATCH':'ACTIVE_ROUTE_ONLY',id};
    }
    function p7b4cSelect(frame,id,ownLocation=window.location) {
      if(!P7B4C_BY_ID.has(id)) return {status:'UNKNOWN_ROUTE',id:null};
      const f=p7b4cFrame(frame,ownLocation);
      if(f.status!=='MECHANISM_READY') return {status:f.status,id:null};
      const title=P7B4C_BY_ID.get(id).title;
      const find=()=>Array.from(f.nav.querySelectorAll('button.route')).filter(b=>b.textContent.trim()===title);
      let matches=find();
      if(!matches.length){
        const all=Array.from(f.groups.querySelectorAll('button')).filter(b=>b.textContent.trim()==='全部');
        if(all.length!==1) return {status:'ALL_GROUP_UNAVAILABLE',id:null};
        all[0].click();matches=find();
      }
      if(matches.length!==1)return {status:'ROUTE_BUTTON_NOT_UNIQUE',id:null};
      matches[0].click();
      const r=p7b4cActive(frame,ownLocation);
      return r.id===id && r.status==='ROUTE_DETAIL_MATCH'?r:{status:'ROUTE_SELECTION_NOT_CONFIRMED',id:null};
    }
    function P7B4CPreview() {
      const [rid,setRid]=useState('acid'),[kind,setKind]=useState('graph'),[tab,setTab]=useState('route'),[frameKey,setFrameKey]=useState(0);
      const [sync,setSync]=useState('FRAME_LOADING');
      const iframe=useRef(null),observer=useRef(null),desired=useRef(null),observed=useRef(null);
      const dispose=()=>{if(observer.current){observer.current.disconnect();observer.current=null;}};
      useEffect(()=>()=>dispose(),[]);
      function follow(){
        const x=p7b4cActive(iframe.current);
        if(x.id){setRid(x.id);observed.current=x.id;}else observed.current=null;
        setSync(x.status);
      }
      function selectRoute(id){
        setRid(id);desired.current=id;
        const f=p7b4cFrame(iframe.current);
        if(f.status!=='MECHANISM_READY'){setSync(f.status);return;}
        const x=p7b4cSelect(iframe.current,id);setSync(x.status);desired.current=null;
        if(x.id===id){observed.current=id;}else observed.current=null;
      }
      function ready(){
        dispose();
        const f=p7b4cFrame(iframe.current);
        if(f.status!=='MECHANISM_READY'){setSync(f.status);observed.current=null;return;}
        if(desired.current){const id=desired.current;const x=p7b4cSelect(iframe.current,id);setSync(x.status);desired.current=null;if(x.id===id){setRid(id);observed.current=id;}else observed.current=null;}
        else follow();
        // Listen only for UI changes in the pinned original navigation/detail header.
        observer.current=new MutationObserver(()=>{ if(desired.current){return;} follow(); });
        observer.current.observe(f.nav,{childList:true,subtree:true,attributes:true,attributeFilter:['class']});
        const detail=f.doc.getElementById('detail');if(detail)observer.current.observe(detail,{childList:true,subtree:true});
      }
      function changeKind(k){
        dispose();setKind(k);setFrameKey(v=>v+1);setSync('FRAME_LOADING');observed.current=null;
        desired.current=k==='graph'?rid:null;
      }
      const row=P7B4C_BY_ID.get(rid),t=P7B4C.totals;
      const labels={FRAME_LOADING:'历史页面加载中',ROUTE_DETAIL_MATCH:'已定位原机制路径及详情',ACTIVE_ROUTE_ONLY:'原机制路径已对应；当前详情可能是节点或关系',TREE_READY_NO_NODE_MAPPING:'分类树已加载；暂无节点级审核映射',NO_UNIQUE_ACTIVE_ROUTE:'原图未选中唯一科研路径',FRAME_ACCESS_DENIED:'宿主禁止读取内嵌导航；请在两侧手动选择同一路径',FRAME_ORIGIN_UNAVAILABLE:'内嵌来源未确认；请手动核对，不视为联动通过',FRAME_PATH_UNAVAILABLE:'当前内嵌页非允许知识视图',HISTORICAL_VIEW_NOT_READY:'历史知识视图未加载或受阻；报告快照不代表历史图恢复',MECHANISM_NAV_NOT_READY:'机制图导航尚未就绪',ROUTE_BUTTON_NOT_UNIQUE:'原路径按钮未唯一匹配',ALL_GROUP_UNAVAILABLE:'原图全部分组入口不可用',ROUTE_SELECTION_NOT_CONFIRMED:'未确认定位，不能宣称联动'};
      const metric=(a,b)=>h('div',{key:a,className:'obv2-slot',style:{minWidth:110}},h('div',{className:'obv2-muted obv2-xs'},a),h('strong',{style:{fontSize:20}},String(b)));
      const block=(title,body)=>h('section',{className:'obv2-card obv2-sec'},h('h3',{style:{margin:'0 0 8px'}},title),body);
      const btn=(name,fn,active=false)=>h('button',{className:'obv2-btn'+(active?' primary':''),onClick:fn,type:'button'},name);
      const stats=()=>h('div',{style:{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(110px,1fr))',gap:8}},metric('限定支持',row.supported),metric('未建立支持',row.unknown),metric('位置候选任务',row.position_supported),metric('来源注释子关系出现次数',row.annotation_children_occurrences),metric('语境待审',row.context_review_required),metric('非唯一注释',row.nonunique_annotations),metric('精确护照操作',row.passport_supported),metric('检查 / 细项',row.checks+' / '+row.requirements));
      const routeBody=h('div',null,h('label',{htmlFor:'p7b4c-route'},'科研路径（报告快照）'),h('select',{id:'p7b4c-route',className:'obv2-input',value:rid,onChange:e=>selectRoute(e.target.value)},P7B4C.routes.map(r=>h('option',{key:r.id,value:r.id},r.title))),
        h('div',{style:{display:'flex',gap:8,flexWrap:'wrap',marginTop:8}},btn('在原机制图定位',()=>{if(p7b4cFrame(iframe.current).status==='MECHANISM_READY')selectRoute(rid);else changeKind('graph');})),
        h('p',{id:'p7b4c-sync',role:'status',className:'obv2-note'},labels[sync]||'联动状态未确认'),
        h('h4',null,row.title),stats(),
        row.supported+row.unknown===0?h('p',{className:'obv2-note'},'该路径没有返回联动关系；不是阴性生物学结论。'):null,
        h('p',{className:'obv2-note'},'完整科研判断：UNKNOWN。有限来源记录支持 '+row.bounded_source_requirements+' 项要求；完整科学检查通过 0。位置支持只表示已存储坐标谓词及查询得到候选，不代表功能或因果。'),
        h('p',{className:'obv2-note'},'私有对象、原文、行号和叠加边未进入宿主。此处不绘制虚构的基因节点；使用本地审核索引查看实际证明链。'));
      const actions=h('div',null,h('p',{className:'obv2-note'},'14项独立Action的真实既往运行状态，不是当前路由专属结果，也不在此调用。'),P7B4C.actions.map(a=>h('details',{key:a.id,className:'obv2-card obv2-sec'},h('summary',null,a.id+' · '+a.judgment+' · 未决 '+a.unresolved),a.conditions.map(c=>h('div',{key:c.id,className:'obv2-trow'},c.id+'：'+c.state)))));
      const procs=h('div',null,h('p',{className:'obv2-note'},'只显示既往审核依赖前沿；步骤未执行、readiness UNKNOWN。'),P7B4C.procedures.map(p=>h('div',{key:p.id,className:'obv2-card obv2-sec'},h('strong',null,p.id+' · '+p.steps+' 步'),Object.entries(p.states).map(([k,v])=>h('div',{key:k,className:'obv2-trow'},k+'：'+v)))));
      return h('div',{id:'p7b4c-preview'},h('h2',null,'科研证据联动 · Batch 4C1 隔离预览'),h('div',{className:'obv2-note'},'已验收 Batch 4B 固定快照，不是实时查询。科学接受度 0；未挂载私有叠加图；禁止模型传输与发布。摘要 SHA256：'+P7B4C.summary_sha256),
        h('div',{style:{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(110px,1fr))',gap:8}},metric('关系复验',t.supported+t.unknown),metric('限定支持',t.supported),metric('语境待审',t.context_review_required),metric('非唯一注释',t.nonunique_annotations),metric('位置任务',t.position_supported)),
        h('div',{className:'obv2-segrow',style:{margin:'12px 0',flexWrap:'wrap'}},btn('路径证据',()=>setTab('route'),tab==='route'),btn('Action 状态',()=>setTab('actions'),tab==='actions'),btn('Procedure 前沿',()=>setTab('procs'),tab==='procs')),
        block(tab==='route'?'限定证据与实际缺口':tab==='actions'?'Action 独立执行记录':'Procedure 审核计划',tab==='route'?routeBody:tab==='actions'?actions:procs),
        h('div',{className:'obv2-card',style:{padding:8,marginTop:12}},h('div',{style:{display:'flex',gap:8,flexWrap:'wrap',marginBottom:8}},btn('原育种机制知识网络',()=>changeKind('graph'),kind==='graph'),btn('原知识分类树',()=>changeKind('tree'),kind==='tree')),
          h('iframe',{key:kind+':'+frameKey,ref:iframe,onLoad:ready,src:API+(kind==='graph'?'/breeding_ui':'/network_ui'),title:'原7R历史知识视图',sandbox:'allow-scripts allow-same-origin',style:{width:'100%',height:'76vh',border:0,background:'#fff',display:'block'}})));
    }
