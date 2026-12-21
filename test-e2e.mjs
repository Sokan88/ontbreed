// E2E 冒烟测试：mock 宿主 ctx，加载真实 index.js，走真实 HTTP 路由与工具注册表。
// 运行：node test-e2e.mjs（数据引擎走真实 ontbreed.sqlite + data-query.py）
import { apply } from './index.js';

const PREFIX = '/plugin/ontbreed-v2';
let routeHandler = null;
const registeredTools = [];
const ctx = {
  webServer: { register: (r) => { routeHandler = r.handler; return () => {}; } },
  tools: {
    register: (def) => { registeredTools.push(def); return () => {}; },
    schemas: () => registeredTools,
    execute: async () => ({ value: null }),
  },
  sessionController: null,
  effect: () => {},
  get: () => undefined,
};
apply(ctx, {});
if (!routeHandler) { console.error('FAIL: route not registered'); process.exit(1); }

function mockRes() {
  return {
    statusCode: 0, _body: '',
    setHeader() {}, on() {}, flushHeaders() {},
    write(s) { this._body += s; }, end(s) { if (s) this._body += s; this._ended = true; },
  };
}
function get(path) {
  return new Promise((resolve) => {
    const res = mockRes();
    routeHandler({ url: PREFIX + path, method: 'GET' }, res);
    const t = setInterval(() => { if (res._ended) { clearInterval(t); resolve(res); } }, 10);
  });
}

const checks = [];
function check(name, cond, extra) { checks.push({ name, ok: !!cond, extra }); console.log((cond ? 'PASS' : 'FAIL') + '  ' + name + (extra ? '  | ' + extra : '')); }

// 1. 新路由
let r = await get('/annotations?id=MD16G1049000');
let d = JSON.parse(r._body);
check('/annotations status OK', r.statusCode === 200 && d.status === 'OK', 'total=' + d.total);

r = await get('/pathways?q=anthocyanin');
d = JSON.parse(r._body);
check('/pathways search', d.status === 'OK' && d.rows.some((x) => x.id === 'ko00942'), JSON.stringify(d.rows && d.rows[0]));

r = await get('/literature?q=MdMYB1');
d = JSON.parse(r._body);
check('/literature', d.status === 'OK' && d.total > 0, 'total=' + d.total);

r = await get('/trait_terms?q=color');
d = JSON.parse(r._body);
check('/trait_terms', d.status === 'OK' && d.total > 0, 'total=' + d.total);

r = await get('/orthologs?id=MD16G1001700');
d = JSON.parse(r._body);
check('/orthologs 有数据(R2)', d.status === 'OK' && d.total > 0 && d.rows.some((x) => x.species === 'Prunus persica'),
  'total=' + d.total);
r = await get('/orthologs?id=MD16G9999999');
d = JSON.parse(r._body);
check('/orthologs 未知基因如实为空', d.status === 'OK' && d.total === 0 && (d.warnings || []).length > 0);

r = await get('/ppi?id=MD12G1217400');
d = JSON.parse(r._body);
check('/ppi 有数据(R2)', d.status === 'OK' && d.total > 0 && d.rows[0].combined_score != null,
  'total=' + d.total);

r = await get('/phenotype?q=Alkmene');
d = JSON.parse(r._body);
check('/phenotype 有数据(R2)', d.status === 'OK' && d.total > 0 && d.rows[0].species === 'Malus domestica',
  'total=' + d.total);

r = await get('/pedigree?q=Ariwa');
d = JSON.parse(r._body);
check('/pedigree 有数据(R2)', d.status === 'OK' && d.total > 0 && d.rows[0].maternal_parent === 'Ariwa',
  'total=' + d.total);

// 2. /meta 覆盖报告
r = await get('/meta');
d = JSON.parse(r._body);
check('/meta dataCoverage', d.dataCoverage && d.dataCoverage.gene_domain > 0 && d.dataCoverage.trait_term === 53,
  'gene_domain=' + (d.dataCoverage && d.dataCoverage.gene_domain));

// 3. 回归：旧路由仍可用
r = await get('/resolve?q=MD16G1049000');
d = JSON.parse(r._body);
check('/resolve 回归', d.status === 'OK' && d.rows.length > 0);
r = await get('/entity?type=gene&id=MD16G1049000');
d = JSON.parse(r._body);
check('/entity 回归(带新边)', d.status === 'OK' && d.edges.some((e) => e.predicate === 'has_domain'),
  'edges=' + d.total);
r = await get('/entity?type=gene&id=MD16G1001700');
d = JSON.parse(r._body);
check('/entity 基因带同源边(R2)', d.status === 'OK' && d.edges.some((e) => e.predicate === 'has_ortholog'),
  'ortholog_edges=' + d.edges.filter((e) => e.predicate === 'has_ortholog').length);
