"""Extend the immutable 19-route baseline using inspected source paragraphs and registered public research.
Usage: python enrich_routes.py --xml /path/to/ontbreed_literature_fulltext_297.zip
No production data or owner approval is synthesized. Re-run from baseline_graph.json.
"""
import argparse, copy, hashlib, json, zipfile
from pathlib import Path
from lxml import etree
P=Path(__file__).parent
ap=argparse.ArgumentParser();ap.add_argument('--xml',required=True);args=ap.parse_args()
D=json.loads((P/'baseline_graph.json').read_text());L=json.loads((P/'legacy/graph.json').read_text());T=json.loads((P/'legacy/research_tables.json').read_text());z=zipfile.ZipFile(args.xml)
N={n['id']:n for n in D['nodes']}; R={r['id']:r for r in D['routes']};S={s['id']:s for s in D['sources']}; LS={s['id']:s for s in L['sources']}; added=[]; dossier={}
def append_unique(a,x):
 if x not in a:a.append(x)
def source(id):
 if id not in S:
  if id not in LS:raise ValueError('Unknown source '+id)
  S[id]=copy.deepcopy(LS[id]);D['sources'].append(S[id])
 return S[id]
def text(el):return ' '.join(''.join(el.itertext()).split())
def local_evidence(pmc,loc,needle):
 raw=z.read('fulltext/'+pmc+'.xml'); root=etree.fromstring(raw); matches=root.xpath(loc)
 assert len(matches)==1,(pmc,loc,len(matches)); paragraph=text(matches[0]);assert needle.casefold() in paragraph.casefold(),(pmc,needle)
 src=source(pmc);sha=hashlib.sha256(raw).hexdigest()
 if src.get('sha256'):assert src['sha256']==sha,(pmc,'source hash conflict')
 return {'source_id':pmc,'locator':loc,'source_sha256':sha,'paragraph_sha256':hashlib.sha256(paragraph.encode()).hexdigest(),'review_status':'RESULT_PARAGRAPH_SCOPED_AI_REVIEW','section':' / '.join(text(a.find('title')) for a in reversed(list(matches[0].iterancestors('sec'))) if a.find('title') is not None),'excerpt_check_phrase':needle,'source_excerpt':paragraph if src.get('license')=='CC BY' else None}
def websrc(id,title,url):
 if id not in S:
  S[id]={'id':id,'title':title,'url':url,'kind':'external_original_or_monitoring_report','access_note':'2026-12-10 public indexed source excerpt checked; not complete full-text audit'};D['sources'].append(S[id])
 return {'source_id':id,'locator':'Abstract or indexed Results excerpt; see source URL','review_status':'EXTERNAL_INDEXED_EXCERPT_SCOPED_AI_REVIEW','review_url':url}
def node(id,label,stage,typ,desc,ev):
 if id not in N:
  n={'id':id,'label':label,'stage':stage,'type':typ,'description':desc,'source_id':ev['source_id'],'limitations':'独立研究对象；不与同名材料、基因或跨研究实验自动合并。','actions':['evidence','export','gaps']};N[id]=n;D['nodes'].append(n)
 return id
def add(route,slug,subject,st,stype,obj,ot,otype,predicate,statement,scope,limits,ev,attach=None):
 r=R[route]; sid=node('enrich:'+slug+':s',subject,st,stype,scope,ev); oid=node('enrich:'+slug+':o',obj,ot,otype,statement,ev)
 edge={'id':'enrich:'+slug,'source':sid,'target':oid,'predicate':predicate,'kind':'study','statement':statement,'scope':scope,'limitations':limits,'automatic_inference':False,'authoritative_release':False,**ev}
 # Explicit research navigation is the only default connector between distinct study records.
 anchor=attach or 'question:'+route;assert anchor in r['nodes']
 connector={'id':'enrich:'+slug+':nav','source':anchor,'target':sid,'predicate':'查阅独立研究','kind':'workflow','statement':'与本育种问题相关的独立研究资料；不是跨实验科学因果连接。','limitations':'只表示研究入口，不表示对象身份相同或实验能够合并。','automatic_inference':False,'authoritative_release':False}
 D['links'] += [edge,connector];r['nodes'] += [sid,oid];r['links'] += [edge['id'],connector['id']];append_unique(r['source_ids'],ev['source_id']);added.append(edge['id'])
