// OntBreeding v2.0 — Host half.
//
// Registers ONE same-origin HTTP prefix route on the Harness `webServer`
// (browser calls only the same-origin gateway; no second Python service, no
// second agent loop). The route serves read-only JSON derived from the local
// authoritative pack (pack_publish), the materialized served graph payload
// (the same 233-node/412-edge graph the old UI rendered, generated from
// ontlib.open_pack), and the downloaded asset bundle, plus a thin bridge that
// lets the Research view hand a question to the already registered ontbreed
// kernel tools (ont_task / ont_search) through the host tool registry — the
// same tools the agent uses; no model call happens here.
//
// Discipline (design §1/§3/§10): the Harness stays the only Agent Controller.
// This plugin holds no model key, calls no model provider API, and never
// writes to the authoritative store.

import { readFileSync, existsSync, statSync, readdirSync, writeFileSync, renameSync, appendFileSync } from 'node:fs';
import { join } from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { serveP7R } from './network_runtime/p7r_recovery.mjs';
import { dispatchLocal, contractTool, planValidationTool, localGate } from './workbench_runtime/p7b5b_dispatch.mjs';
import { serveProductLive } from './workbench_runtime/product_live.mjs';
import { dispatchCycle, inspectCycleSession } from './workbench_runtime/p7b5b2_cycle.mjs';

const __dirname = fileURLToPath(new URL('.', import.meta.url));

const PREFIX = '/plugin/ontbreed-v2';
const QUERY_SCRIPT = fileURLToPath(new URL('./data-query.py', import.meta.url));
const SUBGRAPH_SCRIPT = fileURLToPath(new URL('./engine/subgraph_relations.py', import.meta.url));
const DYNAMIC_NETWORK = fileURLToPath(new URL('./network_runtime/dynamic_network.py', import.meta.url));
const PHENO_ACTIONS_SCRIPT = fileURLToPath(new URL('./engine/phenotype_actions.py', import.meta.url));
const PRODUCTION_ADAPTER = fileURLToPath(new URL('./network_runtime/production_adapter.py', import.meta.url));
const BINDINGS_LOCAL = fileURLToPath(new URL('./breeding_runtime/bindings.local.json', import.meta.url));
const BINDINGS_TEMPLATE = fileURLToPath(new URL('./breeding_runtime/bindings.template.json', import.meta.url));
const ROUTE_MAPPINGS_LOCAL = fileURLToPath(new URL('./breeding_runtime/route_mappings.local.json', import.meta.url));
const ROUTE_MAPPINGS_TEMPLATE = fileURLToPath(new URL('./breeding_runtime/route_mappings.template.json', import.meta.url));
const BINDINGS_PATH = existsSync(BINDINGS_LOCAL) ? BINDINGS_LOCAL : BINDINGS_TEMPLATE;
const ROUTE_MAPPINGS_PATH = existsSync(ROUTE_MAPPINGS_LOCAL) ? ROUTE_MAPPINGS_LOCAL : ROUTE_MAPPINGS_TEMPLATE;
const TOOL_STATUS = { registered: [], errors: [] };
const PLUGIN_DIR = fileURLToPath(new URL('.', import.meta.url)).replace(/[\\/]$/, '');

let PY_CACHE = null;

function detectPython(explicit) {
  if (explicit) return explicit;
  if (PY_CACHE) return PY_CACHE;
  const venv = join(PLUGIN_DIR,'.venv',process.platform === 'win32'?'Scripts/python.exe':'bin/python');
  if (existsSync(venv)) { const check=spawnSync(venv,['--version'],{timeout:8000}); if(check.status===0){PY_CACHE=venv;return venv;} }
  const tries = process.platform === 'win32'
    ? [['python', ['--version']], ['py', ['-3', '--version']], ['python3', ['--version']]]
    : [['python3', ['--version']], ['python', ['--version']]];
  if (process.env.ONTBREED_PYTHON) tries.unshift([process.env.ONTBREED_PYTHON, ['--version']]);
  for (const [exe, args] of tries) {
    try {
      const r = spawnSync(exe, args, { timeout: 8000 });
      if (r && r.status === 0) { PY_CACHE = exe; return exe; }
    } catch { /* try next */ }
  }
  PY_CACHE = process.platform === 'win32' ? 'py' : 'python3';
  return PY_CACHE;
}

function defaultUserDb() {
  // User data lives outside the plugin tree so plugin upgrade/uninstall cannot delete it.
  if (process.platform === 'win32') {
    const base = process.env.LOCALAPPDATA || join(process.env.USERPROFILE || '', 'AppData', 'Local');
    return join(base, 'OntBreeding', 'ontbreed.sqlite');
  }
  return join(process.env.HOME || '', 'OntBreeding', 'ontbreed.sqlite');
}

function resolveConfig(config) {
  const c = config || {};
  const fromFile = (rel) => join(PLUGIN_DIR, rel);
  const pick = (candidates, fallback) => candidates.find((p) => p && existsSync(p)) || fallback;
  const explicit = (...vals) => vals.find((v) => typeof v === 'string' && v.length > 0);
  const repoDir = explicit(c.repoDir, process.env.ONTBREED_REPO) || PLUGIN_DIR;
  const assetsDir = explicit(c.assetsDir, process.env.ONTBREED_ASSETS)
    || pick([fromFile('assets'), join(PLUGIN_DIR, '..', 'downloads', 'fruit-breeding-assets')], fromFile('assets'));
  const packDir = c.packDir || 'pack_publish';
  const graphFile = explicit(c.graphFile, process.env.ONTBREED_GRAPH_FILE)
    || pick([fromFile(join(packDir, 'graph-data.js')),
             join(repoDir, 'plugin', 'ui-ontbreed', 'lib', 'graph-data.js')],
            fromFile(join(packDir, 'graph-data.js')));
  const dataDb = explicit(c.dataDb, process.env.ONTBREED_DATA_DB, process.env.ONTBREED_DB)
    || defaultUserDb();
  const rawDir = explicit(c.rawDir, process.env.ONTBREED_RAW) || join(assetsDir, 'raw');
  const pythonExe = detectPython(explicit(c.pythonExe, process.env.ONTBREED_PYTHON));
  return { repoDir, assetsDir, packDir, packPath: join(repoDir, packDir), graphFile, dataDb, rawDir, pythonExe };
}

// ---------------------------------------------------------------------------
// small io helpers
// ---------------------------------------------------------------------------
function readText(p) { return readFileSync(p, 'utf8'); }
function readJson(p) { return JSON.parse(readText(p)); }
function readJsonl(p) {
  if (!existsSync(p)) return [];
  const out = [];
  for (const line of readText(p).split(/\r?\n/)) {
    const s = line.trim();
    if (!s) continue;
    try { out.push(JSON.parse(s)); } catch { /* skip malformed */ }
  }
  return out;
}
function cleanScalar(s) {
  let v = String(s).trim();
  if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) v = v.slice(1, -1);
  return v;
}

// Tolerant YAML summarizer (rules.yaml / procedures/*.yaml / datasets.yaml):
// one summary record per `id:` with a title line + a few scalar fields. It does
// not model full YAML; it is a browse index over the human-readable source.
function summarizeYaml(text, titleKeys) {
  const titleRe = new RegExp('^\\s*(' + (titleKeys || ['goal', 'rationale', 'label_zh', 'note', 'description']).join('|') + '):\\s*(.+?)\\s*$');
  const items = [];
  let cur = null;
  for (const raw of text.split(/\r?\n/)) {
    let m;
    if ((m = raw.match(/^\s*-\s+id:\s*(.+?)\s*$/)) || (m = raw.match(/^\s*id:\s*(.+?)\s*$/))) {
      if (cur) items.push(cur);
      cur = { id: cleanScalar(m[1]) };
      continue;
    }
    if (!cur) continue;
    if (!cur.title && (m = raw.match(titleRe))) { cur.title = cleanScalar(m[2]); continue; }
    if ((m = raw.match(/^\s{2,}(state|status|kind|access|n_records|action_level|type):\s*(.+?)\s*$/)) && cur[m[1]] === undefined) {
      cur[m[1]] = cleanScalar(m[2]);
    }
  }
  if (cur) items.push(cur);
  return items;
}

function listFiles(dir, limit) {
  if (!existsSync(dir)) return [];
  let ents;
  try { ents = readdirSync(dir, { withFileTypes: true }); } catch { return []; }
  const files = [];
  for (const e of ents) {
    if (!e.isFile()) continue;
    const p = join(dir, e.name);
    let bytes = 0;
    try { bytes = statSync(p).size; } catch {}
    files.push({ name: e.name, bytes });
    if (limit && files.length >= limit) break;
  }
  files.sort((a, b) => b.bytes - a.bytes);
  return files;
}

function dirBytes(dir) {
  if (!existsSync(dir)) return { files: 0, bytes: 0 };
  let files = 0, bytes = 0;
  try {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      const p = join(dir, e.name);
      if (e.isFile()) { files++; try { bytes += statSync(p).size; } catch {} }
      else if (e.isDirectory()) { const d = dirBytes(p); files += d.files; bytes += d.bytes; }
    }
  } catch {}
  return { files, bytes };
}

function normalizeNode(n) {
  const type = n.type || n.k || n._kind || n.kind;
  return {
    id: n.id,
    k: type,
    l: n.label_zh || n.l || n.label_en || n.le || n.id,
    le: n.label_en || n.le,
    def: n.definition || n.def,
    pb: n.status === 'published' || n.pb === true,
    st: n.status,
    se: n.state,
    nx: typeof n.nx === 'number' ? n.nx : undefined,
    ny: typeof n.ny === 'number' ? n.ny : undefined,
  };
}
function normalizeEdge(e) {
  if (Array.isArray(e)) return e.length >= 3 ? { s: e[0], p: e[1], o: e[2] } : null;
  if (e && e.s && e.p && e.o) return { s: e.s, p: e.p, o: e.o, condition: e.condition, note: e.note, scope: e.scope };
  return null;
}

// ---------------------------------------------------------------------------
// state (lazy, cached)
// ---------------------------------------------------------------------------
// Heuristic parser for rules/rules.yaml → causal rule records (when / scope /
// then.prefer | combine_with | optional_combine_with / state / status). Enough
// to build a causal RULE layer over the graph without a full YAML engine.
const RULE_ITEM_RE = /^(method|technique|outcome|role|trait|data|map|proc|task|generation|population|constraint|crop):/;
function parseRules(text) {
  const rules = [];
  let cur = null, section = null, sub = null;
  const push = (arr, v) => { if (v && RULE_ITEM_RE.test(v)) arr.push(v); };
  for (const line of text.split(/\r?\n/)) {
    let m;
    if ((m = line.match(/^-\s+id:\s*(rule:\S+)\s*$/))) {
      if (cur) rules.push(cur);
      cur = { id: m[1], when: {}, prefer: [], combine_with: [], optional_combine_with: [], tasks: [], state: null, status: null, title: null };
      section = null; sub = null; continue;
    }
    if (!cur) continue;
    if ((m = line.match(/^\s{2}([a-z_]+):\s*(.*)$/))) {
      const key = m[1], val = m[2].trim();
      if (key === 'when') { section = 'when'; sub = null; continue; }
      if (key === 'then') { section = 'then'; sub = null; continue; }
      if (key === 'scope') { section = 'scope'; sub = null; continue; }
      if (key === 'decision_variants') { section = 'variants'; sub = null; continue; }
      if (key === 'rationale') { if (val && !cur.title) cur.title = val; continue; }
      if (key === 'state') { cur.state = val; continue; }
      if (key === 'status') { cur.status = val; continue; }
      if (section === 'when' && val) { cur.when[key] = val; continue; }
      continue;
    }
    if ((m = line.match(/^\s{4,}([a-z_]+):\s*(.*)$/))) {
      const key = m[1], val = m[2].trim();
      if (key === 'prefer') { sub = 'prefer'; continue; }
      if (key === 'combine_with') { sub = 'combine_with'; continue; }
      if (key === 'optional_combine_with') { sub = 'optional_combine_with'; continue; }
      if (key === 'tasks') { sub = 'tasks'; continue; }
      if (section === 'when' && val) { cur.when[key] = val; continue; }
      continue;
    }
    if ((m = line.match(/^\s*-\s+(\S+)\s*$/))) {
      const item = m[1];
      if (sub === 'prefer') push(cur.prefer, item);
      else if (sub === 'combine_with') push(cur.combine_with, item);
      else if (sub === 'optional_combine_with') push(cur.optional_combine_with, item);
      else if (sub === 'tasks') push(cur.tasks, item);
      continue;
    }
  }
  if (cur) rules.push(cur);
  return rules.filter((r) => r.id && r.id.startsWith('rule:'));
}

function buildRuleLayer(rules, nodeIds) {
  const nodes = [], edges = [];
  const short = (s) => { s = String(s || ''); const cut = s.indexOf('——'); return cut > 0 ? s.slice(0, cut) : (s.length > 42 ? s.slice(0, 42) + '…' : s); };
  for (const r of rules) {
    nodes.push({ id: r.id, k: 'rule', l: r.title ? short(r.title) : r.id, def: r.title || null, pb: r.status === 'published' });
    const add = (p, target) => { if (nodeIds.has(target)) edges.push({ s: r.id, p, o: target, kind: 'rule', status: r.status, scope: r.tasks }); };
    r.prefer.forEach((t) => add('prefer', t));
    r.combine_with.forEach((t) => add('combineWith', t));
    r.optional_combine_with.forEach((t) => add('optionalCombine', t));
    r.tasks.forEach((t) => add('scopedTo', t));
  }
  return { nodes, edges };
}

