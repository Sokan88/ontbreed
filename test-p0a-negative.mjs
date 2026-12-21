// P0-A 负例回归：mock 宿主 ctx，加载真实 index.js，走真实 HTTP /relations 路由 + 真实 ontbreed.sqlite。
// 覆盖 NEXT.yaml P0_identity 负例意图：same_label_distinct_studies / peach_qtl_not_apple_gene /
// same_accession_distinct_institutes / trait 精确 vs LIKE；并含正向连接与概念回归。
// 运行：node test-p0a-negative.mjs
import { apply } from './index.js';

const PREFIX = '/plugin/ontbreed-v2';
let routeHandler = null;
const registeredTools = [];
const ctx = {
  webServer: { register: (r) => { routeHandler = r.handler; return () => {}; } },
  tools: { register: (d) => { registeredTools.push(d); return () => {}; }, schemas: () => registeredTools, execute: async () => ({ value: null }) },
  sessionController: null, effect: () => {}, get: () => undefined,
};
apply(ctx, {});
if (!routeHandler) { console.error('FAIL: route not registered'); process.exit(1); }

function mockRes() { return { statusCode: 0, _body: '', setHeader() {}, on() {}, flushHeaders() {}, write(s) { this._body += s; }, end(s) { if (s) this._body += s; this._ended = true; } }; }
function get(path) { return new Promise((resolve) => { const res = mockRes(); routeHandler({ url: PREFIX + path, method: 'GET' }, res); const t = setInterval(() => { if (res._ended) { clearInterval(t); resolve(res); } }, 10); }); }
const checks = [];
function check(name, cond, extra) { checks.push({ name, ok: !!cond }); console.log((cond ? 'PASS' : 'FAIL') + '  ' + name + (extra ? '  | ' + extra : '')); }
async function rel(q) { const r = await get('/relations?' + q); return JSON.parse(r._body); }

// 1) QTL 标签歧义（flesh adhesion-F：176 条）→ identity_status ambiguous，禁止坐标→基因连接
let d = await rel('type=qtl&id=flesh%20adhesion-F');
let e = d.edges || [];
check('P0-A qtl ambiguous identity_status', d.status === 'OK' && d.subject && d.subject.identity_status === 'ambiguous_label_not_record_key', 'idstatus=' + (d.subject && d.subject.identity_status));
check('P0-A qtl ambiguous no gene join', !e.some(x => x.predicate === 'overlaps_interval'), 'overlaps=' + e.filter(x => x.predicate === 'overlaps_interval').length);
check('P0-A qtl ambiguous refusal noted', (d.absent_relations || []).some(a => a.relation === 'overlaps_interval'));

// 2) 非苹果 QTL（桃 qFRU.V-Ch2_1-2008）→ 跨物种/组装门禁，无苹果基因边
d = await rel('type=qtl&id=qFRU.V-Ch2_1-2008'); e = d.edges || [];
check('P0-A peach qtl not joined to apple gene', !e.some(x => x.predicate === 'overlaps_interval') && (d.absent_relations || []).some(a => a.relation === 'overlaps_interval'), 'idstatus=' + (d.subject && d.subject.identity_status));

// 3) 苹果 GDDH13 QTL 正向连接（GWAS0008965）→ overlaps_interval>=1 且 taxon=苹果
d = await rel('type=qtl&id=GWAS0008965'); e = d.edges || [];
let ov = e.filter(x => x.predicate === 'overlaps_interval');
check('P0-A apple qtl positive overlap join', ov.length >= 1 && ov.every(x => x.taxon === 'Malus x domestica'), 'overlaps=' + ov.length);

// 4) accession 同名跨研究所（ONTARIO：34 机构）→ ambiguous + candidates，不取首条
d = await rel('type=accession&id=ONTARIO');
check('P0-A accession ambiguous distinct institutes', d.subject && d.subject.identity_status === 'ambiguous_accession_distinct_institutes' && (d.subject.candidates || []).length > 0, 'n_inst=' + (d.subject && d.subject.n_institutes));

// 5) accession 复合对（USA167:PI 588795）→ 保留 institution:number 对
d = await rel('type=accession&id=' + encodeURIComponent('USA167:PI 588795'));
check('P0-A accession keeps institution+number pair', d.subject && d.subject.identity_status === 'institution_accession_pair' && (d.subject.id || '').includes(':'), 'id=' + (d.subject && d.subject.id));

// 6) trait 无精确匹配（acidity）→ LIKE 结果标注候选/非已批准
d = await rel('type=trait&id=acidity');
check('P0-A trait LIKE flagged not-approved', d.subject && d.subject.match_mode === 'like_fuzzy_candidate_not_approved', 'match_mode=' + (d.subject && d.subject.match_mode));

// 7) trait 概念回归（fruit_acidity）→ 21 边
d = await rel('type=trait&id=fruit_acidity');
check('P0-A trait fruit_acidity regression 21 edges', (d.edges || []).length === 21, 'edges=' + (d.edges || []).length);

// 8) 观测变量候选状态标注（curated vs candidate）
d = await rel('type=trait&id=acidity');
let obv = (d.edges || []).find(x => x.predicate === 'has_observation_variable');
check('P0-A observation variable curation labeled', obv && /curated|not_curated/.test(obv.semantic_status || ''), 'sem=' + (obv && obv.semantic_status));

const passed = checks.filter(c => c.ok).length;
console.log('\n== ' + passed + '/' + checks.length + ' passed ==');
process.exit(passed === checks.length ? 0 : 1);
