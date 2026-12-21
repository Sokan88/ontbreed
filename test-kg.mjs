// KG 接入验收测试：进程内加载真实 index.js，驱动真实 HTTP 路由 + 真实 SQLite 引擎。
// 运行：node test-kg.mjs   （可选：设 ONTBREED_DB 指向 ontbreed.sqlite）
import { apply } from './index.js';

const PREFIX = '/plugin/ontbreed-v2';
let routeHandler = null;
const registeredTools = [];
const ctx = {
  webServer: { register: (r) => { routeHandler = r.handler; return () => {}; } },
  tools: { register: (d) => { registeredTools.push(d); return () => {}; }, schemas: () => registeredTools, execute: async () => ({ value: null }) },
  sessionController: null,
  effect: () => {},
  get: () => undefined,
};
apply(ctx, {});
if (!routeHandler) { console.error('FAIL: route not registered'); process.exit(1); }

function mockRes() {
  return {
    statusCode: 0, _body: '', _ended: false,
    setHeader() {}, on() {}, flushHeaders() {},
    write(s) { this._body += s; }, end(s) { if (s) this._body += s; this._ended = true; },
  };
}
function get(path, ms = 20000) {
  return new Promise((resolve) => {
    const res = mockRes();
    routeHandler({ url: PREFIX + path, method: 'GET' }, res);
    const t0 = Date.now();
    const t = setInterval(() => {
      if (res._ended) { clearInterval(t); resolve(res); }
      else if (Date.now() - t0 > ms) { clearInterval(t); res._timeout = true; resolve(res); }
    }, 10);
  });
}
async function gj(path, ms) { const r = await get(path, ms); if (r._timeout) return { _timeout: true }; try { return JSON.parse(r._body); } catch { return { _status: r.statusCode, _raw: r._body }; } }

const checks = [];
function check(name, cond, extra) { checks.push({ name, ok: !!cond }); console.log((cond ? 'PASS' : 'FAIL') + '  ' + name + (extra ? '  | ' + extra : '')); }

// 1. 机器自检
let d = await gj('/kg/acceptance?x=1');
check('acceptance 存在且 status=PASS', d.ok === true && d.status === 'PASS', 'status=' + d.status);
check('acceptance 红线指标全 0', d.metrics && d.metrics.nav_links_with_fact_field === 0 && d.metrics.nonnav_missing_provenance === 0 && d.metrics.links_automatic_inference_true === 0 && d.metrics.links_authoritative_release_true === 0 && d.metrics.study_claims_promoted === 0);
check('graph counts 150/195/20', d.counts && d.counts.nodes === 150 && d.counts.links === 195 && d.counts.sources === 20, JSON.stringify(d.counts && d.counts.kinds));
check('release 非权威', d.release === 'REFERENCE_EXPLORER_NOT_AUTHORITATIVE');

// 2. 主题 / 检索 / 图谱
d = await gj('/kg/topics?x=1');
check('七大主题', Array.isArray(d.topics) && d.topics.length === 7 && d.topics[0].label === '种质资源' && d.topics[6].label === '科研应用');
d = await gj('/kg/graph?x=1');
const E = d.links || [];
const navFact = E.filter((e) => e.kind === 'navigation' && (e.source_id || e.statement)).length;
const nonnavMissing = E.filter((e) => e.kind !== 'navigation' && (!e.source_id || !e.statement || !e.limitations)).length;
check('导航边非事实', navFact === 0, 'navFact=' + navFact);
check('非导航边证据齐备', nonnavMissing === 0, 'missing=' + nonnavMissing);
d = await gj('/kg/search?q=HcrVf2&x=1');
check('search HcrVf2 有命中', Array.isArray(d.hits) && d.hits.length >= 1);

// 3. 对象 / 连接 / 上下文
d = await gj('/kg/object?id=paper:PMC11165477');
check('object paper dynamic_capable=true', d.ok === true && d.dynamic_capable === true);
check('object 关系带 scientific_status', Array.isArray(d.relations) && d.relations.every((x) => !!x.scientific_status));
d = await gj('/kg/object?id=gdr:TITA');
check('object gdr:TITA dynamic_capable=false', d.ok === true && d.dynamic_capable === false);
d = await gj('/kg/link?id=E0148');
check('link E0148 study+pending_study_claim+证据字段', d.ok === true && d.link.kind === 'study' && d.scientific_status === 'pending_study_claim' && !!d.link.statement && !!d.link.limitations && !!d.link.scope);
d = await gj('/kg/neighbor?id=root&depth=1&limit=50&x=1');
check('neighbor root 有节点与边', Array.isArray(d.nodes) && d.nodes.length > 0 && Array.isArray(d.links) && d.links.length > 0, 'n=' + (d.nodes || []).length);
d = await gj('/kg/context?link=E0148&x=1');
check('context 未连宿主+无自动跨claim推断', d.ok === true && d.context.host_action_dispatch === 'not_connected' && d.context.automatic_cross_claim_inference === false);

// 4. 动态邻居（显式映射）
d = await gj('/kg/dynamic_neighbors?id=paper:PMC11165477');
check('dynamic paper status=OK 且有节点', d.ok === true && d.status === 'OK' && (d.nodes || []).length > 0, 'n=' + (d.nodes || []).length);
check('dynamic 边均为弱库证据且带限制/非权威', (d.links || []).every((e) => e.kind === 'dynamic_sqlite' && !!e.limitations && e.authoritative_release === false && e.automatic_inference === false));
d = await gj('/kg/dynamic_neighbors?id=paper:PMC4783375');
check('未登记论文→NO_EXPLICIT_MAPPING', d.status === 'NO_EXPLICIT_MAPPING' && (d.nodes || []).length === 0);
d = await gj('/kg/dynamic_neighbors?id=gdr:TITA');
check('gdr:TITA→NO_EXPLICIT_MAPPING', d.status === 'NO_EXPLICIT_MAPPING');

// 5. 本地同名词条检索（候选）
d = await gj('/kg/local_search?q=' + encodeURIComponent('fruit firmness') + '&x=1');
check('local_search fruit firmness gdr_qtl.count>900', d.ok === true && d.gdr_qtl && d.gdr_qtl.count > 900, 'count=' + (d.gdr_qtl && d.gdr_qtl.count));
d = await gj('/kg/local_search?q=' + encodeURIComponent('malic acid content') + '&x=1');
check('local_search malic acid content count>100', d.ok === true && d.gdr_qtl && d.gdr_qtl.count > 100, 'count=' + (d.gdr_qtl && d.gdr_qtl.count));

// 6. 映射清单 / 页面注入
d = await gj('/kg/map?x=1');
check('map 7 篇显式映射', d.ok === true && Object.keys(d.map || {}).length === 7);
d = await gj('/kg/dynamic_capability?x=1');
check('dynamic_capability=7 paper', d.entries === 7 && d.by_type && d.by_type.paper === 7);
let r = await get('/kg/page');
check('/kg/page 200 且注入完整', r.statusCode === 200 && r._body.length > 200000 && r._body.indexOf('提交给 Harness Agent') >= 0 && r._body.indexOf('tryDynDoc') >= 0 && r._body.indexOf('"schema_version"') >= 0 && r._body.indexOf('__GRAPH__') < 0, 'len=' + r._body.length);

const pass = checks.filter((c) => c.ok).length;
console.log('\n== ' + pass + '/' + checks.length + ' passed ==');
if (pass !== checks.length) { console.log('FAILED:', checks.filter((c) => !c.ok).map((c) => c.name).join(' ; ')); }
process.exit(pass === checks.length ? 0 : 1);