function createState(config) {
  const cfg = resolveConfig(config);
  const cache = {};
  const memo = (key, fn) => { if (!(key in cache)) cache[key] = fn(); return cache[key]; };

  function loadPack() {
    const dir = cfg.packPath;
    const manifest = existsSync(join(dir, 'manifest.json')) ? readJson(join(dir, 'manifest.json')) : {};
    const kbDir = join(dir, 'kb');
    const kb = (name) => (existsSync(join(kbDir, name + '.jsonl')) ? readJsonl(join(kbDir, name + '.jsonl')) : []);
    return {
      dir, manifest,
      concepts: kb('concepts'), methods: kb('methods'), traits: kb('traits'),
      mappings: kb('mappings'), routeEligibility: kb('route_eligibility'),
      sources: existsSync(join(dir, 'evidence', 'sources.jsonl')) ? readJsonl(join(dir, 'evidence', 'sources.jsonl')) : [],
      coverage: existsSync(join(dir, 'coverage', 'baseline.json')) ? readJson(join(dir, 'coverage', 'baseline.json')) : {},
      gaps: existsSync(join(dir, 'data', 'gaps.jsonl')) ? readJsonl(join(dir, 'data', 'gaps.jsonl')) : [],
    };
  }

  function loadGraph() {
    let meta = {}, kindColors = {}, coreKinds = [], nodes = [], edges = [], source = cfg.packPath;
    const gp = cfg.graphFile;
    if (gp && existsSync(gp)) {
      try {
        const txt = readText(gp);
        const marker = 'window.__ONTBREED_GRAPH__ =';
        const i = txt.indexOf(marker);
        if (i >= 0) {
          let rest = txt.slice(i + marker.length);
          const endMarker = '\nwindow.__ONTBREED_DEVPACK__';
          const e = rest.indexOf(endMarker);
          if (e >= 0) rest = rest.slice(0, e);
          rest = rest.trim();
          if (rest.endsWith(';')) rest = rest.slice(0, -1);
          const payload = JSON.parse(rest);
          meta = payload.meta || {};
          kindColors = payload.kindColors || {};
          coreKinds = payload.coreKinds || [];
          nodes = (payload.nodes || []).map(normalizeNode);
          edges = (payload.edges || []).map(normalizeEdge).filter(Boolean);
          source = gp;
        }
      } catch { nodes = []; edges = []; }
    }
    if (!nodes.length) {
      const sub = existsSync(join(cfg.packPath, 'subgraph.json')) ? readJson(join(cfg.packPath, 'subgraph.json')) : {};
      const rawNodes = sub.nodes;
      const arr = Array.isArray(rawNodes) ? rawNodes : (rawNodes ? Object.values(rawNodes) : []);
      const rawEdges = sub.edges;
      const earr = Array.isArray(rawEdges) ? rawEdges : (rawEdges ? Object.values(rawEdges) : []);
      nodes = arr.map(normalizeNode).filter((n) => n.id);
      edges = earr.map(normalizeEdge).filter(Boolean);
      meta = { kind: 'fallback-skeleton', source: cfg.packPath };
      source = cfg.packPath;
    }
    // causal RULE layer (rules.yaml: when → then.prefer[method]) merged in
    try {
      const rp = join(cfg.packPath, 'rules', 'rules.yaml');
      if (existsSync(rp)) {
        const rules = parseRules(readText(rp));
        const nodeIds = new Set(nodes.map((n) => n.id));
        const rl = buildRuleLayer(rules, nodeIds);
        const byId = new Map();
        nodes.forEach((n) => byId.set(n.id, n));
        rl.nodes.forEach((n) => { if (!byId.has(n.id)) byId.set(n.id, n); });
        nodes = Array.from(byId.values());
        const seen = new Set();
        edges.forEach((e) => seen.add(e.s + '|' + e.p + '|' + e.o));
        rl.edges.forEach((e) => { const k = e.s + '|' + e.p + '|' + e.o; if (!seen.has(k)) { seen.add(k); edges.push(e); } });
      }
    } catch { /* optional rule layer */ }
    meta = Object.assign({}, meta, { n_nodes: nodes.length, n_edges: edges.length });
    return { meta, kindColors, coreKinds, nodes, edges, source };
  }

  const pack = () => memo('pack', loadPack);
  const graph = () => memo('graph', loadGraph);

  const ontologyIndex = () => memo('oi', () => {
    const p = join(cfg.assetsDir, 'index', 'ontology_index.json');
    if (!existsSync(p)) return { terms: {} };
    const obj = readJson(p);
    return obj && obj.terms ? obj : { terms: obj || {} };
  });

  const rules = () => memo('rules', () => {
    const p = join(cfg.packPath, 'rules', 'rules.yaml');
    if (!existsSync(p)) return [];
    return summarizeYaml(readText(p), ['rationale', 'goal', 'note']).filter((r) => String(r.id || '').startsWith('rule:'));
  });

  const procedures = () => memo('procedures', () => {
    const dir = join(cfg.packPath, 'procedures');
    if (!existsSync(dir)) return [];
    const out = [];
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      if (!e.isFile() || !e.name.endsWith('.yaml')) continue;
      for (const it of summarizeYaml(readText(join(dir, e.name)), ['goal', 'note'])) {
        if (!String(it.id || '').startsWith('proc:')) continue; // skip nested step ids
        it.file = e.name; out.push(it);
      }
    }
    return out;
  });

  const datasets = () => memo('datasets', () => {
    const p = join(cfg.packPath, 'data', 'datasets.yaml');
    const items = existsSync(p) ? summarizeYaml(readText(p), ['label_zh', 'label_en', 'note']) : [];
    return items.filter((d) => d.id && d.id !== 'datasets');
  });

  const gdrFiles = () => listFiles(join(cfg.assetsDir, 'raw', 'gdr'));

  function assetReport() {
    const assets = cfg.assetsDir;
    const rawDir = join(assets, 'raw');
    const rawGroups = [];
    if (existsSync(rawDir)) {
      for (const e of readdirSync(rawDir, { withFileTypes: true })) {
        if (e.isDirectory()) { const g = dirBytes(join(rawDir, e.name)); rawGroups.push({ name: e.name, files: g.files, bytes: g.bytes }); }
      }
    }
    rawGroups.sort((a, b) => b.bytes - a.bytes);
    const rawTree = [];
    if (existsSync(rawDir)) {
      for (const e of readdirSync(rawDir, { withFileTypes: true })) {
        if (!e.isDirectory()) continue;
        const files = listFiles(join(rawDir, e.name)).map((f) => ({ name: f.name, bytes: f.bytes }));
        rawTree.push({ group: e.name, files, bytes: files.reduce((s, f) => s + f.bytes, 0) });
      }
      rawTree.sort((a, b) => b.bytes - a.bytes);
    }
    const papersDir = join(assets, 'papers', 'user-materials');
    const paperGroups = [];
    for (const sub of ['markdown', 'pdf']) paperGroups.push({ name: sub, files: listFiles(join(papersDir, sub)).length });
    const gdr = gdrFiles();
    return {
      assetsDir: assets,
      gdr: { files: gdr, totalBytes: gdr.reduce((s, f) => s + f.bytes, 0), total: gdr.length },
      rawGroups, rawTree,
      genesys: listFiles(join(rawDir, 'genesys')),
      mapping: listFiles(join(assets, 'mapping')),
      index: listFiles(join(assets, 'index')),
      papers: paperGroups,
    };
  }

  function dataSources() {
    const gdr = gdrFiles();
    const gdrPresent = gdr.length > 0;
    const has = (name) => gdr.some((f) => f.name.includes(name));
    const genesys = listFiles(join(cfg.assetsDir, 'raw', 'genesys'));
    const genesysPresent = genesys.length > 0;
    return [
      { id: 'GDR', name: 'GDR (Rosaceae)', priority: 'P1', status: gdrPresent ? 'partial_downloaded' : 'not_connected',
        detail: gdrPresent ? 'GDDH13 v1.1 注释 + 480K SNP + marker 全表 + QTL/GWAS + 种质 passport 已下载本地；BIMS 表型/组装 FASTA 按需。' : '未接入',
        present: { gene_models: has('gene_models'), snps_480k: has('480K_snp') || has('9K_SNP'), markers: has('gdr_markers'), qtl_gwas: has('qtl') || has('gwas'), germplasm: has('germplasm'), mrna: has('mrna'), prot: has('prot') },
        files: gdr.map((f) => ({ name: f.name, bytes: f.bytes })) },
      { id: 'Genesys', name: 'Genesys (PGR)', priority: 'P1', status: genesysPresent ? 'passport_tables_local' : 'credentials_pending',
        detail: genesysPresent ? '已本地导出各属 passport 表（苹果属/栽培苹果/葡萄属/李属/梨属/柑橘/草莓/悬钩子/香蕉/果树组，见 raw/genesys）；在线 API 走 OAuth2 client credentials，本插件不硬编码凭据。' : '账号已登记；官方走 OAuth2 client credentials（client_id/secret 换 token），本插件不硬编码凭据，需在宿主配置 secret ref 后再接入 /api/v2/acn/filter。',
        files: genesys.map((f) => ({ name: f.name, bytes: f.bytes })) },
      { id: 'NCBI', name: 'NCBI E-utilities / Datasets', priority: 'P1', status: 'api_available',
        detail: '公开 E-utilities；运行时按需调用，不在插件内整库下载。' },
      { id: 'EuropePMC', name: 'Europe PMC', priority: 'P0', status: 'via_host_tool',
        detail: '文献发现/正文获取走宿主已注册的 ont_search_papers / ont_read_paper 工具；发现≠证据，正文需 locator+quote 校验。' },
      { id: 'Crossref', name: 'Crossref', priority: 'P0', status: 'api_available',
        detail: 'DOI 元数据校正；公共 REST，运行时按需调用。' },
    ];
  }

  return { cfg, pack, graph, ontologyIndex, rules, procedures, datasets, assetReport, dataSources, gdrFiles };
}

// ---------------------------------------------------------------------------
// response + body helpers
// ---------------------------------------------------------------------------
function send(res, code, obj) {
  try {
    const s = JSON.stringify(obj);
    res.statusCode = code;
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    res.end(s);
  } catch { try { res.statusCode = 500; res.end('{"ok":false,"error":"serialize"}'); } catch {} }
}

