import json, pathlib, collections
P=pathlib.Path(__file__).parent
old=json.loads((P/'legacy/graph.json').read_text()); ON={n['id']:n for n in old['nodes']}; OE={e['id']:e for e in old['links']}; nodes={}; edges={}; routes=[]; sources={s['id']:s for s in old['sources']}
# New links are explicit research navigation, not scientific claims, unless individually sourced.
def node(id,label,stage,description,**kw):
 if id not in nodes:nodes[id]={'id':id,'label':label,'stage':stage,'description':description,'type':kw.pop('type','ResearchQuestion'),'actions':kw.pop('actions',['evidence','export','gaps']),**kw}
 return id
def oldnode(id,stage):
 if id not in nodes:nodes[id]={**ON[id],'stage':stage,'legacy_id':id}
 return id
def link(id,a,b,p,kind='workflow',**kw):
 edges[id]={'id':id,'source':a,'target':b,'predicate':p,'kind':kind,'statement':kw.pop('statement',p),'limitations':kw.pop('limitations','研究路径或操作关联，不表示科学因果。'),'automatic_inference':False,'authoritative_release':False,**kw};return id
def inherit(id):
 e=OE[id]; oldnode(e['source'],5);oldnode(e['target'],3);edges[id]={**e,'inherited':True,'automatic_inference':False,'authoritative_release':False};return id
def route(id,title,group,trait,goal,studies,application,gaps,extra=()):
 # one route is a graph, not a list of inferred claims
 g=node('goal:'+group,group+'育种',0,'育种目标入口；不同作物与材料必须分别评价。',type='BreedingObjective')
 t=node('trait:'+trait,trait,2,'研究目标性状；测量方法、材料与实验范围按来源区分。',type='TraitTopic')
 q=node('question:'+id,goal,1,'待解决的育种科研问题，不是已经执行的育种事件。')
 a=node('action:'+id,application,7,'执行证据汇总与育种适用性缺口检查；不自动推荐亲本或标记。',type='Action',actions=['evaluate','evidence','export','gaps'])
 es=[link(id+':g',g,q,'提出育种问题'),link(id+':t',q,t,'明确评价对象'),link(id+':a',t,a,'用于评价（待核）')]
 for i,(eid,ss,ts) in enumerate(studies):
  e=OE[eid];inherit(eid);nodes[e['source']]['stage']=ss;nodes[e['target']]['stage']=ts
  es += [eid,link(id+':s'+str(i),t,e['source'],'查阅相关研究'),link(id+':o'+str(i),e['target'],a,'检查育种适用性')]
 for eid in extra:es.append(inherit(eid))
 ns=sorted({edges[e][k] for e in es for k in ('source','target')});routes.append({'id':id,'title':title,'group':group,'nodes':ns,'links':es,'gaps':gaps,'application':application,'status':'RESEARCH_ROUTE_NOT_CAUSAL_PROOF'})