r = await get('/entity?type=gene&id=MD12G1217400');
d = JSON.parse(r._body);
check('/entity 基因带 PPI 边(R2)', d.status === 'OK' && d.edges.some((e) => e.predicate === 'interacts_with'),
  'ppi_edges=' + d.edges.filter((e) => e.predicate === 'interacts_with').length);
r = await get('/region_candidates?chr=Chr16&start=3440000&end=3900000&keywords=bitter%20pit&limit=5');
d = JSON.parse(r._body);
check('/region_candidates 回归(新分项)', d.status === 'OK' && d.rows.length > 0 && 'evidence_go' in d.rows[0].score_parts,
  'top=' + d.rows[0].gene_id);

// 4. 工具注册表
for (const n of ['ont_annotations', 'ont_pathways', 'ont_literature', 'ont_gene_network']) {
  check('tool ' + n, registeredTools.some((t) => t.name === n));
}
const ent = registeredTools.find((t) => t.name === 'ont_entity_graph');
check('ont_entity_graph enum 含新类型', ent && ent.parameters.properties.type.enum.includes('domain') && ent.parameters.properties.type.enum.includes('trait_term'));

// 5. 新工具可执行（走真实 data engine）
const ann = registeredTools.find((t) => t.name === 'ont_annotations');
const v = await ann.execute({ id: 'MD16G1049000' });
check('ont_annotations execute', v && v.status === 'OK', 'total=' + (v && v.total));

// 6. gene_network 合并子图
r = await get('/gene_network?id=MD16G1050300');
d = JSON.parse(r._body);
const preds = (d.edges || []).map((e) => e.predicate);
check('/gene_network 合并 1跳+2跳', d.status === 'OK'
  && preds.includes('has_domain') && preds.includes('member_of_pathway')
  && preds.includes('associates_trait') && preds.includes('cites'),
  'nodes=' + (d.stats && d.stats.n_nodes) + ' edges=' + (d.stats && d.stats.n_edges));
check('/gene_network 边去重', new Set(preds.filter((p) => p === 'has_domain')).size === 1
  && new Set((d.edges || []).map((e) => e.subject_id + '|' + e.predicate + '|' + e.object_id)).size === (d.edges || []).length);
const gn = registeredTools.find((t) => t.name === 'ont_gene_network');
const gv = await gn.execute({ id: 'MD16G1050300' });
check('ont_gene_network execute', gv && gv.status === 'OK' && gv.stats && gv.stats.by_semantic_status,
  JSON.stringify(gv && gv.stats && gv.stats.by_semantic_status).slice(0, 120));

// 7. WP5-R R03 补强：/relations 命名空间容错(breed:) + method→breeding_method 归一
r = await get('/relations?type=breeding_method&id=breed:hybridization-backcross');
d = JSON.parse(r._body);
check('/relations breed: 前缀容错', r.statusCode === 200 && d.ok && d.total >= 6, 'total=' + d.total);
r = await get('/relations?type=method&id=method:hybridization-backcross');
d = JSON.parse(r._body);
check('/relations type=method 归一', r.statusCode === 200 && d.ok && d.total >= 6, 'total=' + d.total);

// 8. ont_entity 桥接 method/trait + 新增 ont_relations 工具（Agent 侧可达关系图）
const entTool = registeredTools.find((t) => t.name === 'ont_entity');
check('ont_entity enum 含 method/trait', entTool && entTool.parameters.properties.type.enum.includes('method') && entTool.parameters.properties.type.enum.includes('trait'));
const entM = await entTool.execute({ type: 'method', id: 'method:hybridization-backcross' });
check('ont_entity(method) 桥接关系', entM && entM.op === 'relations' && entM.ok && (entM.edges || []).length >= 6, 'edges=' + (entM && entM.edges ? entM.edges.length : 0));
const relTool = registeredTools.find((t) => t.name === 'ont_relations');
check('ont_relations 工具注册', !!relTool);
const relV = await relTool.execute({ type: 'breeding_method', id: 'breed:hybridization-backcross' });
check('ont_relations breed: 前缀容错', relV && relV.ok && (relV.edges || []).length >= 6, 'edges=' + (relV && relV.edges ? relV.edges.length : 0));
const relT = await relTool.execute({ type: 'trait', id: 'fruit_acidity' });
check('ont_relations trait fruit_acidity', relT && relT.ok && relT.total >= 15, 'total=' + (relT && relT.total));

const fails = checks.filter((c) => !c.ok).length;
console.log('\n== ' + (checks.length - fails) + '/' + checks.length + ' passed ==');
process.exit(fails ? 1 : 0);