function sendFile(res, file, type) {
  try {
    const buf = readFileSync(file);
    res.statusCode = 200;
    res.setHeader('Content-Type', type || 'text/html; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    res.end(buf);
  } catch (e) {
    send(res, 500, { ok: false, error: 'file_read', file: String(file), message: String(e) });
  }
}

// Restore the "lock current node → ask Agent" bridge. The runtime pages already
// expose a read-only context(id/edge) builder; this injects one explicit button
// that posts that context to the embedding OntBreeding workbench. It never
// dispatches an action and never writes data.
function sendHtmlWithAgentBridge(res, file, source, ctxCall) {
  try {
    let html = readFileSync(file, 'utf8');
    const js = [
      '(function(){',
      'var SRC=' + JSON.stringify(source) + ';',
      'function ctx(){try{if(typeof context==="function")return (' + ctxCall + ');}catch(e){}return null;}',
      'var b=document.createElement("button");b.id="ob-lock-agent";b.textContent="锁定当前节点并问 Agent";',
      'b.style.cssText="position:fixed;right:18px;bottom:18px;z-index:9999;padding:9px 15px;border-radius:8px;border:1px solid #2f6b4f;background:#2f6b4f;color:#fff;font:13px system-ui;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.25)";',
      'var s=document.createElement("div");s.id="ob-lock-status";s.style.cssText="position:fixed;right:18px;bottom:58px;z-index:9999;font:12px system-ui;color:#204c39;background:#fff;padding:3px 8px;border-radius:6px;display:none;border:1px solid #cfe0d6";',
      'function mount(){document.body.appendChild(b);document.body.appendChild(s);}',
      'if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",mount);else mount();',
      'b.onclick=function(){var c=ctx();if(!c){s.textContent="未选中可锁定对象";s.style.display="block";return;}',
      'if(window.parent===window){s.textContent="请从 OntBreeding 工作台的知识分类树/育种机制网络打开（独立页不连接 Agent）";s.style.display="block";return;}',
      'window.parent.postMessage({source:SRC,type:"submit-context",context:{page:location.pathname,url:location.href,context:c}},location.origin);',
      's.textContent="已锁定并提交给工作台 Agent";s.style.display="block";setTimeout(function(){s.style.display="none"},4000);};',
      '})();'
    ].join('');
    html = html.replace(/<\/html>\s*$/i, '<script>' + js + '</script></html>');
    res.statusCode = 200;
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    res.end(html);
  } catch (e) {
    send(res, 500, { ok: false, error: 'file_read', file: String(file), message: String(e) });
  }
}

function readBody(req, limit) {
  const max = limit || 1 << 20;
  return new Promise((resolve) => {
    const chunks = [];
    let n = 0;
    req.on('data', (ch) => {
      const b = Buffer.isBuffer(ch) ? ch : Buffer.from(ch);
      n += b.length;
      if (n > max) { req.destroy(); resolve(''); return; }
      chunks.push(b);
    });
    req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
    req.on('error', () => resolve(''));
  });
}

function contentToText(content) {
  if (!content) return '';
  if (typeof content === 'string') return content;
  if (Array.isArray(content)) return content.map((b) => (b && b.type === 'text' ? b.text : (typeof b === 'string' ? b : ''))).filter(Boolean).join('\n');
  try { return JSON.stringify(content); } catch { return ''; }
}

// MCP tools return their structured payload as a text content block; unwrap it
// to the actual JSON object when possible (keeps the raw object otherwise).
function parseToolValue(val) {
  if (!val || typeof val !== 'object') return val;
  const content = val.content;
  if (content === undefined) return val;
  const blocks = Array.isArray(content) ? content : [{ type: 'text', text: String(content) }];
  for (const b of blocks) {
    if (b && typeof b.text === 'string') {
      const t = b.text.trim();
      if (t && (t[0] === '{' || t[0] === '[')) { try { return JSON.parse(t); } catch { /* keep scanning */ } }
    }
  }
  const joined = blocks.map((b) => (b && b.text) || '').join('\n').trim();
  return joined || val;
}

// ---------------------------------------------------------------------------
// local data engine bridge (P0-B): spawn the deterministic Python query CLI
// over the built SQLite index. No model, no writes; returns real rows.
// UI (/q) and agent tools (ont_find_*) both call runData — one operation, two
// callers (practices.md).
// ---------------------------------------------------------------------------
const NUMERIC = new Set(['limit', 'offset', 'start', 'end']);
function runData(st, payload) {
  const cfg = st.cfg || {};
  if (!cfg.dataDb || !existsSync(cfg.dataDb)) return { ok: false, error: 'data engine not built at ' + cfg.dataDb };
  if (!cfg.pythonExe) return { ok: false, error: 'python not found at ' + cfg.pythonExe };
  const env = Object.assign({}, process.env, { ONTBREED_DB: cfg.dataDb, ONTBREED_RAW: cfg.rawDir || '' });
  const r = spawnSync(cfg.pythonExe, [QUERY_SCRIPT], { input: JSON.stringify(payload || {}), encoding: 'utf8', timeout: 120000, maxBuffer: 128 * 1024 * 1024, env });
  if (r.error) return { ok: false, error: String(r.error.message || r.error) };
  const out = (r.stdout || '').trim();
  if (!out) return { ok: false, error: 'no output', stderr: String(r.stderr || '').slice(0, 600) };
  try { return Object.assign({ ok: true }, JSON.parse(out)); } catch (e) { return { ok: false, error: 'bad json', raw: out.slice(0, 600), stderr: String(r.stderr || '').slice(0, 400) }; }
}
// WP11-K R24: run a read-only scientific engine script (no model, no writes to DB).
function runEngineScript(st, script, payload, extraEnv = {}) {
  const cfg = st.cfg || {};
  if (!cfg.pythonExe) return { ok: false, error: 'python not found at ' + cfg.pythonExe };
  const env = Object.assign({}, process.env, { ONTBREED_DB: cfg.dataDb, ONTBREED_RAW: cfg.rawDir || '', PYTHONIOENCODING: 'utf-8' }, extraEnv);
  const r = spawnSync(cfg.pythonExe, [script], { input: JSON.stringify(payload || {}), encoding: 'utf8', timeout: 120000, maxBuffer: 128 * 1024 * 1024, env });
  if (r.error) return { ok: false, error: String(r.error.message || r.error) };
  const out = (r.stdout || '').trim();
  if (!out) return { ok: false, error: 'no output', stderr: String(r.stderr || '').slice(0, 600) };
  try { return Object.assign({ ok: true }, JSON.parse(out)); } catch (e) { return { ok: false, error: 'bad json', raw: out.slice(0, 600), stderr: String(r.stderr || '').slice(0, 400) }; }
}
function runSubgraph(st) {
  const cfg = st.cfg || {};
  if (!cfg.pythonExe) return { ok: false, error: 'python not found at ' + cfg.pythonExe };
  const env = Object.assign({}, process.env, { ONTBREED_DB: cfg.dataDb, PYTHONIOENCODING: 'utf-8' });
  const r = spawnSync(cfg.pythonExe, [SUBGRAPH_SCRIPT, '--json'], { encoding: 'utf8', timeout: 60000, maxBuffer: 128 * 1024 * 1024, env });
  if (r.error) return { ok: false, error: String(r.error.message || r.error) };
  try { return Object.assign({ ok: true }, JSON.parse((r.stdout || '').trim())); }
  catch (e) { return { ok: false, error: 'bad json', stderr: String(r.stderr || '').slice(0, 500) }; }
}
// WP12 R28: tree/graph/passages are generated from the user's live SQLite
// resources. No prebuilt pack JSON is used and there is no fallback to it.
function runDynamicNetwork(st, op) {
  const cfg = st.cfg || {};
  if (!cfg.pythonExe) return { status: 'BLOCKED', reason: 'python not found', prebuilt_pack_json: false };
  const env = Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' });
  const r = spawnSync(cfg.pythonExe, [DYNAMIC_NETWORK, '--db', cfg.dataDb, '--op', op],
    { encoding: 'utf8', timeout: 60000, maxBuffer: 128 * 1024 * 1024, env });
  const out = (r.stdout || '').trim();
  if (out) {
    try { const j = JSON.parse(out); j.prebuilt_pack_json = false; return j; } catch { /* fall */ }
  }
  return { status: 'BLOCKED', reason: r.error ? String(r.error.message || r.error) : 'dynamic network produced no valid JSON',
    prebuilt_pack_json: false, stderr: String(r.stderr || '').slice(0, 500) };
}
// WP12 R26: read-only production adapter for the decoupled pages. It validates
// a frozen snapshot hash and owner binding config before any query.
function runProductionAdapter(st, op, params = {}) {
  const cfg = st.cfg || {};
  if (!cfg.pythonExe) return { status: 'BLOCKED', reason: 'python not found' };
  const env = Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8',
    ONTBREED_SNAPSHOT_SIDECAR: join(PLUGIN_DIR, 'runtime_cache', 'production_snapshot.verified.json') });
  const r = spawnSync(cfg.pythonExe, [PRODUCTION_ADAPTER, cfg.dataDb, BINDINGS_PATH, op, JSON.stringify(params || {})],
    { encoding: 'utf8', timeout: 60000, maxBuffer: 128 * 1024 * 1024, env });
  const out = (r.stdout || '').trim();
  if (out) { try { return JSON.parse(out); } catch { /* fall through */ } }
  return { status: 'BLOCKED', reason: r.error ? String(r.error.message || r.error) : 'adapter produced no valid JSON', stderr: String(r.stderr || '').slice(0, 500) };
}
// WP12 R27: real cross-resource action over user-installed resources. It refuses
// when either resource is absent; positional overlap is never causality.
function runResourceAction(st, params = {}) {
  const cfg = st.cfg || {};
  const qtl = String(params.qtl_id || '').trim();
  if (!/^GDR:\d+$/.test(qtl)) return { status: 'BLOCKED', reason: 'qtl_id must look like GDR:<row>', positional_candidate_not_causal: true };
  if (!cfg.pythonExe) return { status: 'BLOCKED', reason: 'python not found' };
  const limit = Math.max(1, Math.min(100, Number(params.limit) || 25));
  const env = Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' });
  const r = spawnSync(cfg.pythonExe, ['-m', 'resource_manager', 'action', '--db', cfg.dataDb, '--qtl-id', qtl, '--limit', String(limit)],
    { cwd: PLUGIN_DIR, encoding: 'utf8', timeout: 60000, maxBuffer: 32 * 1024 * 1024, env });
  const out = (r.stdout || '').trim();
  if (out) { try { return JSON.parse(out); } catch { /* fall through */ } }
  return { status: 'BLOCKED', reason: 'resource action failed', stderr: String(r.stderr || '').slice(0, 500), positional_candidate_not_causal: true };
}
function runResourceMarkerAction(st, params = {}) {
  const cfg = st.cfg || {};
  const marker = String(params.marker_id || '').trim();
  if (!/^GDRM:\d+$/.test(marker)) return { status: 'BLOCKED', reason: 'marker_id must look like GDRM:<row>', positional_candidate_not_causal: true };
  if (!cfg.pythonExe) return { status: 'BLOCKED', reason: 'python not found' };
  const limit = Math.max(1, Math.min(100, Number(params.limit) || 25));
  const env = Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' });
  const r = spawnSync(cfg.pythonExe, ['-m', 'resource_manager', 'marker', '--db', cfg.dataDb, '--marker-id', marker, '--limit', String(limit)],
    { cwd: PLUGIN_DIR, encoding: 'utf8', timeout: 60000, maxBuffer: 32 * 1024 * 1024, env });
  const out = (r.stdout || '').trim();
  if (out) { try { return JSON.parse(out); } catch { /* fall through */ } }
  return { status: 'BLOCKED', reason: 'resource marker action failed', stderr: String(r.stderr || '').slice(0, 500), positional_candidate_not_causal: true };
}
function runResourceSequenceAction(st, op, params = {}) {
  const cfg = st.cfg || {};
  if (!cfg.pythonExe) return { status: 'BLOCKED', reason: 'python not found' };
  const env = Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' });
  let args;
  if (op === 'sequence_record') {
    const gene = String(params.gene_id || '').trim();
    const kind = String(params.kind || 'cds').toLowerCase();
    if (!/^[A-Za-z0-9_.-]{3,80}$/.test(gene)) return { status: 'BLOCKED', reason: 'invalid gene_id' };
    if (kind !== 'cds' && kind !== 'protein') return { status: 'BLOCKED', reason: 'kind must be cds or protein' };
    args = ['-m', 'resource_manager', 'sequence', '--db', cfg.dataDb, '--gene-id', gene, '--kind', kind];
  } else if (op === 'genome_region') {
    const chr = String(params.chr || '').trim();
    const start = Number(params.start), end = Number(params.end);
    if (!/^Chr[0-9A-Za-z]+$/.test(chr) || !Number.isInteger(start) || !Number.isInteger(end) || start < 1 || end < start) {
      return { status: 'BLOCKED', reason: 'invalid chr/start/end 1-based interval' };
    }
    args = ['-m', 'resource_manager', 'region', '--db', cfg.dataDb, '--chr', chr, '--start', String(start), '--end', String(end)];
  } else if (op === 'gene_annotations') {
    const gene = String(params.gene_id || '').trim();
    if (!/^[A-Za-z0-9_.-]{3,80}$/.test(gene)) return { status: 'BLOCKED', reason: 'invalid gene_id' };
    args = ['-m', 'resource_manager', 'annotations', '--db', cfg.dataDb, '--gene-id', gene];
  } else return { status: 'BLOCKED', reason: 'unsupported sequence/annotation op' };
  if (params.purpose) args.push('--purpose', String(params.purpose));
  const r = spawnSync(cfg.pythonExe, args,
    { cwd: PLUGIN_DIR, encoding: 'utf8', timeout: 60000, maxBuffer: 64 * 1024 * 1024, env });
  const out = (r.stdout || '').trim();
  if (out) { try { return JSON.parse(out); } catch { /* fall through */ } }
  return { status: 'BLOCKED', reason: 'resource sequence/annotation action failed', stderr: String(r.stderr || '').slice(0, 500) };
}
// WP12 R27: capability manifest from the live SQLite registry. This is not a
// prebuilt JSON and does not certify scientific truth.
function runResourceStatus(st) {
  const cfg = st.cfg || {};
  if (!cfg.pythonExe) return { status: 'BLOCKED', reason: 'python not found' };
  const env = Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' });
  const r = spawnSync(cfg.pythonExe, ['-m', 'resource_manager', 'status', '--db', cfg.dataDb],
    { cwd: PLUGIN_DIR, encoding: 'utf8', timeout: 60000, maxBuffer: 32 * 1024 * 1024, env });
  const out = (r.stdout || '').trim();
  if (out) {
    try {
      const s = JSON.parse(out);
      const caps = {};
      for (const res of s.resources || []) for (const t of res.tables || []) caps[t.table] = t.rows;
      const byId = {};
      for (const res of s.resources || []) byId[res.resource_id] = res;
      const g = byId.gddh13_annotation || {};
      const q = byId.gdr_qtl_apple || {};
      const mk = byId.gddh13_marker || {};
      caps.qtl_interval_gene_query = Boolean(caps.gddh13_gene && caps.apple_qtl &&
        g.assembly_id && q.assembly_id && g.assembly_id === q.assembly_id &&
        g.coordinate_system && q.coordinate_system && g.coordinate_system === q.coordinate_system);
      caps.marker_interval_gene_query = Boolean(caps.gddh13_gene && caps.gdr_marker &&
        g.assembly_id && mk.assembly_id && g.assembly_id === mk.assembly_id &&
        g.coordinate_system && mk.coordinate_system && g.coordinate_system === mk.coordinate_system);
      caps.sequence_record = Boolean(caps.gddh13_cds || caps.gddh13_protein);
      caps.genome_region = Boolean(caps.gddh13_genome_sequence);
      const ip = byId.gddh13_interpro || {}, kg = byId.gddh13_kegg || {};
      caps.gene_annotations = Boolean(caps.gddh13_gene && caps.gene_domain && caps.gene_kegg &&
        g.assembly_id && ip.assembly_id && kg.assembly_id &&
        g.assembly_id === ip.assembly_id && g.assembly_id === kg.assembly_id);
      return { schema: 'ontbreed.resource_manifest/1', status: (s.resources || []).length ? s.status : 'BLOCKED',
        reason: (s.resources || []).length ? undefined : 'no resources registered; run Resource Manager install',
        db: s.db, bytes: s.bytes,
        resources: s.resources || [], capabilities: caps, generated_from: 'sqlite rm_* registry',
        prebuilt_json: false, scientific_truth_certified: false };
    } catch { /* fall through */ }
  }
  return { status: 'BLOCKED', reason: 'resource registry unavailable', stderr: String(r.stderr || '').slice(0, 500) };
}
function resourceTree(st) {
  const m = runResourceStatus(st);
  if (m.status !== 'OK') return m;
  const nodes = [{ id: 'resource-set:active', label: 'OntBreeding 已安装资源', type: 'ResourceSet', description: '来自 SQLite 注册表，不是预构建知识树。' }];
  const links = [];
  for (const r of m.resources || []) {
    const rid = 'resource:' + r.resource_id;
    nodes.push({ id: rid, label: r.resource_id, type: 'Resource', version: r.version, license_status: r.license_status });
    links.push({ id: 'contains:' + r.resource_id, source: 'resource-set:active', target: rid, predicate: '包含资源', kind: 'registry', automatic_inference: false });
    for (const t of r.tables || []) {
      const tid = 'table:' + t.table;
      if (!nodes.some(n => n.id === tid)) nodes.push({ id: tid, label: t.table, type: 'Table', rows: t.rows });
      links.push({ id: 'table:' + r.resource_id + ':' + t.table, source: rid, target: tid, predicate: '写入表', kind: 'schema', automatic_inference: false });
    }
  }
  return { schema: 'ontbreed.resource_tree/1', status: 'OK', db: m.db, nodes, links,
    sources: [{ id: 'sqlite:rm_registry', title: m.db, kind: 'local_database', generated_from: 'rm_resource/rm_table' }],
    generated_from: 'installed resources', prebuilt_json: false, automatic_inference: false, causal_edges: false };
}