route('acid','苹果酸度：遗传基础与Ma1剪接','品质','果实酸度','酸度适宜材料如何评价？',[('E0158',5,4),('E0160',5,4),('E0162',5,4),('E0164',5,4),('E0166',5,4),('E0168',5,4)],'评价酸度标记与材料',['本地材料的基因型与TA匹配待核','标记在目标群体的选择效用未验证','苹果酸、TA、pH不可等同'])
route('firm','苹果硬度：PG1与果实软化','品质','果实硬度','如何评价后熟硬度？',[('E0171',5,3),('E0173',5,5),('E0252',6,5),('E0276',3,5)],'评价硬度选择依据',['未证明这些实验具有相同材料身份','启动子活性不能代替后代选择效用'])
route('sugar','苹果糖：山梨醇运输与代谢','品质','糖组成','糖组分如何形成？',[('E0198',5,4),('E0200',5,4),('E0202',5,5),('E0273',5,5)],'评价糖组分测量与选择',['糖组分不等于SSC','缺少目标群体遗传效应'])
route('color','果皮着色：苹果与李独立证据','品质','果皮着色','如何研究着色差异？',[('E0148',4,3),('E0150',4,4),('E0186',5,4),('E0214',3,4),('E0285',6,2)],'评价着色与测量',['苹果、李、草莓不能合并为同一机制','酶活相关性不是因果'])
route('nutrition','苹果营养处理与品质','品质','果实酸度','环境与营养是否影响品质？',[('E0205',3,2),('E0208',3,4),('E0211',3,3)],'检查营养试验适用范围',['栽培处理不是可遗传效应','不同研究处理不得合并'])
route('aroma','桃香气：PpAAT1与γ-癸内酯','品质','果实香气','香气材料与分子机制如何连接？',[('E0288',5,4),('NET0174',1,4),('NET0175',5,5),('NET0176',5,4)],'评价香气研究线索',['论文材料未与种质登录号对齐','一种挥发物不能代表全部香气'])
route('pear','梨石细胞：木质化调控','品质','石细胞','如何评价石细胞形成？',[('E0297',5,4)],'评价石细胞与品质指标',['缺少育种群体效用和实际材料观测连接'])
route('scab','苹果黑星病：抗性来源与功能','抗病','黑星病抗性','怎样评价抗性导入？',[('E0184',5,3)],'检查抗性导入与标记效用',['目标病原分离物及抗性持久性待核','不自动推荐杂交组合'])
route('fire','苹果火疫病：抗性基因与材料','抗病','火疫病抗性','怎样评价抗性来源？',[('E0270',5,3),('E0243',5,5),('E0246',3,2)],'检查火疫病抗性证据',['异源烟草实验不是苹果验证','根系相关性不是抗性因果'])
route('cold','苹果低温与干旱：生理响应','抗逆','胁迫耐受','如何选择胁迫评价指标？',[('E0153',5,3),('E0155',5,3)],'核查胁迫适用域',['4°C等处理不能外推为抗冻','不能等同需冷量'])
route('dormancy','桃需冷量：PpDAM6原生与异源实验','物候','需冷量','如何研究休眠解除？',[('NET0157',6,5),('NET0158',5,5),('NET0159',5,5),('NET0160',5,3),('NET0161',5,3),('E0217',5,3),('E0219',5,3)],'评价物候适应性证据',['桃与苹果实验必须分别解释','需冷量不是抗冻性','不同基因不合并'])
route('root','苹果砧木矮化：群体与分子研究','树体','砧木矮化','怎样评价砧木与接穗组合？',[('E0258',1,6),('E0222',6,2),('E0225',5,3),('E0228',5,5),('E0261',1,6)],'检查砧穗适配和选择依据',['Dw1与MdARF3不自动等同','梨共线性不等于苹果因果','目标砧穗组合待验证'])
route('crack','裂果：水分过程与处理','品质','裂果','如何评价裂果风险？',[('E0267',3,3),('E0240',3,2)],'检查裂果评价条件',['甜樱桃离体实验不可直接解释苹果处理效应'])
route('fertility','自交不亲和：花粉与分子研究','繁殖','自交不亲和','如何检查亲本授粉适用性？',[('E0176',5,5),('E0182',3,5),('E0279',5,5),('E0294',6,5)],'检查亲本兼容性资料',['无具体亲本S基因型不能判定组合','不同物种机制不得直接合并'])
route('seedless','葡萄无籽性遗传研究','繁殖','无籽性','怎样研究种子败育？',[('E0282',6,3)],'评价无籽性选择证据',['目标群体验证及其他无籽机制待核'])
route('size','苹果果形：REFPOP遗传定位','品质','果实大小与形状','如何识别候选遗传区间？',[('E0231',1,6),('E0234',6,5)],'检查候选位点与选择效用',['候选不等于功能验证'])
# Add independently checked 2020 Ma1 study, explicit source-scoped nodes and edges.
sources['PMC6997694']={'id':'PMC6997694','title':'Apple ALMT9 Requires a Conserved C-Terminal Domain for Malate Transport Underlying Fruit Acidity','url':'https://pmc.ncbi.nlm.nih.gov/articles/PMC6997694/','doi':'10.1104/pp.19.01300','kind':'primary_study'}
for id,l,s,d in [('ma:panel','186份Malus材料（17物种）',1,'2020论文的基因型与表型材料集合；不等于本地种质登录表。'),('ma:variant','Ma1 / ma1截短等位型',6,'研究所述C端截短；未映射本地基因ID。'),('ma:transport','液泡膜苹果酸运输活性',5,'原研究功能分析；不等于整个果实酸度。'),('ma:accum','液泡苹果酸积累',4,'果实酸度的重要生化基础。'),('ma:phenotype','研究材料酸度差异',2,'研究群体报告的基因型与酸度关系。'),('ma:marker','CAPS1455（论文标记）',6,'原研究用于186材料基因分型；不自动推广。')]:node(id,l,s,d,type='StudyScopedObject',source_id='PMC6997694')
new=[('panel','ma:panel','ma:variant','报告基因分型','186份材料按Ma1/ma1分型。','摘要；Results及Supplemental Table S1'),('marker','ma:marker','ma:panel','用于材料分型','论文以CAPS1455对186份材料分型。','Results；Supplemental Table S1'),('transport','ma:variant','ma:transport','报告转运功能差异','论文支持C端截短降低苹果酸转运活性。','摘要；功能分析'),('accum','ma:transport','ma:accum','研究支持转运与积累关系','Ma1参与液泡苹果酸运输与积累。','摘要及研究结论'),('phen','ma:variant','ma:phenotype','报告遗传关联','截短型与较低果实酸度相关；研究结合遗传及功能证据。','摘要；基因型与表型分析'),('acid','ma:accum','ma:phenotype','研究解释酸度基础','液泡苹果酸积累是苹果酸度的重要基础。','摘要')]
r=routes[0]
for k,a,b,p,s,l in new:r['links'].append(link('ma:'+k,a,b,p,'study',source_id='PMC6997694',statement=s,locator=l,scope='原研究Malus材料及功能实验；各实验条件见原文',limitations='不外推到其他物种、全部酸度指标或目标育种群体；不自动组合推导。',review_status='PRIMARY_SOURCE_TEXT_CHECKED_OWNER_PENDING'))
for k,a,b,p in [('entry','question:acid','ma:panel','调查遗传材料'),('back','ma:phenotype','action:acid','检查选择效用'),('compare','ma:variant','OB-R3-00767:s','对照后续剪接研究（非身份映射）')]:r['links'].append(link('ma:workflow:'+k,a,b,p))
r['nodes']=sorted({edges[e][k] for e in r['links'] for k in ('source','target')})
# Actual breeding event and measured material routes; do not link to unrelated molecular studies.
route('chandler','草莓Chandler：杂交育成与实测性状','繁殖','糖组成','从真实育成记录到后代评价如何追踪？',[('NET0165',1,1),('NET0166',1,1),('NET0167',1,1),('NET0168',1,1),('NET0169',1,2)],'检查育成记录与性状资料',['亲本名称尚未解析为独立登录号','SSC观测不等于糖组成测定','没有连接到该材料的分子机制证据'])
route('peachdata','桃Red Haven：种质与品质观测','品质','果实酸度','真实种质是否具备品质评价数据？',[('NET0045',1,2),('NET0048',1,2),('NET0051',1,2),('NET0054',1,2),('NET0057',1,2),('NET0060',1,2)],'核查同试验材料与变量',['数据库原值单位须核实','未连接该材料的基因型及机制','单次试验不代表稳定遗传表现'])
# Restore original evidence category for inherited database records.
# All original edges retain their own category; new workflow links never count as facts.
# Attach evidence sources to all selected routes as metadata, not artificial hub edges.
for r in routes:r['source_ids']=sorted({edges[e].get('source_id') for e in r['links'] if edges[e].get('source_id')});r['nodes']=sorted(set(r['nodes']))
# Source scope: only route-used sources in main view; legacy preserves all.
data={'schema_version':'2.0','release':'research-reference-owner-pending','stages':['育种目标','材料与方法 / 研究问题','表型与评价','生理与处理','生化与细胞','分子与功能','遗传与基因组','育种应用 Action'],'nodes':list(nodes.values()),'links':list(edges.values()),'routes':routes,'sources':[sources[x] for x in sorted({s for r in routes for s in r['source_ids']}) if x in sources],'policy':{'automatic_inference':False,'authoritative_release':False,'workflow_is_fact':False,'route_is_proof':False}}
assert all(e['source'] in nodes and e['target'] in nodes for e in edges.values());assert all(e.get('source_id') in sources for e in edges.values() if e['kind']=='study')
(P/'breeding_graph.json').write_text(json.dumps(data,ensure_ascii=False,indent=2));print(len(nodes),len(edges),len(routes),collections.Counter(e['kind'] for e in edges.values()))
# Enrich selected route with explicit study relationships from independently retrieved primary study.
# Source 2004 primary paper and 2024 genome paper; no identity join with production data.
sources['PMC10755186']={'id':'PMC10755186','title':'Chromosome-level phased genome assembly of “Antonovka” identified candidate apple scab-resistance genes highly homologous to HcrVf2 and HcrVf1 on linkage group 1','url':'https://pmc.ncbi.nlm.nih.gov/articles/PMC10755186/','kind':'primary_study'}
r=next(r for r in routes if r['id']=='scab')
for id,l,s,d in [('scab:donor','Malus floribunda 821',1,'原研究讨论的Vf抗性来源。未绑定本地登录号。'),('scab:locus','Vf / Rvi6抗性位点',6,'苹果黑星病抗性位点。'),('scab:gene','HcrVf2',5,'原研究候选基因及转基因功能研究对象。'),('scab:marker','CH-Vf1（159 bp等位型）',6,'2024论文讨论的Rvi6辅助选择标记；原标记研究尚需复核。')]:node(id,l,s,d,type='StudyScopedObject')
for k,a,b,p,src,st,loc in [('donor','scab:donor','scab:locus','抗性来源','PMC10755186','论文背景指出Rvi6来源于M. floribunda 821。','Introduction'),('gene','scab:locus','scab:gene','位点含有候选基因','PMC10755186','论文背景描述Rvi6含HcrVf1–4；HcrVf2有功能研究支持。','Introduction'),('exp','scab:gene','PMC321776:s','转基因实验输入','PMC321776','原研究将HcrVf2导入感病苹果。','Abstract'),('marker','scab:marker','scab:locus','文献报告标记用途','PMC10755186','该研究援引既往研究报告CH-Vf1的159 bp等位型用于Rvi6后代选择。','Introduction / prior work')]:
 r['links'].append(link('scab:src:'+k,a,b,p,'study',source_id=src,statement=st,locator=loc,scope='原论文所述苹果材料、位点及实验背景',limitations='不得推断所有菌株或所有材料抗性；标记背景信息须追溯原验证论文。',review_status='SOURCE_TEXT_CHECKED_OWNER_PENDING'))