# Specific, non-automated scientific reading of source result paragraphs. No candidate promotion.
add('acid','ma-beta','Ma1β单独异源表达',5,'Experiment','卵母细胞未检出相应转运电流增加',4,'ExperimentalOutcome','reported_no_detectable_effect','在非洲爪蟾卵母细胞异源表达及电生理实验中，Ma1β未表现出Ma1α的苹果酸运输活性。','Xenopus laevis 卵母细胞；Ma1α、Ma1β及对照；Fig.3及S4。','异源电生理不是苹果果实表型；不能将未检出解释为任何条件下均无功能。',local_evidence('PMC11165477','/article/body/sec[2]/sec[3]/p[2]','Under voltage clamp'))
add('acid','ma-ratio','Ma1α固定量＋Ma1β梯度共注入',5,'Experiment','电流响应在1/8比例出现增益',4,'ExperimentalOutcome','reported_threshold_response','固定Ma1α cRNA 25 ng，Ma1β达到其1/8时研究报告电流显著增加；进一步增加Ma1β未继续增大电流。','非洲爪蟾卵母细胞，电压钳；Fig.7。','cRNA注入比例不是田间果实蛋白比例或育种阈值。',local_evidence('PMC11165477','/article/body/sec[2]/sec[6]/p','25 ng'))
add('sugar','a6pr-leaf','A6PR反义抑制苹果株系A27/A04',5,'Experiment','源叶山梨醇下降、蔗糖升高',3,'PhysiologicalObservation','reported_carbon_supply_change','源叶山梨醇在采收时分别为未转化对照的约13%和10%；蔗糖较高。','苹果A27/A04与未转化CK；果实发育期的源叶；Fig.1。','不是果实总糖或感官甜度结果；不推导相同基因型的遗传选择收益。',local_evidence('PMC6269491','/article/body/sec[2]/sec[1]/p[1]','13% at harvest'))
add('nutrition','mg-sugar-transcripts','Red Fuji Mg150/Mg200处理',3,'Experiment','MdSOT1/3及MdSUT1/4转录上调',5,'ExpressionObservation','reported_expression_increase','原研究报告Mg150和Mg200处理下相关糖转运基因表达显著上调。','Red Fuji施镁试验；2018–2019；Fig.6。','转录量不是转运通量；不能据此称施肥反应可遗传或作统一施肥推荐。',local_evidence('PMC9995890','/article/body/sec[3]/sec[4]/sec[5]/p','MdSOT1/3 and MdSUT1/4'))
add('cold','stress-design','G935三月龄砧木苗联合胁迫',3,'Experiment','联合胁迫叶片萎蔫及含水量',2,'PhysiologicalObservation','reported_stress_response','原研究报告联合胁迫第5日叶片膜透性超过90%，相对含水量约13%，与单一胁迫表现不同。','G935室内处理，4°C与停止供水；Fig.1。','非冻结处理；非田间冬季存活或需冷量；不可推及其他材料。',local_evidence('PMC10315272','/article/body/sec[2]/sec[1]/p','more than 90%'))
add('dormancy','dam4-growth','苹果MdDAM4转基因株系M2024及沉默株系',5,'Experiment','落叶与休眠时序不同',3,'PhysiologicalObservation','reported_dormancy_timing','12月1日，非转基因Gala和M2024已落叶，推定MdDAM4沉默株系仍带叶；论文还报告树高差异。','苹果MdDAM4转基因株系及Gala对照；Fig.2。','这是苹果MdDAM4实验，不是桃PpDAM6证据；不等于量化需冷量或抗冻性。',local_evidence('PMC11284153','/article/body/sec[3]/sec[2]/p[1]','December 1st'))
add('root','arf3-lbd','MdARF3报告基因及调控实验',5,'Experiment','MdLBD16-2转录活性降低',5,'MolecularObservation','reported_transcriptional_effect','研究报告LUC/REN体系中MdARF3降低MdLBD16-2转录活性；MdWOX4-1单独转染则提高活性。','原文Fig.6及S16报告体系；同段另报告MdLBD16-2转基因烟草侧根数增加。','不同实验宿主与检测终点分别解释；不能直接推出某嫁接组合矮化。',local_evidence('PMC11069427','/article/body/sec[2]/sec[6]/p[2]','LUC/REN'))
add('root','arf3-timing','M. baccata侧根启动子GUS报告实验',3,'Experiment','MdARF3与MdLBD16-2时序表达差异',5,'MolecularObservation','reported_stage_dependent_expression','该报告体系中MdARF3在侧根发育早期低、后期升高，而MdLBD16-2早期高、后期下降。','M. baccata幼苗根，发根农杆菌导入GUS构建；Fig.7A/B。','不将报告基因活性自动等同于所有砧木的内源蛋白功能或接穗表现。',local_evidence('PMC11069427','/article/body/sec[2]/sec[7]/p[1]','M. baccata'))
add('size','refpop-hap','REFPOP果形AX-115327898/AX-115327900',6,'AssociationRecord','9.7 kb单倍型块及果形差异',2,'PhenotypicAssociation','reported_genotype_phenotype_association','研究报告两SNP处于完全连锁不平衡（D′=1）；所测材料的纯合基因型与长形/扁圆形果实存在关联。','355个REFPOP基因型的研究；Fig.5B/C；原研究基因组坐标。','仅研究群体内关联，不等同功能变异；本地组装和标记ID需核实。',local_evidence('PMC10901474','/article/body/sec[2]/sec[5]/p[6]','complete LD'))
add('size','refpop-expr','Skovfoged与Grand’mere等三基因型RNA-seq',5,'Experiment','OFP候选基因差异表达',5,'ExpressionObservation','reported_expression_difference','研究报告OFP17在长形Skovfoged的表达较低；文中HF43536的OFP命名存在需复查的不一致，暂不做OFP4/OFP14身份合并。','三种果形材料，花后13日；Fig.5E与补充表S6；前段将HF43536写作OFP14，后段写作OFP4。','保留原文内部命名冲突；不同基因型差异表达不是基因功能验证。',local_evidence('PMC10901474','/article/body/sec[2]/sec[7]/p[2]','HF43536'))
add('fertility','sgenotyping','86个红肉/白肉苹果杂种及亲本S基因分型',6,'StudyPopulation','16个S等位基因及系谱核查',1,'BreedingEvidence','reported_genotyping_and_pedigree_check','研究应用PCR分型识别16种S等位基因，并报告系谱记录与授粉流程存在不一致。','80个红肉和6个白肉杂种及亲本；论文结论及表格；PMC12775039。','不使用未测亲本自动判断亲和性；不把检测出的三S等位基因直接解释为三倍体。',local_evidence('PMC12775039','/article/body/sec[5]/p','16 distinct S-alleles'))
add('firm','strawberry-marker','草莓PG1-6A1 KASP验证群体',6,'StudyPopulation','92个材料的标记检测与硬度范围',2,'MarkerValidation','reported_marker_validation_design','研究在92个不同驯化及硬度背景的草莓材料中测试PG1-6A1相关KASP检测；材料硬度为0.07–0.45 kg-force。','草莓独立研究群体；Table3、Fig.7。','不转移为苹果MdPG1的标记；检测准确性与遗传选择效用分开。',local_evidence('PMC12077169','/article/body/sec[2]/sec[7]/p[1]','92 individuals'))
add('sugar','pear-qtl','日本梨Chr07_33139082研究标记',6,'AssociationRecord','蔗糖、果糖和葡萄糖关联',2,'PhenotypicAssociation','reported_statistical_association','该梨研究中同一SNP与SUC、FRU、GLC显著关联，原文报告分别解释23.5%、9.2%、25.2%的表型方差。','日本梨研究群体；MLM GWAS；原始坐标。','不是因果基因；不是苹果标记或普适效应；不运行预测模型。',local_evidence('PMC8369641','/article/body/sec[2]/sec[4]/p[2]','23.5%, 9.2%, and 25.2%'))
add('peachdata','peach-map','桃SLAF-seq高密度连锁图谱',6,'StudyPopulation','12类果实性状研究的90个QTL',2,'GeneticStudyResult','reported_genetic_mapping','该独立桃研究构建1098.79 cM连锁图谱，报告90个果实品质相关QTL。','PMC7510285原研究群体与连锁图谱，结论段及原表。','遗传距离cM不当作bp；与Red Haven登录材料无已核实身份关系。',local_evidence('PMC7510285','/article/body/sec[4]/p','1098.79 cM'))
add('crack','crack-quality','Ambrosia 2024采前AVG/1-MCP处理',3,'Experiment','特定采收时间点SSC降低',2,'PhenotypicObservation','reported_treatment_quality_tradeoff','2024年CH+1W时间点，全剂量AVG及1-MCP处理果实SSC低于对照。','Ambrosia；原研究采前试验，2024；Fig.1H。','不意味着处理对所有年份、品种均降低SSC；不属于遗传选择效应。',local_evidence('PMC12411216','/article/body/sec[3]/sec[1]/sec[2]/p[4]','CH + 1W'))
# External original-source excerpt checks, not full-text certification. Keep study and application separate.
add('pear','pear-dual-silencing','PbrMADS1与PbrMYB169共同沉默',5,'Experiment','石细胞形成及木质素积累减少',4,'ExperimentalOutcome','reported_combined_silencing_effect','作者报告同时沉默两基因时，石细胞形成和木质素积累的减少程度大于单独沉默。','梨果实研究；Fig.4I/J；出版商公开结果片段。','不等同全部梨品种口感；未建立目标材料的标记效用。',websrc('PMC12782895','The PbrMADS1–PbrMYB169 complex has uniquely emerged to regulate lignification of stone cells in pear','https://onlinelibrary.wiley.com/doi/10.1111/jipb.70071'))
add('seedless','grape-resequence','124个葡萄品种靶向重测序',6,'StudyPopulation','VviAGL11 Arg197Leu与种子败育关联',2,'PhenotypicAssociation','reported_variant_association','原研究摘要报告，所检两个基因的变异中，仅导致VviAGL11 Arg197Leu的点变异与所研究的败育型无籽性完全连锁。','葡萄品种集合；2018原研究摘要；PMID 29853599。','不是所有无籽类型；不把败育型无籽等同单性结实；群体关联与蛋白功能分开。',websrc('PMC6053000','The Major Origin of Seedless Grapes Is Associated with a Missense Mutation in the MADS-Box Gene VviAGL11','https://pubmed.ncbi.nlm.nih.gov/29853599/'))
add('seedless','grape-marker','VviAGL11标记优化与验证研究',6,'MarkerValidation','Arg197Leu位点检测方法',7,'BreedingApplicationEvidence','reported_marker_development','另一研究报告开发并优化用于识别Arg197Leu变异的标记方法。','PMC7074311；公开索引结果片段。','方法开发不是任意育种群体的预测保证；验证材料与性能见原论文。',websrc('PMC7074311','Unraveling the Deep Genetic Architecture for Seedlessness in Grapevine and the Development and Validation of a New Set of Markers for VviAGL11-Based Gene-Assisted Selection','https://pmc.ncbi.nlm.nih.gov/articles/PMC7074311/'))
add('aroma','peach-aat-assay','Fenghuayulu来源type II PpAAT1在Achutao功能试验',5,'Experiment','γ-癸内酯功能测定',4,'BiochemicalObservation','reported_functional_assay_design','研究使用高香Fenghuayulu来源的fhPpAAT1在通常未检出γ-癸内酯的低香Achutao中开展功能试验。','桃原研究；公开结果片段。','此边仅表示已开展的实验设计，不独立声称效应量；不能等同全香气。',websrc('PMC7140946','Differences in PpAAT1 Activity in High- and Low-Aroma Peach Varieties Affect γ-Decalactone Production','https://pmc.ncbi.nlm.nih.gov/articles/PMC7140946/'))
add('scab','vinquest-pyramid','VINQUEST十年抗性监测',1,'MonitoringStudy','Rvi2/4/6/7/9/13聚合建议',7,'BreedingApplicationEvidence','reported_contextual_recommendation','监测研究作者将上述位点视为仍有育种价值，但建议仅在包含至少三个抗性基因的扩展聚合中使用。','VINQUEST监测网络覆盖地区；原文摘要（PMID 32525450）。','这是作者基于监测的建议，不保证聚合组合持久抗性；需核查目标地区与病原。',websrc('VINQUEST:32525450','Ten Years of VINQUEST: First Insight for Breeding New Apple Cultivars With Durable Apple Scab Resistance','https://pubmed.ncbi.nlm.nih.gov/32525450/'))
add('color','plum-tissue','CHL与CHR李果实分组织测定',3,'Experiment','果皮花青苷出现时序差异',4,'BiochemicalObservation','reported_tissue_specific_pattern','研究报告CHR果皮在T4开始出现花青苷积累，CHL在T6；两材料果肉在所测时期未检出花青苷。','CHL/CHR；所测发育时期；Fig.4A。','原文部分浓度归属有疑义，不在本边补写；未检出不等于永远不存在；不推断具体芽变致因。',local_evidence('PMC10059968','/article/body/sec[2]/sec[3]/p[1]','did not detect') if False else local_evidence('PMC10059968','/article/body/sec[2]/sec[3]/p[1]','not detected in the flesh'))
add('fire','fire-root-correlation','45个M.7砧木嫁接接穗基因型',1,'StudyPopulation','根干重与病斑长度负相关',2,'PhenotypicAssociation','reported_statistical_correlation','原文报告根干重与病斑长度百分比相关系数−0.45（p<0.05）；平均每节根数的相关性不显著。','M.7嫁接群体；Supplementary Fig.S2；原研究配对表型。','不把根干重当作抗病原因或通用选择指标；不能由相关性直接推断接穗抗性。',local_evidence('PMC6929320','/article/body/sec[2]/sec[1]/p[3]','0.45 with percent lesion length'))
add('mab','mab-validation','FruitBreedomics苹果和桃育种试点',1,'BreedingStudy','试点可验证位点的标记预测表现',7,'BreedingApplicationEvidence','reported_marker_trial_performance','项目总结称，可完成验证的位点上，SNP标记预测正确比例接近或超过90%。','项目报告“Implementation of molecular markers in breeding programs”段落；仅可验证位点。','未给出所有位点的共同分母，不概括成所有标记90%准确；试点之外需独立验证。',websrc('PMC5830435','An integrated approach for increasing breeding efficiency in apple and peach in Europe','https://pmc.ncbi.nlm.nih.gov/articles/PMC5830435/'))
# Reuse omitted source-record relations from the existing GRIN slice, keeping identity unchanged.
for eid in ['NET0024','NET0025','NET0170','NET0171']:
 e=copy.deepcopy(next(x for x in L['links'] if x['id']==eid));r=R['chandler'];assert e['kind']=='database';
 for key,stage in [('source',2),('target',2)]:
  id=e[key]
  if id not in N:
   old=next(x for x in L['nodes'] if x['id']==id);node(id,old['label'],stage,old['type'],old['description'],{'source_id':e['source_id']})
  append_unique(r['nodes'],id)
 if not any(x['id']==eid for x in D['links']):D['links'].append(e)
 append_unique(r['links'],eid);append_unique(r['source_ids'],e['source_id'])