const DATA_CACHE = new Map();
function cacheMtime(p) { try { return statSync(p).mtimeMs || 0; } catch { return 0; } }

// R2_10 常驻查询进程：每配置一个长驻 Python worker（JSONL 请求/响应行协议，响应按序配对）。
// worker 启动失败或死亡时 runDataAsync 自动降级为一次性 spawn，行为语义不变。
const WORKERS = new Map(); // key -> {proc, ready, dead, buf, pending: [{payload,resolve,t}]}
function _workerKey(cfg) { return cfg.dataDb + '|' + cfg.pythonExe; }
function _getWorker(st) {
  const cfg = st.cfg || {};
  const key = _workerKey(cfg);
  let w = WORKERS.get(key);
  if (w && !w.dead && w.proc.exitCode === null) return w;
  if (w) { try { w.proc.kill(); } catch {} WORKERS.delete(key); }
  const env = Object.assign({}, process.env, { ONTBREED_DB: cfg.dataDb, ONTBREED_RAW: cfg.rawDir || '', ONTBREED_WORKER: '1' });
  let proc;
  try { proc = spawn(cfg.pythonExe, [QUERY_SCRIPT], { env, stdio: ['pipe', 'pipe', 'pipe'] }); } catch { return null; }
  w = { proc, ready: false, dead: false, buf: '', pending: [] };
  proc.stdout.on('data', (d) => {
    w.buf += d;
    let i;
    while ((i = w.buf.indexOf('\n')) >= 0) {
      const line = w.buf.slice(0, i); w.buf = w.buf.slice(i + 1);
      if (!line.trim()) continue;
      if (!w.ready) { w.ready = true; continue; } // 首行 ready 握手
      const job = w.pending.shift();
      if (!job) continue;
      let val;
      try { val = Object.assign({ ok: true }, JSON.parse(line)); } catch { val = { ok: false, error: 'bad json from worker', raw: line.slice(0, 300) }; }
      val._ms = Date.now() - job.t;
      job.resolve(val);
    }
  });
  proc.stderr.on('data', () => {});
  const failAll = (msg) => { w.dead = true; while (w.pending.length) w.pending.shift().resolve({ ok: false, error: msg }); };
  proc.on('error', () => failAll('worker error'));
  proc.on('close', () => failAll('worker exited'));
  WORKERS.set(key, w);
  return w;
}
function runDataAsync(st, payload) {
  const cfg = st.cfg || {};
  if (!cfg.dataDb || !existsSync(cfg.dataDb)) return Promise.resolve({ ok: false, error: 'data engine not built at ' + cfg.dataDb });
  if (!cfg.pythonExe) return Promise.resolve({ ok: false, error: 'python not found at ' + cfg.pythonExe });
  const mtime = cacheMtime(cfg.dataDb);
  const key = JSON.stringify(payload || {});
  const hit = DATA_CACHE.get(key);
  if (hit && hit.mtime === mtime) return Promise.resolve(Object.assign({}, hit.val, { _cache: 'hit' }));
  const t = Date.now();
  // R2_10：常驻 worker 快路径（请求按入队序发出、响应按序配对；未 ready 时入队等握手 flush）
  const w = _getWorker(st);
  if (w) {
    return new Promise((resolve) => {
      w.pending.push({ payload, resolve, t, sent: false });
      const flush = () => {
        if (w.dead) { while (w.pending.length) { const j = w.pending.shift(); j.resolve({ ok: false, error: 'worker unavailable', _ms: Date.now() - j.t }); } return; }
        if (!w.ready) { setTimeout(flush, 25); return; }
        const failed = [];
        for (const j of w.pending) {
          if (j.sent) continue;
          try { w.proc.stdin.write(JSON.stringify(j.payload || {}) + '\n'); j.sent = true; }
          catch { j.sent = true; failed.push(j); j.resolve({ ok: false, error: 'worker stdin write failed', _ms: Date.now() - j.t }); }
        }
        // 写失败的立即出队，避免占位导致响应配对错位
        if (failed.length) w.pending = w.pending.filter((j) => !failed.includes(j));
        if (w.pending.some((j) => !j.sent)) setTimeout(flush, 25);
      };
      flush();
    }).then((val) => {
      if (val.ok) { if (DATA_CACHE.size > 200) DATA_CACHE.clear(); DATA_CACHE.set(key, { val, mtime }); }
      return val;
    });
  }
  // 降级：一次性 spawn（原路径）
  return new Promise((resolve) => {
    const env = Object.assign({}, process.env, { ONTBREED_DB: cfg.dataDb, ONTBREED_RAW: cfg.rawDir || '' });
    const child = spawn(cfg.pythonExe, [QUERY_SCRIPT], { env });
    let out = '', err = '';
    const finish = (val) => {
      val._ms = Date.now() - t;
      if (val.ok) { if (DATA_CACHE.size > 200) DATA_CACHE.clear(); DATA_CACHE.set(key, { val, mtime }); }
      resolve(val);
    };
    const timer = setTimeout(() => { try { child.kill(); } catch {} }, 120000);
    child.stdout.on('data', (d) => { out += d; });
    child.stderr.on('data', (d) => { err += d; });
    child.on('error', (e) => { clearTimeout(timer); resolve({ ok: false, error: String(e.message || e) }); });
    child.on('close', () => {
      clearTimeout(timer);
      const o = out.trim();
      if (!o) return finish({ ok: false, error: 'no output', stderr: err.slice(0, 600) });
      try { finish(Object.assign({ ok: true }, JSON.parse(o))); } catch (e) { finish({ ok: false, error: 'bad json', raw: o.slice(0, 600), stderr: err.slice(0, 400) }); }
    });
    child.stdin.write(JSON.stringify(payload || {}));
    child.stdin.end();
  });
}
function qPayloadFromSearchParams(query) {
  const payload = {};
  for (const [k, v] of query.entries()) payload[k] = NUMERIC.has(k) ? Number(v) : v;
  return payload;
}
function buildDataTools(st) {
  const tool = (name, description, parameters, run) => ({
    name, description, parameters,
    output: { schema: { type: 'object' }, render: (a, v) => [{ type: 'text', text: JSON.stringify(v) }] },
    execute: async (args) => run(args || {}),
  });
  return [
    tool('ont_find_germplasm', '按名称/品种/别名/机构名检索 GDR 苹果种质护照记录（真实行，分页）。无表型无基因型。',
      { type: 'object', properties: { q: { type: 'string' }, limit: { type: 'integer', default: 20 }, offset: { type: 'integer', default: 0 } }, required: ['q'] },
      (a) => runDataAsync(st, { op: 'germplasm', q: a.q, limit: a.limit, offset: a.offset })),
    tool('ont_get_accession', '按 INSTCODE/ACCENUMB/名称检索 Genesys 种质护照（35 字段）。source 默认 genesys_malus。',
      { type: 'object', properties: { q: { type: 'string' }, source: { type: 'string', default: 'genesys_malus' }, limit: { type: 'integer', default: 20 }, offset: { type: 'integer', default: 0 } }, required: ['q'] },
      (a) => runDataAsync(st, { op: 'accession', q: a.q, source: a.source, limit: a.limit, offset: a.offset })),
    tool('ont_find_gene', '按 GDDH13 基因ID或名称查基因坐标与转录本。name 支持基因符号/功能描述别名（如 ALMT9、MYB、WRKY、malate dehydrogenase），返回 swissprot 最佳同源并按符号精确优先；给符号时请用 chr/坐标核验目标位点。id 或 name 至少给一个。',
      { type: 'object', properties: { id: { type: 'string' }, name: { type: 'string' }, limit: { type: 'integer', default: 20 } }, required: [] },
      (a) => runDataAsync(st, { op: 'gene', id: a.id, name: a.name, limit: a.limit })),
    tool('ont_find_marker', '按标记名或染色体区间查 GDR 真实标记位点（chr=Landmark 如 Chr16，GDDH13 坐标）。',
      { type: 'object', properties: { name: { type: 'string' }, chr: { type: 'string' }, start: { type: 'integer' }, end: { type: 'integer' }, limit: { type: 'integer', default: 20 }, offset: { type: 'integer', default: 0 } }, required: [] },
      (a) => runDataAsync(st, { op: 'marker', name: a.name, chr: a.chr, start: a.start, end: a.end, limit: a.limit, offset: a.offset })),
    tool('ont_find_qtl', '按性状文本+物种查真实 QTL/GWAS 记录。可用 concept 启用本体语义扩展：fruit_acidity（果酸，映射 titratable acidity/malic acid 并排除油酸/棕榈酸等脂肪酸）、fruit_size（果长/果宽/果径/果重）、fruit_firmness（硬度/脆度）、fruit_skin_color（果皮着色/花青素）。',
      { type: 'object', properties: { trait: { type: 'string' }, concept: { type: 'string', enum: ['fruit_acidity', 'fruit_size', 'fruit_firmness', 'fruit_skin_color'] }, organism: { type: 'string' }, limit: { type: 'integer', default: 20 }, offset: { type: 'integer', default: 0 } }, required: [] },
      (a) => runDataAsync(st, { op: 'qtl', trait: a.trait, concept: a.concept, organism: a.organism, limit: a.limit, offset: a.offset })),
    tool('ont_get_sequence', '按转录本/蛋白 ID 取 GDDH13 真实 FASTA 序列（kind: mrna|prot）。',
      { type: 'object', properties: { id: { type: 'string' }, kind: { type: 'string', enum: ['mrna', 'prot'], default: 'mrna' } }, required: ['id'] },
      (a) => runDataAsync(st, { op: 'sequence', id: a.id, kind: a.kind })),
    tool('ont_aggregate_records', '在本地引擎做确定性 SQL 聚合计数（GROUP BY），避免逐页统计。dataset∈gdr_germplasm|gdr_qtl|gdr_marker；group_by 受白名单限制（gdr_qtl: Chromosome / Linkage Group / Location / Trait Category / Dataset / Published Symbol；gdr_marker: Landmark / Genome / Marker Type；gdr_germplasm: Country / Dataset / Cultivar）。gdr_qtl 支持 concept/trait/organism 过滤（fruit_acidity 排除脂肪酸与叶/根等组织）；group_by=Chromosome 按 Location 前缀取染色体（推荐用于“分布在哪些染色体”）。返回每组记录数（≠独立品种数）。',
      { type: 'object', properties: { dataset: { type: 'string', enum: ['gdr_germplasm', 'gdr_qtl', 'gdr_marker'] }, group_by: { type: 'string' }, concept: { type: 'string' }, trait: { type: 'string' }, organism: { type: 'string' } }, required: ['dataset', 'group_by'] },
      (a) => runDataAsync(st, { op: 'aggregate', dataset: a.dataset, group_by: a.group_by, concept: a.concept, trait: a.trait, organism: a.organism })),
    tool('ont_related_records', '给定染色体区间（GDDH13 坐标）返回区间内真实标记与 QTL/GWAS 记录；位置重叠≠因果或同一基因。',
      { type: 'object', properties: { chr: { type: 'string' }, start: { type: 'integer' }, end: { type: 'integer' }, assembly: { type: 'string', default: 'GDDH13' }, organism: { type: 'string' }, limit: { type: 'integer', default: 20 } }, required: ['chr', 'start', 'end'] },
      (a) => runDataAsync(st, { op: 'nearby', chr: a.chr, start: a.start, end: a.end, assembly: a.assembly, organism: a.organism, limit: a.limit })),
    tool('ont_inspect_mapping', '查看版本化语义映射注册表：给定 concept（fruit_acidity/fruit_size/fruit_firmness/fruit_skin_color）返回源字段→本体概念的 mapping_type、解剖范围、限制与审阅状态；用于解释数据连接与排除理由。',
      { type: 'object', properties: { concept: { type: 'string' } }, required: [] },
      (a) => runDataAsync(st, { op: 'mappings', concept: a.concept })),
    tool('ont_resolve', '跨类型解析科研实体（gene/marker/qtl/accession/trait），返回候选与精确度。用户给出 ID、名称或性状词时先用它定位，不要猜类型。',
      { type: 'object', properties: { q: { type: 'string' }, limit: { type: 'integer', default: 8 } }, required: ['q'] },
      (a) => runDataAsync(st, { op: 'resolve', q: a.q, limit: a.limit })),
    tool('ont_entity', '取任意实体的属性与可用关系摘要（type∈gene|marker|qtl|accession|cultivar|domain|pathway|trait_term|method|breeding_method|trait；id 为真实 ID，domain 用 ipr:IPRxxxx，pathway 用 pathway:koxxxxx，trait_term 用 CO_370:xxxxxxx）。method/breeding_method/trait 返回关系边（同 ont_relations / 关系契约），其余返回实体属性摘要。实体不存在返回 UNRESOLVED，不要编造。',
      { type: 'object', properties: { type: { type: 'string', enum: ['gene', 'marker', 'qtl', 'accession', 'cultivar', 'domain', 'pathway', 'trait_term', 'method', 'breeding_method', 'trait'] }, id: { type: 'string' } }, required: ['type', 'id'] },
      (a) => {
        let etype = a.type === 'method' ? 'breeding_method' : a.type;
        const eid = _canonNodeId(a.id || '');
        if (etype === 'breeding_method' || etype === 'trait') return runDataAsync(st, { op: 'relations', type: etype, id: eid });
        return runDataAsync(st, { op: 'entity', type: etype, id: eid });
      }),
    tool('ont_relations', '取某概念/实体的关系边（trait / breeding_method 等；每条边带 source/source_version/evidence_type/generation_method/semantic_status/confidence）。type=method 自动归一为 breeding_method；id 兼容 breed: 前缀。用于解释「A 与 B 是什么关系」及推断边界（overlap≠causal、orthology≠identity 等）。',
      { type: 'object', properties: { type: { type: 'string', enum: ['trait', 'breeding_method', 'method'] }, id: { type: 'string' }, predicate: { type: 'string' }, limit: { type: 'integer', default: 60 } }, required: ['type', 'id'] },
      (a) => { const rtype = a.type === 'method' ? 'breeding_method' : a.type; return runDataAsync(st, { op: 'relations', type: rtype, id: _canonNodeId(a.id || ''), predicate: a.predicate || '', limit: a.limit || 60 }); }),
    tool('ont_entity_graph', '取实体的动态子图（1 跳），每条边带 provenance/source_version/semantic_status。谓词全集：has_transcript/has_sequence/has_homology_annotation/has_domain/annotated_by_go/has_ko/member_of_pathway/has_transcript_structure/cooccurs_with/associates_trait/cites/located_at/belongs_to_taxon/held_by_institute/overlaps_marker_interval/candidate_matches_source_trait。absent_relations 如实说明缺失关系。纪律：homology≠功能同一性，annotation≠功能验证，pathway membership≠因果，cooccurrence≠结论，区间重叠≠同一基因；引用边时必须报 semantic_status 与 provenance。',
      { type: 'object', properties: { type: { type: 'string', enum: ['gene', 'marker', 'qtl', 'accession', 'cultivar', 'domain', 'pathway', 'trait_term'] }, id: { type: 'string' } }, required: ['type', 'id'] },
      (a) => runDataAsync(st, { op: 'entity_graph', type: a.type, id: a.id })),
    tool('ont_region_candidates', '区间→候选基因表（仅 GDDH13 同组装）：chr/start/end 加可选关键词，返回每个基因的可解释分项分数（evidence_qtl/evidence_marker/annotation/keyword/distance）与证据清单。排序为简化规则，非 KnetMiner SDR；候选≠因果；分数仅区间内可比。',
      { type: 'object', properties: { chr: { type: 'string' }, start: { type: 'integer' }, end: { type: 'integer' }, keywords: { type: 'string' }, limit: { type: 'integer', default: 20 } }, required: ['chr', 'start', 'end'] },
      (a) => runDataAsync(st, { op: 'region_candidates', chr: a.chr, start: a.start, end: a.end, keywords: a.keywords, limit: a.limit })),
    tool('ont_paths', '基因中心证据路径（2 跳）：gene→QTL/GWAS→trait→publication；每条边带 semantic_status/provenance。关键词按性状名过滤。路径是证据链不是因果断言。',
      { type: 'object', properties: { id: { type: 'string' }, keywords: { type: 'string' }, limit: { type: 'integer', default: 20 } }, required: ['id'] },
      (a) => runDataAsync(st, { op: 'paths', type: 'gene', id: a.id, keywords: a.keywords, limit: a.limit })),
    tool('ont_fulltext_search', 'WP5-R R07 本地全文检索（Europe PMC OA 合法获取的 297 篇 JATS 全文）：按关键词定位到 段落（locator=PMCID#sec.p）、章节、检出物种与 content_sha256（来源同一性校验）。段落定位非实验结论。',
      { type: 'object', properties: { q: { type: 'string' }, pmcid: { type: 'string' }, limit: { type: 'integer', default: 20 } }, required: ['q'] },
      (a) => runDataAsync(st, { op: 'fulltext_search', q: a.q, pmcid: a.pmcid, limit: a.limit })),
    tool('ont_claims', 'WP5-R R07 科学命题候选：从全文抽取的句级实验观察（functional_test/expression/association），按基因符号或关键词检索；每条含 claim_type、实验标记、基因提及、species_detected（claim_taxon）与 entailment 边界。不自动升级为权威结论；跨物种推广需独立证据。',
      { type: 'object', properties: { q: { type: 'string' }, claim_type: { type: 'string' }, species: { type: 'string' }, limit: { type: 'integer', default: 20 } }, required: ['q'] },
      (a) => runDataAsync(st, { op: 'claims', q: a.q, claim_type: a.claim_type, species: a.species, limit: a.limit })),
    tool('ont_annotations', '查基因功能注释（v2.3 P0 新数据）：InterPro 结构域（has_domain）、InterPro2GO（annotated_by_go）、KEGG 直系同源（has_ko）与通路归属（member_of_pathway）。语义纪律：annotation_not_function（注释非功能验证）、pathway_membership（归属非因果）；KEGG 学术许可（非商用）。',
      { type: 'object', properties: { id: { type: 'string' } }, required: ['id'] },
      (a) => runDataAsync(st, { op: 'annotations', id: a.id })),
    tool('ont_pathways', '列出/搜索 KEGG 通路与本地（GDDH13）成员基因数；q 按通路 ID（如 ko00710）或名称过滤。pathway_membership：归属非因果。',
      { type: 'object', properties: { q: { type: 'string' }, limit: { type: 'integer', default: 50 } }, required: [] },
      (a) => runDataAsync(st, { op: 'pathways', q: a.q, limit: a.limit })),
    tool('ont_literature', 'Europe PMC 摘要/题录级文献共现弱证据：按基因符号、性状词或 PMID 检索。cooccurrence_not_claim：共现≠结论，非全文断言，不能单独作功能或因果证据。',
      { type: 'object', properties: { q: { type: 'string' }, limit: { type: 'integer', default: 20 } }, required: [] },
      (a) => runDataAsync(st, { op: 'literature', q: a.q, limit: a.limit })),
    tool('ont_gene_network', '基因中心合并知识子图（一张图看全证据链）：1 跳实体边（结构域/GO/KEGG 通路/标记/转录本）+ 2 跳证据路径（QTL/GWAS→性状→文献），节点去重、逐边带 semantic_status/provenance，stats 给出按谓词与语义状态的计数。关键词过滤性状；截断会如实警告。合并子图是证据汇编，不是因果断言。',
      { type: 'object', properties: { id: { type: 'string' }, keywords: { type: 'string' } }, required: ['id'] },
      (a) => runDataAsync(st, { op: 'gene_network', id: a.id, keywords: a.keywords })),
    tool('ont_genotype', '查本地已入库的基因型矩阵（gap1）：不给 marker 时返回各数据源样本/标记/调用数概览；给 marker（名或 id）时返回其染色体位置、dosage 分布（homo-A/het/homo-B）与样本示例。dosage 编码 0/1/2；单等位坍缩标记 dosage=NULL 保留 genotype 原文。观测判型≠育种结论。',
      { type: 'object', properties: { marker: { type: 'string' }, dataset: { type: 'string' } }, required: [] },
      (a) => runDataAsync(st, { op: 'genotype', marker: a.marker, dataset: a.dataset })),
    tool('ont_assoc_scan', '单标记关联扫描（gap4）：在本地 genotype_call(dosage) 与 phenotype 上，对同一 accession 集做 allelic-dosage↔表型关联，输出按 p 排序的候选标记+最近基因。association_not_causation：未建模群体结构/kinship、无 LMM；Bonferroni 仅参考，显著命中含结构膨胀，非已验证位点。默认 dataset=vanderzande_8k。',
      { type: 'object', properties: { dataset: { type: 'string', default: 'vanderzande_8k' }, trait: { type: 'string' }, min_n: { type: 'integer', default: 30 }, top: { type: 'integer', default: 15 } }, required: [] },
      (a) => runDataAsync(st, { op: 'assoc_scan', dataset: a.dataset, trait: a.trait, min_n: a.min_n, top: a.top })),
    tool('ont_enrich', '基因列表→GO/KEGG 超几何富集 + 候选基因打分（gap4/gap7 列表入口）：传 genes 数组（用户自有列表）。enrichment_not_cause：过表达=统计富集，非因果/功能验证；背景限有注释基因；GO 无名表只报 go_id；小列表统计力有限。',
      { type: 'object', properties: { genes: { type: 'array', items: { type: 'string' } }, include_transferred: { type: 'boolean', description: '并入 gap5 ortholog_transfer 推断的 GO（默认 false，与原生注释分开）' } }, required: ['genes'] },
      (a) => runDataAsync(st, { op: 'enrich', genes: a.genes, include_transferred: a.include_transferred })),
    tool('ont_expression', '查本地已入库的表达矩阵（gap2）：不给 gene 时返回各数据集样本/基因数概览与最高表达基因；给 gene（GDDH13 基因 id）或 genes 数组时返回其 per-sample 丰度。value 口径依数据集：SRR3384922=salmon TPM(归一化丰度，非原始 count)，gse345841_cpm=GEO featureCounts 的 CPM(文库归一化，≠TPM)；两流程数值不声明可比，单样本观测≠表达结论，同数据集内样本可相对比较。',
      { type: 'object', properties: { gene: { type: 'string' }, genes: { type: 'array', items: { type: 'string' } }, sample: { type: 'string' } }, required: [] },
      (a) => runDataAsync(st, { op: 'expression', gene: a.gene, genes: a.genes, sample: a.sample })),
    tool('ont_workspace', '用户工作区（gap7）：传自有基因列表 genes，一次返回 表达汇总(TPM)+GO/KEGG 富集+可导出表(export_rows)。浏览器"列表分析/批量分析"入口用它。enrichment_not_cause(统计富集非因果)；expression=TPM 观测；组合结果供人工研判，非结论，列表为用户自有输入未声称与参考群体同源。',
      { type: 'object', properties: { genes: { type: 'array', items: { type: 'string' } } }, required: ['genes'] },
      (a) => runDataAsync(st, { op: 'workspace', genes: a.genes })),
  ];
}