for k,a,b,p in [('donor','question:scab','scab:donor','调查抗性材料'),('marker','scab:marker','action:scab','检查标记效用')]:r['links'].append(link('scab:workflow:'+k,a,b,p))
r['nodes']=sorted({edges[e][k] for e in r['links'] for k in ('source','target')})
# Rebuild final output after enrichments; assign source ids to each route.
for r in routes:r['source_ids']=sorted({edges[e].get('source_id') for e in r['links'] if edges[e].get('source_id')})
data.update(nodes=list(nodes.values()),links=list(edges.values()),routes=routes,sources=[sources[x] for x in sorted({s for r in routes for s in r['source_ids']}) if x in sources]);(P/'breeding_graph.json').write_text(json.dumps(data,ensure_ascii=False,indent=2));print('final',len(nodes),len(edges),len(routes))
# Additional evidence-grounded multiscale connections, checked against retrieved primary-paper text.
def extend(rid, additions, relationships, workflow=()):
 r=next(r for r in routes if r['id']==rid)
 for i,l,stage,d,src in additions:node(i,l,stage,d,type='StudyScopedObject',source_id=src)
 for i,a,b,p,src,st,loc,scope,limit in relationships:r['links'].append(link(i,a,b,p,'study',source_id=src,statement=st,locator=loc,scope=scope,limitations=limit,review_status='PRIMARY_SOURCE_TEXT_CHECKED_OWNER_PENDING'))
 for i,a,b,p in workflow:r['links'].append(link(i,a,b,p))
 r['nodes']=sorted({edges[e][k] for e in r['links'] for k in ('source','target')})