# All 19 routes get evidence/application dossiers and explicit production research requests; none are claim promotions.
plans={
'acid':('在目标材料中验证酸度差异与标记可用性',['TA测定与苹果酸定量分别登记','确认Ma位点、CAPS1455与生产基因ID/组装的真实对应','匹配同一材料的基因型、发育期和果实观测，评估效应及反例'],['gene','transcript','qtl','marker','phenotype','genesys_malus']),
'firm':('以目标采收及贮藏阶段评价硬度',['确认穿刺/压缩等测定方法、单位及贮藏时间','分别核对苹果PG1与草莓PG1-6A1的标记、群体','不得将转基因或启动子报告结果直接当作育种效用'],['gene','qtl','marker','phenotype']),
'sugar':('在同一群体中研究不同糖组分而非单独SSC',['分开蔗糖、果糖、葡萄糖、山梨醇浓度及SSC','确认梨关联与苹果源库实验的物种和材料范围','匹配目标家系真实分型与糖测量'],['gene','qtl','phenotype','genesys_pyrus','genesys_malus']),
'color':('区分果皮、果肉和发育阶段的着色遗传评价',['分别测色、定量花青苷及组织','李芽变、苹果表达及草莓等位型分开','核查材料身份、光环境、成熟度与目标标记效用'],['gene','qtl','marker','phenotype']),
'nutrition':('明确环境营养与遗传效应的区别',['核对营养剂量、试验年份、处理组和对照','按变量分别对照光合、糖酸及生化指标','只有跨基因型设计才能检验遗传差异及互作'],['phenotype','gene']),
'aroma':('用挥发物定量与品种比较定位育种目标',['记录Fenghuayulu/Achutao真实材料身份','保留单一γ-癸内酯指标与完整挥发物谱差异','需目标群体中分型和香气测量验证'],['genesys_prunus','qtl','marker','phenotype']),
'pear':('石细胞及木质化指标用于品质评价',['明确石细胞含量、大小和木质素测量','验证PbrMADS1及PbrMYB169基因身份与目标材料','不由沉默实验单独推出口感或标记性能'],['genesys_pyrus','qtl','marker','phenotype']),
'scab':('根据目标病原和抗性持久性评价资源',['核实种质、Rvi位点与具体标记','记录病原分离物、接种及田间评价','核查抗性突破、多基因聚合研究及品质背景'],['genesys_malus','germplasm','qtl','marker','phenotype','pedigree']),
'fire':('评价抗性导入的育种材料与性状代价',['核对LIFT真实供体及高级选择系身份','区分抗性基因、异源实验和砧木相关性','核查目标群体抗性表型、果重及可用标记'],['genesys_malus','germplasm','qtl','marker','phenotype','pedigree']),
'cold':('按胁迫类型、程度和材料评价耐受',['核对4°C/缺水/联合胁迫及观察阶段','区别低温耐受、抗冻、休眠与需冷量','需目标材料实测的环境适应性和遗传效应'],['genesys_malus','gene','phenotype','qtl']),
'dormancy':('研究目标气候下的休眠解除和萌芽',['明确需冷量测定模型及冷量单位','桃PpDAM6与苹果MdDAM4实验不合并','核对物候表型、群体及标记在目标环境的表现'],['genesys_prunus','genesys_malus','qtl','marker','phenotype']),
'root':('以实际砧穗组合评价矮化选择',['区分砧木与接穗、年龄及栽培环境','核查Dw1、MdARF3及组装、实际群体身份','以组合表现验证侧根机制的育种效用'],['gene','germplasm','qtl','marker','phenotype','pedigree']),
'crack':('比较裂果观测与水分、成熟生理',['记录裂果定义、降水/水浸及果实成熟度','区分甜樱桃离体实验与苹果田间处理','遗传耐裂与处理效果不能互换'],['genesys_prunus','genesys_malus','phenotype','qtl']),
'fertility':('亲本配组前核查S分型及授粉条件',['核查亲本真实登录号、S等位基因及倍性','核对花期、花粉活力和种属特异亲和机制','未测材料不输出兼容或不兼容判断'],['germplasm','genesys_malus','genesys_prunus','marker','pedigree']),
'seedless':('区分败育型无籽及单性结实并评价标记',['明确种子痕迹/种子重测量和群体','核查VviAGL11标记、等位型与来源研究','验证目标家系中的标记效用与背景差异'],['genesys_vitis','qtl','marker','phenotype']),
'size':('用实际形态变量及目标群体验证候选区间',['确认果重、长度、宽度、形态指数的定义','确认REFPOP标记、组装、候选ID与局部注释','候选OFP命名冲突需原文及基因组版本审查'],['gene','qtl','marker','phenotype','genesys_malus']),
'chandler':('追溯草莓实际育成及后代评价',['按PI 660777核对登录记录','亲本名称不直接映射库存或实验样本','仅比较同变量与可比试验的表型，机制缺口保持'],['germplasm','genesys_fragaria','pedigree','phenotype']),
'peachdata':('核对Red Haven与其他材料的真实品质记录',['PI 673774与库存号、试验、原始变量逐项核查','先核实TA单位及BRIX定义、样本、年份','遗传定位研究与登录材料不得仅凭名称合并'],['genesys_prunus','germplasm','phenotype','qtl','marker']),
'mab':('复核真实标记辅助育种试点及选择效率',['记录目标家系、标记、筛选人数、实际表型及对照','区分预测品质、初筛条件与收获时实际测量','苹果抗性聚合与桃D位点独立分析'],['germplasm','qtl','marker','phenotype','pedigree'])}
# Attach original research tables by intentionally scoped, reviewed topic relevance. Never use table linkage as scientific claim.
related={'acid':[], 'firm':['PMC12077169'], 'sugar':['PMC6269491','PMC8369641'], 'color':['PMC10059968','PMC9995890'], 'nutrition':['PMC9995890'], 'aroma':[], 'pear':[], 'scab':[], 'fire':[], 'cold':[], 'dormancy':['PMC4861029'], 'root':[], 'crack':['PMC12411216'], 'fertility':['PMC12775039'], 'seedless':[], 'size':['PMC7603508','PMC7510285'], 'chandler':['PMC13239484'], 'peachdata':['PMC12203414','PMC7510285'], 'mab':['PMC12077169','PMC8369641','PMC7510285']}
for id,r in R.items():
 purpose,checks,bindings=plans[id]; tabs=[t for t in T if t['pmcid'] in related[id]]; table_ids=[]
 for t in tabs:
  sid=t['id'];src=source(t['pmcid']);label=t['label'];evid={'source_id':t['pmcid']};node(sid,label,2,'ResearchTable',t['caption'],evid);append_unique(r['nodes'],sid);eid='table-nav:'+id+':'+sid
  D['links'].append({'id':eid,'source':'question:'+id,'target':sid,'kind':'workflow','predicate':'查阅相关原始研究表','statement':'独立研究数据表；不是对当前研究材料的身份连接。','limitations':'保留原表头、单位、统计口径与研究范围，不自动跨研究合并。','automatic_inference':False,'authoritative_release':False});r['links'].append(eid);append_unique(r['source_ids'],t['pmcid']);table_ids.append(sid)
 old_links=[e for e in D['links'] if e['id'] in r['links'] and e['kind']!='workflow'];
 dossier[id]={'route_id':id,'application_question':purpose,'application_checks':checks,'production_binding_candidates':bindings,'binding_status':'OWNER_REVIEW_REQUIRED_NOT_EXECUTED','table_ids':table_ids,'source_coverage':[{'source_id':sid,'local_xml_available':'fulltext/'+sid+'.xml' in z.namelist(),'basis':S[sid].get('kind','unknown')} for sid in r['source_ids']],'evidence_link_ids':[e['id'] for e in old_links],'gaps':r['gaps'],'scientific_status':'RESEARCH_ROUTE_NOT_CAUSAL_PROOF','review_note':'每个证据独立限定；研究链及表格导航不能作为因果前提。未完成目标群体验证时不推荐具体方案。'}
 r['dossier_id']=id