// ---------------------------------------------------------------------------
// kernel bridge (Research view -> host tool registry)
// ---------------------------------------------------------------------------
function pickAgent(ctx, sessionId) {
  try {
    const agents = ctx.get && ctx.get('agents');
    if (!agents) return undefined;
    if (sessionId && agents.get) { const a = agents.get(sessionId); if (a) return a; }
    const ini = agents.currentInitiator && agents.currentInitiator();
    if (ini) return ini;
    // never silently choose the first agent; an unbound call stays agentless.
  } catch {}
  return undefined;
}

async function runTool(tools, name, args, agent) {
  try {
    const callId = 'obv2-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
    const res = await tools.execute({ callId, name, arguments: args, agent, signal: new AbortController().signal });
    if (res && res.isError) return { ok: false, error: contentToText(res.content) || 'tool error' };
    return { ok: true, value: res ? res.value : null };
  } catch (e) {
    return { ok: false, error: String((e && e.message) || e) };
  }
}

async function handleAsk(ctx, body) {
  const q = String((body && body.question) || '').trim();
  if (!q) return { ok: false, error: 'empty question' };
  const tools = ctx.get && ctx.get('tools');
  if (!tools) return { ok: false, question: q, kernel: { available: false, reason: 'tools 服务未启用' } };

  const agent = pickAgent(ctx, body && body.sessionId);
  let schemas = [];
  try { schemas = tools.schemas(agent) || []; } catch {}
  if (!schemas.length) { try { schemas = tools.schemas() || []; } catch {} }
  const byRe = (re) => schemas.find((s) => re.test(s.name));

  const taskTool = byRe(/ont_task$/);
  const searchTool = byRe(/ont_search$/);
  const out = { ok: true, question: q, kernel: { available: true, agent: agent ? String(agent.id) : null, tools: { task: taskTool ? taskTool.name : null, search: searchTool ? searchTool.name : null } } };
  if (taskTool) { const tr = await runTool(tools, taskTool.name, { question: q }, agent); out.task = tr.ok ? { ok: true, value: parseToolValue(tr.value) } : tr; }
  if (searchTool) { const sr = await runTool(tools, searchTool.name, { q, limit: 8 }, agent); out.localConcepts = sr.ok ? { ok: true, value: parseToolValue(sr.value) } : sr; }
  if (!taskTool && !searchTool) out.kernel.note = '未在工具注册表找到 ont_task/ont_search；宿主可能未挂载 ontbreed MCP。';
  return out;
}

// ---------------------------------------------------------------------------
// P0-A research closed loop: bind a real host Session, submit the user's
// question as a turn on the user's own Agent (their model/token), stream the
// assistant + tool frames back over SSE, and cancel on disconnect. No model is
// owned here; the Harness Agent Controller does all reasoning (design §1/§10).
// ---------------------------------------------------------------------------
function buildResearchInstruction(q) {
  return [
    '你是 OntBreeding 果树育种科研助手。请直接、完整地回答用户问题，并在答案中给出行内引用编号与“参考文献”（只用真实来源；不确定就明确说明，不要编造 DOI 或结论）。',
    '优先用本地能力：ont_find_qtl / ont_find_marker / ont_find_gene / ont_get_sequence / ont_find_germplasm / ont_get_accession 查真实记录；ont_search / ont_get 查本体概念；ont_search_papers / ont_read_paper 做文献发现与全文（发现≠证据，需正文定位）。',
    '严格区分：统计关联 / 功能证据 / 因果；核实物种与测量是否可比；本地不足再用文献定向补齐；最后指出仍未解决的缺口与成立条件。',
    '只输出科研答案与来源，不要输出内部任务拆解、核心槽或调试信息。',
    '',
    '用户问题：' + q,
  ].join('\n');
}