L='原文研究条件内；不能直接推出育种选择效用或跨物种机制。'
extend('aroma', [('aroma:enzyme','PpAAT1酶催化活性',5,'原文体外及异源功能实验。','PMC7140946'),('aroma:substrate','4-羟基癸酰-CoA',4,'该研究使用的催化底物。','PMC7140946'),('aroma:product','γ-癸内酯',4,'桃香气相关挥发物，不代表全部香气。','PMC7140946')],[('aroma:biochem1','gene:paper:PMC7140946:PpAAT1','aroma:enzyme','报告蛋白催化功能','PMC7140946','高香气材料来源PpAAT1在研究的功能实验中催化效率较高。','Abstract','体外纯化蛋白及异源表达实验',L),('aroma:biochem2','aroma:substrate','aroma:product','PpAAT1催化转化','PMC7140946','研究报告PpAAT1催化4-羟基癸酰-CoA转化为γ-癸内酯。','Abstract','体外酶活及异源功能分析',L),('aroma:biochem3','aroma:enzyme','aroma:product','报告催化产物','PMC7140946','研究以γ-癸内酯生成为功能指标。','Abstract','原研究功能试验',L)],[('aroma:back','aroma:product','action:aroma','检查香气评价价值')])
extend('firm',[('firm:pectin','果胶分子量分布',4,'原研究在PG1抑制果实中讨论果胶变化。','PMC3509026'),('firm:adhesion','中胶层完整性及细胞黏附',4,'原作者提出的解释；不是独立证明的中介因果。','PMC3509026')],[('firm:biochem','OB-R3-04198:s','firm:pectin','报告果胶性质变化','PMC3509026','PG1抑制研究报告果胶性质变化，并讨论其与硬度的关系。','Discussion','Royal Gala PG1抑制果实',L),('firm:interpret','firm:pectin','firm:adhesion','作者提出机制解释','PMC3509026','作者提出中胶层完整性可能解释果胶分子量分布与硬度的关系。','Discussion','作者解释；非独立中介验证','不能作为已证明的中介因果链。')],[('firm:review','firm:adhesion','OB-R3-04198:o','比较机制解释与硬度实测')])
extend('root',[('root:expression','M9根中MdARF3表达较低',5,'与旺长Malus micromalus砧木比较。','PMC11069427'),('root:lateral','侧根伸长',3,'该研究的根系发育过程。','PMC11069427')],[('root:reg1','add:10:s','root:expression','报告启动子变异与表达关系','PMC11069427','论文报告M9启动子WUSATAg元件缺失与根中MdARF3较低表达有关。','Abstract / Results','M9与M. micromalus根系',L),('root:reg2','add:12:s','root:expression','报告调控机制','PMC11069427','论文报告MdWOX4-1可促进MdARF3表达，而M9缺失的启动子元件限制该调控。','Results / Discussion','原研究启动子与转基因实验',L),('root:reg3','add:11:s','root:lateral','报告根生长功能研究','PMC11069427','原研究报告ARF3在侧根伸长和植株矮化中的作用。','Abstract / Results','原生与异源功能试验必须分别理解',L)],[('root:check','root:lateral','action:root','核查实际砧穗选择效用')])
extend('pear',[('pear:candidate','PbrMADS1候选基因',6,'石细胞性状GWAS提出的候选。','PMC12782895'),('pear:expression','早期果实石细胞表达',5,'论文报告PbrMADS1的表达特征。','PMC12782895')],[('pear:gwas','pear:candidate','pear:expression','报告候选与表达证据','PMC12782895','该研究从石细胞性状GWAS发现PbrMADS1候选，并报告其早期果实石细胞表达。','Abstract','梨果实原研究',L),('pear:complex','pear:candidate','ext:14:s','报告蛋白互作研究','PMC12782895','论文报告PbrMADS1与PbrMYB169互作，参与石细胞木质化调控。','Abstract','梨原研究；近缘物种不可直接外推',L)],[('pear:start','question:pear','pear:candidate','研究遗传候选'),('pear:check','pear:expression','action:pear','检查表达与育种评价关系')])
# Correct SSC taxonomy: the Chandler observed variable is not sugar composition.
r=next(r for r in routes if r['id']=='chandler');newid=node('trait:草莓可溶性固形物','草莓可溶性固形物',2,'原登记折光观测变量；不等于糖组分。',type='TraitTopic')
for eid in r['links']:
 for k in ('source','target'):
  if edges[eid][k]=='trait:糖组成':edges[eid][k]=newid