D['release']='enriched_research_reference_owner_pending';D['content_revision']='2026-12-10-route-evidence';D['dossiers']=dossier;D['research_tables']=[t for t in T if any(t['id'] in v['table_ids'] for v in dossier.values())]
assert len(N)==len(D['nodes']); assert len(set(e['id'] for e in D['links']))==len(D['links'])
(P/'breeding_graph.json').write_text(json.dumps(D,ensure_ascii=False,indent=2))
(P/'route_dossiers.json').write_text(json.dumps(dossier,ensure_ascii=False,indent=2))
(P/'enrichment_audit.json').write_text(json.dumps({'baseline_nodes':205,'baseline_links':289,'routes':len(R),'nodes':len(N),'links':len(D['links']),'added_study_links':len(added),'local_result_paragraph_links':sum(1 for e in D['links'] if e['id'] in added and e['review_status']=='RESULT_PARAGRAPH_SCOPED_AI_REVIEW'),'external_excerpt_links':sum(1 for e in D['links'] if e['id'] in added and e['review_status']=='EXTERNAL_INDEXED_EXCERPT_SCOPED_AI_REVIEW'),'tables':len(D['research_tables']),'route_dossiers':len(dossier),'authority_approved':0,'production_db_test':'NOT_TESTED','added_edge_ids':added},ensure_ascii=False,indent=2))
print((P/'enrichment_audit.json').read_text())