async function handleResearch(ctx, req, res, body) {
  const sc = (ctx.get && ctx.get('sessionController')) || ctx.sessionController;
  const q = String((body && body.question) || '').trim();
  if (!sc || typeof sc.prompt !== 'function') return send(res, 200, { ok: false, error: 'sessionController 不可用' });
  if (!q) return send(res, 400, { ok: false, error: 'empty question' });

  res.statusCode = 200;
  res.setHeader('Content-Type', 'text/event-stream; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('Connection', 'keep-alive');
  if (res.flushHeaders) { try { res.flushHeaders(); } catch {} }
  const sendEvt = (o) => { try { res.write('data: ' + JSON.stringify(o) + '\n\n'); } catch {} };
  const t0 = Date.now();
  let sessionAt = null, promptAt = null, firstDeltaAt = null, firstToolAt = null, toolCalls = 0, turnCount = 0;
  const toolSpans = []; let pendingTool = null;

  let sessionId = body && body.sessionId ? String(body.sessionId) : null;
  let done = false;
  const ac = new AbortController();
  res.on('close', () => { try { ac.abort(); } catch {} if (sessionId && !done) { try { sc.cancel({ sessionId }); } catch {} } });

  try {
    sendEvt({ t: 'status', msg: '准备宿主研究会话…' });
    if (!sessionId) {
      const cv = await sc.create({});
      sessionId = cv && cv.sessionId ? String(cv.sessionId) : null;
      if (!sessionId) throw new Error('create 未返回 sessionId');
      sendEvt({ t: 'session', sessionId });
    } else {
      sendEvt({ t: 'session', sessionId });
    }
    sessionAt = Date.now();
    sendEvt({ t: 'status', msg: '已绑定宿主 Agent，提交问题…' });

    let answer = '', curTurn = null;
    const consume = (async () => {
      try {
        for await (const fr of sc.follow({ address: { kind: 'session', sessionId }, assistantStream: true }, ac.signal)) {
          if (fr.type === 'assistant-stream') {
            const f = fr.frame;
            if (f && f.type === 'chunk' && f.chunk && f.chunk.type === 'text-delta' && f.chunk.text) { answer += f.chunk.text; if (!firstDeltaAt) firstDeltaAt = Date.now(); sendEvt({ t: 'delta', text: f.chunk.text }); }
            continue;
          }
          if (fr.type !== 'event') continue;
          const ev = fr.event;
          if (!ev) continue;
          if (ev.type === 'turn/start') { curTurn = ev.data.turn; turnCount++; sendEvt({ t: 'status', msg: '推理中…（turn ' + curTurn + '）' }); }
          else if (ev.type === 'tool/call') { toolCalls++; if (!firstToolAt) firstToolAt = Date.now(); pendingTool = { name: ev.data.name, t: Date.now() }; sendEvt({ t: 'tool', name: ev.data.name, args: String(ev.data.arguments || '').slice(0, 300) }); }
          else if (ev.type === 'tool/result') { if (pendingTool) { toolSpans.push({ name: pendingTool.name, ms: Date.now() - pendingTool.t }); pendingTool = null; } sendEvt({ t: 'tool_result', isError: !!ev.data.error }); }
          else if (ev.type === 'assistant/message') { const txt = contentToText(ev.data.message && ev.data.message.content); if (txt) answer = txt; }
          else if (ev.type === 'turn/end') {
            const doneAt = Date.now();
            const timing = {
              session_create_ms: sessionAt ? sessionAt - t0 : null,
              prompt_submit_ms: promptAt ? promptAt - (sessionAt || t0) : null,
              first_token_ms: firstDeltaAt ? firstDeltaAt - (promptAt || t0) : null,
              first_tool_ms: firstToolAt ? firstToolAt - (promptAt || t0) : null,
              tool_calls: toolCalls,
              tool_rounds: turnCount,
              local_tool_ms: toolSpans.reduce((s, x) => s + x.ms, 0),
              total_ms: doneAt - t0,
              tool_spans: toolSpans.slice(0, 40),
            };
            sendEvt({ t: 'done', answer: answer.slice(0, 30000), turn: ev.data.turn, reason: (ev.data.reason && ev.data.reason.kind) || 'completed', timing });
            done = true;
            return;
          }
        }
      } catch (e) { if (!done) sendEvt({ t: 'error', error: String((e && e.message) || e) }); }
    })();

    // let the follow subscription open, then submit the turn on the user's Agent
    await Promise.resolve();
    await sc.prompt({
      requestId: 'obv2-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8),
      sessionId, mode: 'queue',
      content: [{ type: 'text', text: buildResearchInstruction(q) }],
      clientTimeZone: (body && body.tz) || 'Asia/Shanghai',
    }, ac.signal);
    promptAt = Date.now();
    await Promise.race([consume, new Promise((r) => setTimeout(r, 600000))]);
  } catch (e) {
    sendEvt({ t: 'error', error: String((e && e.message) || e) });
  }
  try { res.end(); } catch {}
}

function handleCancel(ctx, body) {
  const sc = (ctx.get && ctx.get('sessionController')) || ctx.sessionController;
  const sid = body && body.sessionId ? String(body.sessionId) : null;
  if (!sc || !sid) return { ok: false, error: '需要 sessionId' };
  try { return { ok: true, value: sc.cancel({ sessionId: sid }) }; } catch (e) { return { ok: false, error: String((e && e.message) || e) }; }
}

// ---------------------------------------------------------------------------
// endpoints
// ---------------------------------------------------------------------------
function shaFile(path) {
  let data = readFileSync(path);
  if (/\.(json|js|mjs|py|yml|yaml|html|css|md|txt|svg|xml)$/i.test(path)) {
    data = Buffer.from(data.toString('utf8').replace(/\r\n/g, '\n').replace(/\n+$/, ''), 'utf8');
  }
  return createHash('sha256').update(data).digest('hex');
}

// Installation self-check: software identity and local resource availability.
// It never upgrades a route to a causal claim and never treats a missing
// resource as a deleted feature.
function runSelfcheck(st) {
  const base = join(PLUGIN_DIR, 'baseline');
  const read = (name) => {
    try { return JSON.parse(readFileSync(join(base, name), 'utf8')); } catch { return null; }
  };
  const release = read('release_manifest.json');
  const feature = read('feature_baseline.json');
  const routes = read('research_routes_baseline.json');
  const actions = read('action_baseline.json');
  if (!release) return { schema: 'ontbreed.selfcheck/1', status: 'BLOCKED', reason: 'baseline missing from installed package' };
  const changed = [];
  for (const item of release.files || []) {
    const p = join(PLUGIN_DIR, item.path);
    let actual = null;
    try { actual = existsSync(p) ? shaFile(p) : null; } catch {}
    if (actual !== item.sha256) changed.push({ path: item.path, expected: item.sha256, actual });
  }
  let featuresActual = 0, routesActual = 0;
  try { featuresActual = JSON.parse(readFileSync(join(PLUGIN_DIR, 'release_audit/feature_inventory.json'), 'utf8')).features.length; } catch {}
  try { routesActual = JSON.parse(readFileSync(join(PLUGIN_DIR, 'release_audit/research_routes.json'), 'utf8')).routes.length; } catch {}
  const expectedFeatures = Number(feature && feature.features_total || 0);
  const expectedRoutes = Number(routes && routes.actual || 19);
  const softwareOk = changed.length === 0 && featuresActual === expectedFeatures && routesActual === expectedRoutes;
  const resource = runResourceStatus(st);
  const resources = resource.status === 'OK' ? (resource.resources || []) : [];
  const missing = resources.length ? [] : ['no ACTIVE resource set in this profile'];
  return {
    schema: 'ontbreed.selfcheck/1',
    status: softwareOk ? (resources.length ? 'SOFTWARE_MATCH_RESOURCES_PRESENT' : 'SOFTWARE_MATCH_DATA_PARTIAL') : 'SOFTWARE_MISMATCH_OR_INCOMPLETE',
    installed_version: (() => { try { return JSON.parse(readFileSync(join(PLUGIN_DIR, 'package.json'), 'utf8')).version; } catch { return null; } })(),
    baseline_version: release.version,
    baseline_git_commit: release.git_commit,
    software: { status: softwareOk ? 'MATCH' : 'MISMATCH_OR_INCOMPLETE', files_checked: (release.files || []).length, changed, features_actual: featuresActual, features_expected: expectedFeatures, routes_actual: routesActual, routes_expected: expectedRoutes, actions_expected: (actions && actions.actions || []).length },
    data: { status: resource.status, resources: resources.map((r) => ({ resource_id: r.resource_id, version: r.version, license_status: r.license_status, tables: r.tables })), missing, note: '资源未安装不等于软件功能被删除；许可与科研语义不受此报告改变。' },
    automatic_inference: false,
    causal_edges: false,
  };
}

function health(st, ctx) {
  const g = st.graph();
  const tools = ctx.get && ctx.get('tools');
  let toolNames = [];
  try { toolNames = (tools.schemas() || []).map((s) => s.name).filter((n) => /ont_/.test(n)); } catch {}
  return {
    ok: true, plugin: 'dsh-ontbreed-v2',
    packPath: st.cfg.packPath, packExists: existsSync(st.cfg.packPath),
    assetsDir: st.cfg.assetsDir, assetsExist: existsSync(st.cfg.assetsDir),
    graphSource: g.source, graphKind: (g.meta && g.meta.kind) || 'skeleton',
    counts: { nodes: g.nodes.length, edges: g.edges.length },
    dataEngine: { db: st.cfg.dataDb, built: existsSync(st.cfg.dataDb), python: existsSync(st.cfg.pythonExe) },
    tools: TOOL_STATUS,
    ontbreedTools: toolNames,
  };
}

function meta(st) {
  const p = st.pack();
  const g = st.graph();
  const m = p.manifest || {};
  const oi = st.ontologyIndex();
  const termCount = oi.terms ? Object.keys(oi.terms).length : 0;
  return {
    pack: {
      id: m.pack_id, version: m.version, schema_version: m.schema_version,
      title_zh: m.title_zh, title_en: m.title_en, license: m.license,
      namespace: m.namespace, owners: m.owners, updated_at: m.updated_at, description: m.description,
    },
    counts: {
      nodes: g.nodes.length, edges: g.edges.length,
      publishable: g.nodes.filter((n) => n.pb).length,
      concepts: p.concepts.length, methods: p.methods.length, traits: p.traits.length,
      mappings: p.mappings.length, routeEligibility: p.routeEligibility.length,
      sources: p.sources.length, rules: st.rules().length, procedures: st.procedures().length,
      datasets: st.datasets().length, ontologyTerms: termCount,
      coverageEntries: (p.coverage && p.coverage.n_entries) || (p.coverage && Array.isArray(p.coverage.entries) ? p.coverage.entries.length : 0),
    },
    graph: { source: g.source, kind: (g.meta && g.meta.kind) || 'skeleton', generated_at: g.meta && g.meta.generated_at, kinds: (g.meta && g.meta.kinds) || [] },
    kindColors: g.kindColors, coreKinds: g.coreKinds,
    dataSources: st.dataSources(),
    generated_at: new Date().toISOString(),
  };
}

async function metaAsync(st) {
  const m = meta(st);
  try {
    const cov = await runDataAsync(st, { op: 'coverage' });
    if (cov && cov.ok && cov.coverage) {
      m.dataCoverage = cov.coverage;
      m.etlStamp = cov.coverage.etl_stamp !== undefined ? cov.coverage.etl_stamp : null;
    } else if (cov && cov.error) {
      m.dataCoverageError = String(cov.error).slice(0, 200);
    }
  } catch (e) { m.dataCoverageError = String((e && e.message) || e).slice(0, 200); }
  return m;
}

function handleMappingReview(body) {
  // 性状映射人工审核（v3.0 WP0-e）：写回 mappings.json，双状态字段对齐 + 审计日志 + 乐观版本检查。
  // 数据模型：mapping_type = 语义匹配类型（EXACT/BROADER/NARROWER/CANDIDATE，永不写 REJECTED）；
  //           review_status = 人工审核状态（approved/rejected/pending），概念展开只读 review_status。
  // 并发纪律：单写者原则；expected_mtime 可选传入（UI 读取时的文件 mtime），不一致说明期间被
  // 其他写者改过，拒绝覆盖以防丢更新。所有变更追加 mappings_audit.jsonl。
  try {
    const id = String(body.mapping_id || '');
    const decision = String(body.decision || '');
    const note = String(body.note || '').slice(0, 400);
    const expectedMtime = body.expected_mtime ? Number(body.expected_mtime) : null;
    if (!id) return { ok: false, error: 'missing mapping_id' };
    if (['approved', 'rejected', 'pending'].indexOf(decision) < 0) return { ok: false, error: 'decision must be approved|rejected|pending' };
    const file = join(__dirname, 'mappings.json');
    const mtimeMs = Math.floor(statSync(file).mtimeMs);
    if (expectedMtime != null && Math.abs(expectedMtime - mtimeMs) > 1) {
      return { ok: false, error: 'version_conflict: mappings.json changed since read (mtime ' + mtimeMs + '); reload and retry' };
    }
    const data = JSON.parse(readFileSync(file, 'utf8'));
    const row = (data.mappings || []).find((r) => r.mapping_id === id);
    if (!row) return { ok: false, error: 'mapping not found: ' + id };
    const oldStatus = row.review_status, oldType = row.mapping_type;
    row.review_status = decision;
    if (decision === 'rejected') row.mapping_type = 'REJECTED';
    else if (oldType === 'REJECTED') row.mapping_type = 'CANDIDATE'; // 撤销拒绝 → 回到候选语义类型
    if (note) row.review_note = note; else delete row.review_note;
    row.reviewed_at = new Date().toISOString();
    row.reviewed_by = 'mapping_review_api';
    const tmp = file + '.tmp';
    writeFileSync(tmp, JSON.stringify(data, null, 2) + '\n', 'utf8');
    renameSync(tmp, file);
    const auditRec = { ts: new Date().toISOString(), mapping_id: id, concept: row.concept, raw_term: row.raw_term,
      from: { review_status: oldStatus, mapping_type: oldType }, to: { review_status: decision, mapping_type: row.mapping_type },
      note: note || undefined, file_mtime_ms: mtimeMs };
    try { appendFileSync(join(__dirname, 'mappings_audit.jsonl'), JSON.stringify(auditRec) + '\n', 'utf8'); } catch (e0) { /* 审计日志失败不阻断审核 */ }
    return { ok: true, mapping_id: id, review_status: decision, mapping_type: row.mapping_type, concept: row.concept, raw_term: row.raw_term, file_mtime_ms: Math.floor(statSync(file).mtimeMs) };
  } catch (e) {
    return { ok: false, error: String((e && e.message) || e) };
  }
}

function graph(st, q) {
  const g = st.graph();
  const kinds = (q.get('kind') || '').split(',').map((s) => s.trim()).filter(Boolean);
  const text = (q.get('q') || '').trim().toLowerCase();
  const limit = Math.min(Number(q.get('limit') || 0) || 0, 800);
  let nodes = g.nodes;
  if (kinds.length) nodes = nodes.filter((n) => kinds.includes(n.k));
  if (text) nodes = nodes.filter((n) => (n.id && n.id.toLowerCase().includes(text)) || (n.l && String(n.l).toLowerCase().includes(text)) || (n.le && String(n.le).toLowerCase().includes(text)) || (n.def && String(n.def).toLowerCase().includes(text)));
  if (limit) nodes = nodes.slice(0, limit);
  const keep = new Set(nodes.map((n) => n.id));
  const edges = (kinds.length || text || limit) ? g.edges.filter((e) => keep.has(e.s) && keep.has(e.o)) : g.edges;
  return { meta: g.meta, kindColors: g.kindColors, coreKinds: g.coreKinds, total: { nodes: g.nodes.length, edges: g.edges.length }, nodes, edges };
}

function hierarchy(st) {
  const g = st.graph();
  const KIND_ZH = { class: '本体类', method: '育种方法', technique: '技术', role: '角色', generation: '世代', population: '群体', trait: '性状', outcome: '结果', constraint: '约束', 'failure-mode': '失败模式', concept: '概念', mapping: '数据映射' };
  const order = ['class', 'method', 'technique', 'trait', 'role', 'generation', 'population', 'outcome', 'constraint', 'failure-mode', 'concept', 'mapping'];
  const groups = {};
  g.nodes.forEach((n) => { (groups[n.k] = groups[n.k] || []).push(n); });
  const list = Object.keys(groups).sort((a, b) => (order.indexOf(a) < 0 ? 99 : order.indexOf(a)) - (order.indexOf(b) < 0 ? 99 : order.indexOf(b)));
  return {
    total: g.nodes.length,
    groups: list.map((k) => ({ kind: k, label: KIND_ZH[k] || k, count: groups[k].length, nodes: groups[k].slice(0, 300).map((n) => ({ id: n.id, l: n.l, k: n.k, def: n.def })) })),
  };
}

function _canonNodeId(id) {
  // WP5-R R03：命名空间容错——知识包命名空间 breed: 前缀可省略也可显式携带
  if (!id) return id;
  return id.startsWith('breed:') ? id.slice('breed:'.length) : id;
}

function subgraph(st, q) {
  const g = st.graph();
  const focus = _canonNodeId(q.get('id') || '');
  const depth = Math.min(Number(q.get('depth') || 1) || 1, 2);
  const budget = Math.min(Number(q.get('budget') || 30) || 30, 80);
  const node = g.nodes.find((n) => n.id === focus) || null;
  if (!node) return { focus: null, nodes: [], edges: [], counts: { nodes: 0, edges: 0 }, error: 'focus not found' };
  const adj = new Map();
  g.edges.forEach((e) => { if (!adj.has(e.s)) adj.set(e.s, []); adj.get(e.s).push(e); if (!adj.has(e.o)) adj.set(e.o, []); adj.get(e.o).push(e); });
  const seen = new Set([focus]); const used = new Set(); let frontier = [focus];
  for (let d = 0; d < depth; d++) {
    const nxt = [];
    frontier.forEach((id) => (adj.get(id) || []).forEach((e) => { const other = e.s === id ? e.o : e.s; used.add(e); if (!seen.has(other) && seen.size < budget) { seen.add(other); nxt.push(other); } }));
    frontier = nxt;
  }
  const ids = new Set(seen);
  const nodes = g.nodes.filter((n) => ids.has(n.id));
  const edges = g.edges.filter((e) => ids.has(e.s) && ids.has(e.o));
  return { focus: node, nodes, edges, counts: { nodes: nodes.length, edges: edges.length, depth, budget } };
}

function nodeDetail(st, q) {
  const g = st.graph();
  const p = st.pack();
  const id = _canonNodeId(q.get('id') || '');
  const node = g.nodes.find((n) => n.id === id) || null;
  const inc = g.edges.filter((e) => e.s === id || e.o === id);
  const ids = new Set();
  inc.forEach((e) => { ids.add(e.s); ids.add(e.o); });
  ids.delete(id);
  const neighbors = g.nodes.filter((n) => ids.has(n.id));
  const kbAll = [].concat(p.concepts, p.methods, p.traits, p.mappings);
  const kbRecord = kbAll.find((r) => r.id === id) || null;
  return { node, kbRecord, edges: inc, neighbors };
}

function search(st, q) {
  const g = st.graph();
  const text = (q.get('q') || '').trim().toLowerCase();
  const scopes = (q.get('scope') || 'pack,ontology').split(',');
  const limit = Math.min(Number(q.get('limit') || 40) || 40, 200);
  const res = { q: text, pack: [], ontology: [] };
  if (text && scopes.includes('pack')) {
    res.pack = g.nodes.filter((n) => (n.id && n.id.toLowerCase().includes(text)) || (n.l && String(n.l).toLowerCase().includes(text)) || (n.le && String(n.le).toLowerCase().includes(text)) || (n.def && String(n.def).toLowerCase().includes(text))).slice(0, limit);
  }
  if (text && scopes.includes('ontology')) {
    const terms = st.ontologyIndex().terms || {};
    const out = [];
    for (const id of Object.keys(terms)) {
      const t = terms[id] || {};
      if (id.toLowerCase().includes(text) || (t.name && String(t.name).toLowerCase().includes(text))) { out.push({ id, ontology: t.ontology, name: t.name }); if (out.length >= limit) break; }
    }
    res.ontology = out;
  }
  return res;
}

function termDetail(st, q) {
  const id = q.get('id') || '';
  const terms = st.ontologyIndex().terms || {};
  const t = terms[id] || null;
  const g = st.graph();
  const p = st.pack();
  const node = g.nodes.find((n) => n.id === id) || null;
  const kbAll = [].concat(p.concepts, p.methods, p.traits);
  const kbRecord = kbAll.find((r) => r.id === id) || null;
  return { id, term: t, node, kbRecord };
}

function coverage(st) { const p = st.pack(); return { baseline: p.coverage, gaps: p.gaps.slice(0, 100), gapsTotal: p.gaps.length }; }

function evidence(st, q) {
  const p = st.pack();
  const text = (q.get('q') || '').trim().toLowerCase();
  let items = p.sources;
  if (text) items = items.filter((s) => (s.id && s.id.toLowerCase().includes(text)) || (s.title_zh && String(s.title_zh).toLowerCase().includes(text)) || (s.title_en && String(s.title_en).toLowerCase().includes(text)));
  return { items: items.slice(0, 200), total: p.sources.length, filtered: items.length };
}

function datasets(st) { const p = st.pack(); return { items: st.datasets(), gaps: p.gaps.slice(0, 60), mappings: p.mappings }; }

function assets(st) { return st.assetReport(); }

function papers(st) {
  const base = join(st.cfg.assetsDir, 'papers', 'user-materials');
  const groups = [];
  for (const sub of ['markdown', 'pdf']) groups.push({ kind: sub, files: listFiles(join(base, sub)).slice(0, 200) });
  return { root: base, groups, note: '用户授权资料，仅本地读取，不用于再分发；已有笔记不等于原文（design §5/§8）。' };
}

// ---------------------------------------------------------------------------
// dispatch
// ---------------------------------------------------------------------------
async function handle(st, ctx, req, res) {
  let path = '/';
  let query = new URLSearchParams('');
  try {
    const url = new URL(req.url, 'http://localhost');
    path = url.pathname.startsWith(PREFIX) ? url.pathname.slice(PREFIX.length) : url.pathname;
    if (!path) path = '/';
    query = url.searchParams;
  } catch {}

  try {
    let p7rTrusted = false;
    try { const conn = ctx.get && ctx.get('connection'); if (conn && typeof conn.requestRejection === 'function') p7rTrusted = conn.requestRejection({ headers: req.headers }) === undefined; } catch { p7rTrusted = false; }
    if (serveP7R(req, res, path, p7rTrusted)) return;
    if (req.method === 'POST') {
      const raw = await readBody(req);
      let body = {};
      try { body = raw ? JSON.parse(raw) : {}; } catch { return send(res, 400, { ok: false, error: 'bad json' }); }
      if (path === '/product_live') return serveProductLive(req,res,body,p7rTrusted,st.cfg.pythonExe,localGate);
      if (path === '/psas_status') { const {servePSAS}=await import('./workbench_runtime/psas.mjs'); return servePSAS(req,res,body,p7rTrusted,st.cfg.pythonExe,localGate); }
      if (path === '/full_asset') { const {serveFullAsset}=await import('./workbench_runtime/full_asset.mjs'); return serveFullAsset(req,res,body,p7rTrusted,st.cfg.pythonExe,localGate); }
      if (path === '/data_complete') { const {serveDataComplete}=await import('./workbench_runtime/data_complete.mjs'); return serveDataComplete(req,res,body,p7rTrusted,st.cfg.pythonExe,localGate); }
      if (path === '/ask') {
        const q = typeof body?.question === 'string' ? body.question.trim() : '';
        if ((body && Object.hasOwn(body,'mode')) || /^T01\s*[:{]/i.test(q) || (/^\{/.test(q) && /T01_SOURCE_SCOPED_MATERIAL_SCREEN/.test(q))) return send(res, 400, { ok: false, error: 'USE_EXPLICIT_LOCAL_TASK_MODE' });
        return send(res, 200, await handleAsk(ctx, body));
      }
      if (path === '/research') {
        // Explicit local task mode is fail-closed: never fall back to sessionController.
        if (body && body.mode === 'local-task-v1') return dispatchLocal(req, res, body, p7rTrusted, st.cfg.pythonExe);
        if (body && body.mode === 'hybrid-cycle-v2') return dispatchCycle(ctx, req, res, body, p7rTrusted, st.cfg.pythonExe);
        if (body && body.mode === 'hybrid-session-inspect-v2') return inspectCycleSession(ctx, req, res, body, p7rTrusted);
        if (body && Object.hasOwn(body, 'mode')) return send(res, 400, { ok: false, error: 'UNSUPPORTED_RESEARCH_MODE' });
        const q = typeof body?.question === 'string' ? body.question.trim() : '';
        if (/^T01\s*[:{]/i.test(q) || (/^\{/.test(q) && /T01_SOURCE_SCOPED_MATERIAL_SCREEN/.test(q))) return send(res, 400, { ok: false, error: 'USE_EXPLICIT_LOCAL_TASK_MODE' });
        return handleResearch(ctx, req, res, body);
      }
      if (path === '/cancel') return send(res, 200, handleCancel(ctx, body));
      if (path === '/mapping_review') return send(res, 200, handleMappingReview(body));
      if (path === '/entity' || path === '/entity_graph') return send(res, 200, await runDataAsync(st, { op: path.slice(1), type: body.type, id: body.id }));
      if (path === '/network_data' || path === '/breeding_data') {
        const wrapped = path === '/breeding_data' && body.op === 'production';
        const op = wrapped ? (body.params && body.params.op) : body.op;
        const params = wrapped ? ((body.params && body.params.params) || {}) : (body.params || {});
        if (op === 'qtl_interval_genes') {
          return send(res, 200, runResourceAction(st, params));
        }
        if (op === 'marker_interval_genes') {
          return send(res, 200, runResourceMarkerAction(st, params));
        }
        if (op === 'sequence_record' || op === 'genome_region' || op === 'gene_annotations') {
          return send(res, 200, runResourceSequenceAction(st, op, params));
        }
        if (op === 'route_projection') {
          // Real approved-route projection module, not a stub. It refuses when the
          // reviewed mapping registry is absent/empty; the reason is returned intact.
          const cfg = st.cfg || {};
          process.env.ONTBREED_GRAPH_ROUTE_MAPPINGS = ROUTE_MAPPINGS_PATH;
          process.env.ONTBREED_GRAPH_SNAPSHOT = cfg.dataDb;
          process.env.ONTBREED_GRAPH_BINDINGS = BINDINGS_PATH;
          process.env.ONTBREED_GRAPH_PYTHON = cfg.pythonExe;
          try {
            const mod = await import('./breeding_runtime/route_projection.mjs');
            return send(res, 200, await mod.trustedRouteProjection(params));
          } catch (e) {
            return send(res, 200, { status: 'BLOCKED', reason: 'route projection unavailable: ' + String(e.message || e), automatic_inference: false, authoritative_release: false });
          }
        }
        if (!['validate', 'query', 'neighbors'].includes(op)) {
          return send(res, 200, { status: 'NOT_IMPLEMENTED', reason: 'adapter op not wired: ' + String(op), automatic_inference: false });
        }
        return send(res, 200, runProductionAdapter(st, op, params));
      }
      return send(res, 404, { ok: false, error: 'no POST route', path });
    }
    switch (path) {
      case '/network_ui': return sendHtmlWithAgentBridge(res, join(PLUGIN_DIR, 'network_runtime', 'index_decoupled.html'), 'ontbreed-tree', 'context(focus)');
      case '/breeding_ui': return sendHtmlWithAgentBridge(res, join(PLUGIN_DIR, 'breeding_runtime', 'index_decoupled.html'), 'ontbreed-breeding', 'context()');
      case '/network_ui_decoupled': return sendHtmlWithAgentBridge(res, join(PLUGIN_DIR, 'network_runtime', 'index_decoupled.html'), 'ontbreed-tree', 'context(focus)');
      case '/breeding_ui_decoupled': return sendHtmlWithAgentBridge(res, join(PLUGIN_DIR, 'breeding_runtime', 'index_decoupled.html'), 'ontbreed-breeding', 'context()');
      case '/runtime_data_loader.js': return sendFile(res, join(PLUGIN_DIR, 'runtime_data_loader.js'), 'text/javascript; charset=utf-8');
      case '/resource_manifest': return send(res, 200, runResourceStatus(st));
      case '/selfcheck': return send(res, 200, runSelfcheck(st));
      case '/resource_tree': return send(res, 200, resourceTree(st));
      case '/knowledge_tree_data': return send(res, 200, runDynamicNetwork(st, 'tree'));
      case '/knowledge_tree_passages': {
        const p = runDynamicNetwork(st, 'passages');
        return send(res, 200, Array.isArray(p.passages) ? p.passages : []);
      }
      case '/breeding_graph_data': return send(res, 200, runDynamicNetwork(st, 'graph'));
      case '/': return send(res, 200, { ok: true, plugin: 'dsh-ontbreed-v2', endpoints: ['/health', '/meta', '/graph', '/node', '/search', '/term', '/coverage', '/rules', '/procedures', '/evidence', '/datasets', '/assets', '/papers', '/q', 'POST /ask', 'POST /research (SSE)', 'POST /cancel', '/resolve', '/entity', '/entity_graph', '/associations', '/annotations', '/pathways', '/literature', '/orthologs', '/ppi', '/phenotype', '/pedigree', '/trait_terms', '/gene_network', '/fulltext_search', '/claims', '/selfcheck'] });
      case '/health': return send(res, 200, health(st, ctx));
      case '/meta': return send(res, 200, await metaAsync(st));
      case '/graph': return send(res, 200, graph(st, query));
      case '/hierarchy': return send(res, 200, hierarchy(st));
      case '/subgraph': return send(res, 200, subgraph(st, query));
      case '/node': return send(res, 200, nodeDetail(st, query));
      case '/search': return send(res, 200, search(st, query));
      case '/term': return send(res, 200, termDetail(st, query));
      case '/coverage': return send(res, 200, coverage(st));
      case '/rules': return send(res, 200, { items: st.rules() });
      case '/procedures': return send(res, 200, { items: st.procedures() });
      case '/evidence': return send(res, 200, evidence(st, query));
      case '/datasets': return send(res, 200, datasets(st));
      case '/assets': return send(res, 200, assets(st));
      case '/papers': return send(res, 200, papers(st));
      case '/q': return send(res, 200, await runDataAsync(st, qPayloadFromSearchParams(query)));
      case '/resolve': return send(res, 200, await runDataAsync(st, { op: 'resolve', q: query.get('q') || '', limit: query.get('limit') || 8 }));
      case '/entity': {
        // WP5-R R03：method/trait 实体桥接到统一关系服务（共享关系契约），
        // 不再报 unsupported type ERROR；命名空间前缀 breed: 容错。
        let etype = query.get('type') || '';
        let eid = _canonNodeId(query.get('id') || '');
        if (etype === 'method') etype = 'breeding_method';
        if (etype === 'breeding_method' || etype === 'trait') {
          return send(res, 200, await runDataAsync(st, { op: 'relations', type: etype, id: eid }));
        }
        return send(res, 200, await runDataAsync(st, { op: 'entity', type: etype, id: eid }));
      }
      case '/entity_graph': return send(res, 200, await runDataAsync(st, { op: 'entity_graph', type: query.get('type') || '', id: query.get('id') || '' }));
      case '/associations': return send(res, 200, await runDataAsync(st, { op: 'associations', type: query.get('type') || 'gene', id: query.get('id') || '' }));
      case '/traits': return send(res, 200, await runDataAsync(st, { op: 'trait_stats', traits: query.get('traits') || '', limit: query.get('limit') || 50 }));
      case '/region_candidates': return send(res, 200, await runDataAsync(st, { op: 'region_candidates', chr: query.get('chr') || '', start: query.get('start') || '', end: query.get('end') || '', keywords: query.get('keywords') || '', limit: query.get('limit') || 50 }));
      case '/paths': return send(res, 200, await runDataAsync(st, { op: 'paths', type: 'gene', id: query.get('id') || '', keywords: query.get('keywords') || '', limit: query.get('limit') || 20 }));
      case '/gene_network': return send(res, 200, await runDataAsync(st, { op: 'gene_network', id: query.get('id') || '', keywords: query.get('keywords') || '' }));
      case '/trait_overview': return send(res, 200, await runDataAsync(st, { op: 'trait_overview', q: query.get('q') || '' }));
      case '/mappings': return send(res, 200, await runDataAsync(st, { op: 'mappings', concept: query.get('concept') || '' }));
      case '/annotations': return send(res, 200, await runDataAsync(st, { op: 'annotations', id: query.get('id') || '', limit: query.get('limit') || 50 }));
      case '/pathways': return send(res, 200, await runDataAsync(st, { op: 'pathways', q: query.get('q') || '', limit: query.get('limit') || 50 }));
      case '/literature': return send(res, 200, await runDataAsync(st, { op: 'literature', q: query.get('q') || '', limit: query.get('limit') || 50 }));
      case '/orthologs': return send(res, 200, await runDataAsync(st, { op: 'orthologs', id: query.get('id') || '', limit: query.get('limit') || 50 }));
      case '/relations': {
        // WP5-R R03 补强：/relations 同样做命名空间容错（breed: 前缀）与 method→breeding_method 归一，
        // 与 /entity 共享同一关系契约，避免调用方因 breed:/method 前缀而 not found。
        let rtype = query.get('type') || '';
        const rid = _canonNodeId(query.get('id') || '');
        if (rtype === 'method') rtype = 'breeding_method';
        return send(res, 200, await runDataAsync(st, { op: 'relations', type: rtype, id: rid, predicate: query.get('predicate') || '', limit: query.get('limit') || 60 }));
      }
      case '/graph_overview': return send(res, 200, await runDataAsync(st, { op: 'graph_overview' }));
      case '/ppi': return send(res, 200, await runDataAsync(st, { op: 'ppi', id: query.get('id') || '', limit: query.get('limit') || 50 }));
      case '/phenotype': return send(res, 200, await runDataAsync(st, { op: 'phenotype', q: query.get('q') || '', trait: query.get('trait') || '', limit: query.get('limit') || 100 }));
      case '/research_subgraph': return send(res, 200, runSubgraph(st));
      case '/phenotype_actions': return send(res, 200, runEngineScript(st, PHENO_ACTIONS_SCRIPT, { op: query.get('op') || 'summarize', limit: query.get('limit') || 20, order: query.get('order') || '', accession: query.get('accession') || '' }));
      case '/pedigree': return send(res, 200, await runDataAsync(st, { op: 'pedigree', q: query.get('q') || '', limit: query.get('limit') || 100 }));
      case '/genotype': return send(res, 200, await runDataAsync(st, { op: 'genotype', marker: query.get('marker') || '', dataset: query.get('dataset') || '' }));
      case '/assoc_scan': return send(res, 200, await runDataAsync(st, { op: 'assoc_scan', dataset: query.get('dataset') || 'vanderzande_8k', trait: query.get('trait') || '', top: query.get('top') || 15 }));
      case '/enrich': return send(res, 200, await runDataAsync(st, { op: 'enrich', genes: (query.get('genes') || '').split(',') }));
      case '/expression': return send(res, 200, await runDataAsync(st, { op: 'expression', gene: query.get('gene') || '', genes: (query.get('genes') || '').split(',').filter(Boolean), sample: query.get('sample') || '' }));
      case '/workspace': return send(res, 200, await runDataAsync(st, { op: 'workspace', genes: (query.get('genes') || '').split(',').filter(Boolean) }));
      case '/fulltext_search': return send(res, 200, await runDataAsync(st, { op: 'fulltext_search', q: query.get('q') || '', pmcid: query.get('pmcid') || '', limit: query.get('limit') || 20 }));
      case '/claims': return send(res, 200, await runDataAsync(st, { op: 'claims', q: query.get('q') || '', claim_type: query.get('claim_type') || '', species: query.get('species') || '', limit: query.get('limit') || 20 }));
      case '/trait_terms': return send(res, 200, await runDataAsync(st, { op: 'trait_terms', q: query.get('q') || '', limit: query.get('limit') || 50 }));
      default: return send(res, 404, { ok: false, error: 'no route', path });
    }
  } catch (e) {
    return send(res, 500, { ok: false, error: String((e && e.stack) || e) });
  }
}

// ---------------------------------------------------------------------------
// entry
// ---------------------------------------------------------------------------
export const inject = ['webServer', 'tools', 'sessionController'];

export function apply(ctx, config) {
  const st = createState(config);
  const dispose = ctx.webServer.register({ kind: 'prefix', path: PREFIX, handler: (req, res) => handle(st, ctx, req, res) });
  ctx.effect(() => () => { try { dispose(); } catch {} });
  // P0-B: expose the local data engine as agent tools (one operation, two callers).
  TOOL_STATUS.registered = []; TOOL_STATUS.errors = [];
  try {
    const tools = ctx.tools || (ctx.get && ctx.get('tools'));
    if (!tools || typeof tools.register !== 'function') { TOOL_STATUS.errors.push('tools service not available'); }
    else {
      const refpopScreenTool = {
        name: 'ont_refpop_screen',
        description: 'Run ONE local REFPOP observational screen on the installed real pack: filter tree-year SSC by year/country/management/threshold, return candidate source genotypes (paged) with per-tree observations and a deterministic result_sha256 receipt. Local execution only; nothing is uploaded. Imputed genotype calls are NOT raw genotype assays; SSC/acidity are field measurements; this is a descriptive screen, not a causal, parent-suitability or breeding-value conclusion. Do not present candidate counts as independent loci or proven effects.',
        parameters: { type: 'object', properties: {
          year: { type: 'integer', minimum: 2018, maximum: 2022 },
          country: { type: 'string', enum: ['BEL','CHE','ESP','FRA','ITA','POL'] },
          management: { type: 'string', enum: ['M1','1','2'] },
          direction: { type: 'string', enum: ['at_least','at_most'] },
          threshold: { type: 'number', minimum: 0, maximum: 100 },
          min_trees: { type: 'integer', minimum: 1, maximum: 20, default: 1 },
          offset: { type: 'integer', minimum: 0, maximum: 10000, default: 0 },
          limit: { type: 'integer', minimum: 1, maximum: 100, default: 25 },
        }, required: ['year','country','management','direction','threshold'] },
        output: { schema: { type: 'object' }, render: (_a, v) => [{ type: 'text', text: JSON.stringify(v) }] },
        execute: async (a) => {
          const { runDataCompleteWorker } = await import('./workbench_runtime/data_complete.mjs');
          const body = { op: 'screen', year: a.year, country: a.country, management: (a.management === 'M1' ? '1' : a.management), direction: a.direction,
            threshold: a.threshold, min_trees: a.min_trees ?? 1, offset: a.offset ?? 0, limit: a.limit ?? 25 };
          const r = await runDataCompleteWorker(body);
          if (r.code !== 200) return { status: 'BLOCKED', error: r.data && r.data.error, note: 'screen did not run; do not invent results' };
          const d = r.data;
          return { status: 'OK_LOCAL_SCREEN', task: d.task, scope: d.scope, direction: d.direction, threshold_brix: d.threshold_brix,
            counts: { source_tree_rows: d.source_tree_rows, source_genotypes: d.source_genotypes, eligible_genotypes: d.eligible_genotypes,
              total_candidates: d.total_candidates, excluded: d.excluded },
            candidates: d.candidates, offset: d.offset, limit: d.limit,
            receipt: { result_sha256: d.result_sha256, source_sha256: d.source_sha256, database_sha256: d.database_sha256,
              pack_version: d.pack_version, algorithm_version: d.algorithm_version, source: d.source, doi: d.doi },
            rule_states: d.rule_states, scientific_acceptance: 0, semantic_status: d.semantic_status,
            limits: ['descriptive screen only', 'imputed calls are not assays', 'no causal effect or parent suitability', 'no external transfer'] };
        },
      };
      for (const def of [...buildDataTools(st), contractTool(), planValidationTool(), refpopScreenTool, {name:'ont_refpop_research_contract',description:'Static public REFPOP planning schema only. No data read or execution. Operator reviews a plan in the Research page and runs locally.',parameters:{type:'object',properties:{},additionalProperties:false},output:{schema:{type:'object'},render:(_a,v)=>[{type:'text',text:JSON.stringify(v)}]},execute:async()=> (await import('./workbench_runtime/data_complete.mjs')).refpopContractTool().execute()}]) {
        try { const d = tools.register(def); TOOL_STATUS.registered.push(def.name); ctx.effect(() => () => { try { d(); } catch {} }); }
        catch (e) { TOOL_STATUS.errors.push(def.name + ': ' + String((e && e.message) || e)); }
      }
    }
  } catch (e) { TOOL_STATUS.errors.push(String((e && e.message) || e)); }
}