r['nodes']=sorted({edges[e][k] for e in r['links'] for k in ('source','target')})
# Deduplicate repeated workflow edges without merging scientific evidence.
seen={}; remap={}
for eid,e in list(edges.items()):
 if e['kind']!='workflow':continue
 key=(e['source'],e['target'],e['predicate'])
 if key in seen:remap[eid]=seen[key];del edges[eid]
 else:seen[key]=eid
for r in routes:
 r['links']=list(dict.fromkeys(remap.get(e,e) for e in r['links']));r['nodes']=sorted({edges[e][k] for e in r['links'] for k in ('source','target')});r['source_ids']=sorted({edges[e].get('source_id') for e in r['links'] if edges[e].get('source_id')})
data.update(nodes=list(nodes.values()),links=list(edges.values()),routes=routes,sources=[sources[x] for x in sorted({s for r in routes for s in r['source_ids']}) if x in sources]);(P/'breeding_graph.json').write_text(json.dumps(data,ensure_ascii=False,indent=2));print('final enhanced',len(nodes),len(edges),len(routes))
# Actual breeding practice, as opposed to an abstract method directory.
sources['PMC12405375']={'id':'PMC12405375','title':'Low input fast-track (LIFT): an approach for fast introgression and stacking of (R-)genes into advanced apple selections','url':'https://pmc.ncbi.nlm.nih.gov/articles/PMC12405375/','kind':'primary_study'}
sources['PMC5830435']={'id':'PMC5830435','title':'An integrated approach for increasing breeding efficiency in apple and peach in Europe','url':'https://pmc.ncbi.nlm.nih.gov/articles/PMC5830435/','kind':'project_research_report'}
sources['SCAB2019']={'id':'SCAB2019','title':'New North American Isolates of Venturia inaequalis Can Overcome Apple Scab Resistance of Malus floribunda 821','url':'https://doi.org/10.1094/PDIS-10-19-2082-RE','kind':'primary_study'}
extend('scab',[('scab:pri','PRI抗病育种项目',1,'利用野生抗性资源经多代杂交和选择的实际育种项目。','PMC12405375'),('scab:prima','Prima（育成品种）',1,'Rvi6抗性育种的实际品种案例；不绑定本地同名登录号。','PMC12405375'),('scab:break','2019年Geneva果园黑星病观察',3,'研究报告部分携带抗性来源的材料出现病害症状。','SCAB2019')],[('scab:pri:donor','scab:donor','scab:pri','实际抗性资源利用','PMC12405375','文献回顾PRI项目利用M. floribunda 821的抗性来源。','Introduction','历史育种记录，二手叙述','不是当前材料抗性保证。'),('scab:pri:product','scab:pri','scab:prima','育种项目产出','PMC12405375','Prima为该抗病育种合作项目的品种成果。','Introduction','历史育种记录','不从历史记录推定当前抗性。'),('scab:pri:locus','scab:prima','scab:locus','报告携带Rvi6','PMC12405375','文献记录Prima携带来自M. floribunda 821的Rvi6。','Introduction','历史品种与抗性位点关系','不自动绑定本地种质或基因型。'),('scab:break:donor','scab:donor','scab:break','报告田间抗性突破','SCAB2019','论文报告Geneva果园M. floribunda 821材料出现严重黑星病症状。','Abstract / results','2019年研究果园及当地病原','不推断所有分离物均能突破抗性。')],[('scab:durability','scab:break','action:scab','重新检查抗性持久性')])
extend('fire',[('fire:lift','LIFT抗性导入研究',1,'低投入加速世代育种的真实研究。','PMC12405375'),('fire:parents','Evereste与Idared×MR5的F1选择系',1,'该研究实际起始抗性供体，三个F1选择系的来源见Methods。','PMC12405375'),('fire:advanced','携带Fb_E或FB_MR5的高级选择系',1,'论文报告获得抗性导入高级选择系。','PMC12405375'),('fire:phenotyping','跨世代火疫病抗性与单果重评价',2,'论文记录同时监测抗病和果实质量相关性状。','PMC12405375')],[('fire:lift:input','fire:parents','fire:lift','实际供体材料','PMC12405375','研究以Evereste及Idared×MR5来源F1选择系启动抗性导入。','Materials and methods','原研究起始亲本','不能自动认定本地同名材料。'),('fire:lift:output','fire:lift','fire:advanced','报告抗性导入结果','PMC12405375','研究报告得到携带所述抗性基因的高级选择系。','Introduction / study description','原LIFT研究','非商业品种发布或普适成功率。'),('fire:lift:obs','fire:lift','fire:phenotyping','育种评价实践','PMC12405375','研究跨世代监测抗病性与单果重。','Introduction / Methods','原LIFT研究','未由此推断分子机制或所有品质。')],[('fire:lift:entry','question:fire','fire:parents','调查真实抗性导入实例'),('fire:lift:review','fire:advanced','action:fire','评价育种适用性')])
# A cross-trait breeding application route shares existing trait and locus objects; explicit workflow edges are never treated as identity.
g=node('goal:综合','多目标育种',0,'抗性、品质与树体性状综合评价。',type='BreedingObjective');q=node('question:mab','如何在实际育种群体使用DNA标记？',1,'研究育种实践及标记有效性。');a=node('action:mab','核查多性状标记辅助选择证据',7,'实际返回来源、研究对象和未满足条件，不自动筛选用户材料。',type='Action',actions=['evaluate','export','gaps']);
for i,l,st,d in [('mab:apple','FruitBreedomics苹果试点',1,'苹果试点的标记辅助育种程序。'),('mab:peach','FruitBreedomics桃试点',1,'桃标记与育种流程验证。'),('mab:seedlings','苹果试点：逾5000株中识别89株',2,'项目报告的选择结果，不是所有株已验证最终果实品质。'),('mab:peachD','桃低酸D位点SNP标记',6,'项目报告的桃SNP标记，未提供具体本地标记映射。')]:node(i,l,st,d,type='StudyScopedObject',source_id='PMC5830435')
ls=[link('mab:g',g,q,'研究育种策略'),link('mab:apple:query',q,'mab:apple','查阅实际育种试点'),link('mab:peach:query',q,'mab:peach','查阅实际育种试点')]
for k,x,y,pr,st in [('apple','mab:apple','mab:seedlings','报告筛选实践','项目报告在超过5000株苹果实生苗中识别89株具有聚合抗性及生长、潜在品质指标的材料。'),('peach','mab:peach','mab:peachD','报告标记开发','项目报告桃低酸D位点相关SNP标记。')]:ls.append(link('mab:source:'+k,x,y,pr,'study',source_id='PMC5830435',statement=st,scope='FruitBreedomics项目报告；不同试点不合并',locator='Implementation of molecular markers in breeding programs / Molecular assisted breeding',limitations='潜在品质不是最终实测品种品质；未验证用户目标群体；不把桃D位点等同于苹果Ma1。',review_status='SOURCE_TEXT_CHECKED_OWNER_PENDING'))
for k,x,y,p in [('firm','mab:seedlings','trait:果实硬度','进一步研究硬度评价'),('scab','mab:seedlings','trait:黑星病抗性','进一步研究抗性证据'),('acid','mab:peachD','trait:果实酸度','进一步核查低酸性状定义'),('check','mab:seedlings',a,'检查试点证据适用性'),('check2','mab:peachD',a,'检查标记有效性')]:ls.append(link('mab:workflow:'+k,x,y,p))
routes.append({'id':'mab','title':'真实育种应用：苹果与桃标记辅助育种试点','group':'综合','nodes':sorted({edges[e][k] for e in ls for k in ('source','target')}),'links':ls,'gaps':['潜在品质需真实果实表型验证','具体标记ID、目标家系及可用遗传信息需核查','不将桃D位点与苹果Ma1等同'],'application':'核查多性状标记辅助选择证据','status':'RESEARCH_ROUTE_NOT_CAUSAL_PROOF'})
# Final export.
for r in routes:r['source_ids']=sorted({edges[e].get('source_id') for e in r['links'] if edges[e].get('source_id')})
data.update(nodes=list(nodes.values()),links=list(edges.values()),routes=routes,sources=[sources[x] for x in sorted({s for r in routes for s in r['source_ids']}) if x in sources]);(P/'breeding_graph.json').write_text(json.dumps(data,ensure_ascii=False,indent=2));print('final production candidate',len(nodes),len(edges),len(routes))

labels={'OB-R3-00767:s':'cMa1稳定过表达','OB-R3-00767:o':'果实苹果酸含量（稳定实验）','OB-R3-00779:s':'Ma1β单独过表达','OB-R3-00779:o':'Ma1α转录与苹果酸积累（WT）','OB-R3-00780:s':'cMa1株系中Ma1β过表达','OB-R3-00780:o':'苹果酸积累（部分恢复）','OB-R3-00781:s':'Ma1α+β共表达或gMa1过表达','OB-R3-00781:o':'双转录本及苹果酸含量','OB-R3-00782:s':'双异构体RNAi','OB-R3-00782:o':'果实苹果酸含量（RNAi）','OB-R3-00792:s':'MdMYB73过表达+Ma1 RNAi','OB-R3-00792:o':'MdMYB73处理的苹果酸效应','OB-R3-04198:o':'后熟果实硬度','OB-R3-04201:o':'PG1 mRNA积累'}
for k,v in labels.items():
 nodes[k]['original_label']=nodes[k]['label'];nodes[k]['label']=v
(P/'breeding_graph.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
