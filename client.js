/* OntBreeding v2.0 — Client half (Web).
 *
 * Registers:
 *   - sidebar.panellist  id = "ontbreed-v2"   (left-sidebar entry / icon)
 *   - main               key = "ontbreed-v2"  (the workbench panel the entry opens)
 *
 * All data comes from the same-origin Host API (/plugin/ontbreed-v2/...).
 * This panel never holds model credentials, never calls a model provider, and
 * never decides ANSWERED: the Research view hands a question to the already
 * registered kernel tools via the Host, and the host agent produces the answer
 * in the conversation.
 */
window.__ModuleLoader__.load({
  id: 'dsh-ontbreed-v2',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const { useState, useEffect, useMemo, useRef, useCallback } = React;

    const API = '/plugin/ontbreed-v2';

    // ---------------------------------------------------------------------
    // data helpers
    // ---------------------------------------------------------------------
    function useApi(path, deps) {
      const [st, setSt] = useState({ loading: true, data: null, error: null });
      useEffect(() => {
        let alive = true;
        setSt({ loading: true, data: null, error: null });
        const url = API + path;
        // 应用刚启动、webServer 路由尚未就绪时会一次性 Failed to fetch；
        // 对网络层错误做短暂退避重试（最多 3 次），并把失败 URL 暴露出来便于定位。
        function load(attempt) {
          fetch(url, { cache: 'no-store' })
            .then((r) => (r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status))))
            .then((d) => { if (alive) setSt({ loading: false, data: d, error: null }); })
            .catch((e) => {
              if (!alive) return;
              const msg = String((e && e.message) || e);
              if (attempt < 3 && /Failed to fetch|NetworkError|load failed/i.test(msg)) {
                setTimeout(() => { if (alive) load(attempt + 1); }, 700 * attempt);
                return;
              }
              setSt({ loading: false, data: null, error: msg + ' @ ' + url });
            });
        }
        load(1);
        return () => { alive = false; };
      }, deps || []);
      return st;
    }

    function apiPost(path, body) {
      return fetch(API + path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body || {}),
      }).then((r) => (r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status))));
    }

    function fmtB(n) {
      if (!n && n !== 0) return '—';
      const u = ['B', 'KB', 'MB', 'GB'];
      let i = 0, x = n;
      while (x >= 1024 && i < u.length - 1) { x /= 1024; i++; }
      return (i === 0 ? String(x) : x.toFixed(x >= 10 ? 0 : 1)) + ' ' + u[i];
    }

    const KIND_LABEL = {
      class: '类', concept: '概念', method: '方法', technique: '技术', procedure: '过程',
      step: '步骤', role: '角色', generation: '世代', population: '群体', outcome: '结果',
      trait: '性状', constraint: '约束', crop: '作物', crop_group: '作物组', task: '任务',
      source: '来源', standard: '标准', standard_term: '标准术语', dataset: '数据集',
      mapping: '映射', io_slot: '输入/输出', molecular: '分子', decision: '决策', rule: '规则',
    };
    const kindLabel = (k) => KIND_LABEL[k] || k || '—';

    const TBOX = ['class', 'concept', 'crop', 'crop_group', 'task'];
    const ABOX = ['method', 'technique', 'procedure', 'step', 'role', 'generation', 'population', 'outcome', 'trait', 'constraint', 'molecular', 'decision'];
    const MAP = ['mapping', 'dataset', 'source', 'standard', 'standard_term'];

    // predicate semantics (edge kind → colour, label); makes the KG legible
    const PRED_META = {
      subClassOf: { zh: '子类', kind: 'struct' }, hasSubClass: { zh: '有子类', kind: 'struct' },
      partOf: { zh: '部分于', kind: 'struct' }, hasPart: { zh: '包含', kind: 'struct' },
      instanceOf: { zh: '实例属于', kind: 'struct' },
      subMethodOf: { zh: '从属方法', kind: 'struct' }, hasSubMethod: { zh: '有子方法', kind: 'struct' },
      produces: { zh: '产出', kind: 'causal' }, producedBy: { zh: '由…产出', kind: 'causal' },
      requires: { zh: '需要', kind: 'causal' }, requiresRole: { zh: '需要角色', kind: 'causal' },
      combinesWith: { zh: '可组合', kind: 'causal' }, dependsOn: { zh: '依赖', kind: 'causal' },
      hasStep: { zh: '含步骤', kind: 'causal' }, hasDecision: { zh: '含决策', kind: 'causal' },
      producesGeneration: { zh: '产出世代', kind: 'causal' }, candidateFor: { zh: '候选于', kind: 'causal' },
      locatedOn: { zh: '定位', kind: 'mapping' }, mapsToTrait: { zh: '映射→性状', kind: 'mapping' },
      mapsToDataset: { zh: '映射→数据集', kind: 'mapping' }, alignedToStandard: { zh: '对齐标准', kind: 'mapping' },
      evidencedBy: { zh: '证据来源', kind: 'evidence' },
      prefer: { zh: '规则→推荐', kind: 'rule' }, combineWith: { zh: '规则→组合', kind: 'rule' },
      optionalCombine: { zh: '规则→可选组合', kind: 'rule' }, scopedTo: { zh: '规则→适用任务', kind: 'rule' },
    };
    const PKIND_COLOR = { struct: '#78909c', causal: '#2f8f3a', mapping: '#e8743b', evidence: '#5c7a89', rule: '#7e57c2', default: '#90a4ae' };
    const predMeta = (p) => PRED_META[p] || { zh: p || '?', kind: 'default' };
    const edgeKind = (e) => (e && e.kind) || predMeta(e && e.p).kind;
    const REL_LENS = [['all', '全部'], ['struct', '结构/归属'], ['causal', '因果/过程'], ['rule', '规则因果'], ['mapping', '映射'], ['evidence', '证据']];

    // ---------------------------------------------------------------------
    // primitives
    // ---------------------------------------------------------------------
    const Badge = (p) => h('span', { className: 'obv2-badge' + (p.tone ? ' t-' + p.tone : '') , title: p.title || '' }, p.children);
    const Chip = (p) => h('span', { className: 'obv2-chip' }, p.children);
    const Spinner = () => h('div', { className: 'obv2-muted obv2-pad' }, '载入中…');
    const Empty = (p) => h('div', { className: 'obv2-empty' }, p.children || '暂无数据');
    const ErrBox = (p) => h('div', { className: 'obv2-err' }, '请求失败：' + String(p.error || ''));

    function toneForStatus(s) {
      const x = String(s || '').toLowerCase();
      if (/partial|pending|conditional|review|unchecked|draft|requires|warn/.test(x)) return 'warn';
      if (/verified|ok|available|published|success|done|connected|accepted/.test(x)) return 'ok';
      if (/not_connected|error|fail|blocked|denied|retract/.test(x)) return 'err';
      return 'idle';
    }

    function Safe(props) {
      const st = useApi(props.path, props.deps);
      if (st.loading) return Spinner();
      if (st.error) return ErrBox({ error: st.error });
      return props.children(st.data);
    }

    // ---------------------------------------------------------------------
    // SVG graph (uses pack precomputed nx/ny coordinates)
    // ---------------------------------------------------------------------
    // Deterministic layered layout for the developer graph: the TBox class
    // hierarchy forms vertical backbone columns (root → leaves); ABox / MAP /
    // rule / evidence nodes hang off their anchor class as compact stacks.
    // No force simulation — same input always yields the same picture.
    function layerLayout(nodes, edges, W, H) {
      const byId = new Map(); nodes.forEach((n) => byId.set(n.id, n));
      const isClass = (id) => { const n = byId.get(id); return n && n.k === 'class'; };
      // 1) class tiers via subClassOf (child -> parent)
      const parent = new Map();
      edges.forEach((e) => { if (e.p === 'subClassOf' && isClass(e.s) && isClass(e.o) && !parent.has(e.s)) parent.set(e.s, e.o); });
      const tier = new Map(); const roots = [];
      nodes.forEach((n) => { if (n.k === 'class' && !parent.has(n.id)) { tier.set(n.id, 0); roots.push(n.id); } });
      let frontier = roots.slice();
      while (frontier.length) {
        const nxt = [];
        for (const c of frontier) {
          for (let i = 0; i < edges.length; i++) {
            const e = edges[i];
            if (e.p === 'subClassOf' && e.o === c && isClass(e.s) && !tier.has(e.s)) { tier.set(e.s, (tier.get(c) || 0) + 1); nxt.push(e.s); }
          }
        }
        frontier = nxt;
      }
      let maxTier = 0; tier.forEach((t) => { if (t > maxTier) maxTier = t; });
      // 2) anchor non-class nodes to their most-connected adjacent class
      const anchor = new Map(); const cnt = new Map(); const nbr = new Map();
      nodes.forEach((n) => { if (n.k !== 'class') { cnt.set(n.id, new Map()); nbr.set(n.id, new Map()); } });
      edges.forEach((e) => {
        if (cnt.has(e.s) && cnt.has(e.o)) {
          nbr.get(e.s).set(e.o, (nbr.get(e.s).get(e.o) || 0) + 1);
          nbr.get(e.o).set(e.s, (nbr.get(e.o).get(e.s) || 0) + 1);
          return;
        }
        let c = null;
        if (isClass(e.s) && cnt.has(e.o)) c = e.s;
        else if (isClass(e.o) && cnt.has(e.s)) c = e.o;
        if (c) { const m = cnt.get(c === e.s ? e.o : e.s); m.set(c, (m.get(c) || 0) + 1); }
      });
      cnt.forEach((m, id) => {
        let best = null, bv = 0;
        m.forEach((v, c) => { if (v > bv) { bv = v; best = c; } });
        anchor.set(id, best);
      });
      // 3) x-depth: classes sit at tier*CLASS_DX; non-class nodes extend right
      //    from their anchor class (+CLASS_DX), and chained non-class nodes
      //    (e.g. standard -> standard_term) extend another +NODE_DX.
      const CLASS_DX = 170, NODE_DX = 105, MARGY = 60;
      const xd = new Map();
      nodes.forEach((n) => { if (n.k === 'class') xd.set(n.id, (tier.get(n.id) || 0) * CLASS_DX); });
      // seed structural groups that sit outside the class tree so their
      // clusters (crops × crop_groups, external standards → terms, tasks)
      // still land near their semantic neighbourhood instead of the orphan pile
      nodes.forEach((n) => {
        if (xd.has(n.id)) return;
        if (n.k === 'crop' || n.k === 'crop_group' || n.k === 'task') xd.set(n.id, 2 * CLASS_DX);
        else if (n.k === 'standard') xd.set(n.id, CLASS_DX);
      });
      // relax min-depth over the non-class adjacency (undirected, few passes suffice)
      for (let pass = 0; pass < 8; pass++) {
        let changed = false;
        edges.forEach((e) => {
          const a = xd.get(e.s), b = xd.get(e.o);
          const step = (isClass(e.s) !== isClass(e.o)) ? CLASS_DX : NODE_DX;
          if (a !== undefined && b === undefined && cnt.has(e.o)) { xd.set(e.o, a + step); changed = true; }
          else if (b !== undefined && a === undefined && cnt.has(e.s)) { xd.set(e.s, b + step); changed = true; }
          else if (a !== undefined && b !== undefined && cnt.has(e.s) && cnt.has(e.o)) {
            if (b > a + step) { xd.set(e.o, a + step); changed = true; }
            else if (a > b + step) { xd.set(e.s, b + step); changed = true; }
          }
        });
        if (!changed) break;
      }
      // 4) vertical order within each x-bucket (label sort, even spread)
      let maxXd = 0; xd.forEach((v) => { if (v > maxXd) maxXd = v; });
      const xOf = (id) => 100 + xd.get(id);
      const cols = new Map();
      nodes.forEach((n) => { const c = xOf(n.id); if (!cols.has(c)) cols.set(c, []); cols.get(c).push(n); });
      // 4b) true orphans (isolated in the payload, e.g. evidence sources whose
      //     edges live outside /graph) go to a compact grid past the frontier
      const orphans = nodes.filter((n) => !xd.has(n.id));
      if (orphans.length) {
        const ox = xOf('') + 2 * NODE_DX;
        orphans.forEach((n, i) => {
          const c = ox + Math.floor(i / 12) * 150;
          if (!cols.has(c)) cols.set(c, []);
          cols.get(c).push(n);
        });
      }
      const m = new Map();
      cols.forEach((arr) => {
        arr.sort((a, b) => String(a.l || a.id).localeCompare(String(b.l || b.id), 'zh'));
        const span = H - MARGY * 2;
        const gap = arr.length > 1 ? Math.max(17, Math.min(42, span / (arr.length - 1))) : 0;
        const total = gap * (arr.length - 1);
        arr.forEach((n, i) => m.set(n.id, { x: xOf(n.id), y: H / 2 - total / 2 + i * gap }));
      });
      // 5) relax same-column overlaps
      for (let pass = 0; pass < 4; pass++) {
        const sorted = nodes.map((n) => m.get(n.id)).sort((a, b) => a.x - b.x || a.y - b.y);
        for (let i = 1; i < sorted.length; i++) {
          const a = sorted[i - 1], b = sorted[i];
          if (Math.abs(b.x - a.x) < 8 && b.y - a.y < 20) b.y = a.y + 20;
        }
      }
      let minY = 1e9, maxY = -1e9;
      m.forEach((p) => { minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y); });
      const shift = H / 2 - (minY + maxY) / 2;
      m.forEach((p) => { p.y += shift; });
      return m;
    }

    function GraphSvg(props) {
      // Pure presentational: receives already-filtered nodes/edges and renders an
      // interactive, predicate-coloured, directed graph with zoom/pan + edge label.
      const { nodes, edges, kindColors, selectedId, onSelect, onEdge } = props;
      const W = 1200, H = 820;
      const [hoverNode, setHoverNode] = useState(null);
      const [hoverEdge, setHoverEdge] = useState(-1);
      const drag = useRef(null);

      const pos = useMemo(() => layerLayout(nodes, edges, W, H), [nodes, edges]);

      // initial transform fits the whole graph into view; re-fits when the
      // visible set changes (filter / focus), user zoom afterwards is kept
      const fit = useMemo(() => {
        if (!pos.size) return { k: 1, x: 0, y: 0 };
        let minx = 1e9, maxx = -1e9, miny = 1e9, maxy = -1e9;
        pos.forEach((p) => { minx = Math.min(minx, p.x); maxx = Math.max(maxx, p.x); miny = Math.min(miny, p.y); maxy = Math.max(maxy, p.y); });
        const bw = maxx - minx + 150, bh = maxy - miny + 80;
        const k = Math.max(0.35, Math.min(2.0, Math.min(W / bw, H / bh)));
        return { k, x: W / 2 - ((minx + maxx) / 2) * k, y: H / 2 - ((miny + maxy) / 2) * k };
      }, [pos]);
      const [tf, setTf] = useState(fit);
      useEffect(() => { setTf(fit); }, [fit]);

      const deg = useMemo(() => {
        const d = new Map();
        edges.forEach((e) => { d.set(e.s, (d.get(e.s) || 0) + 1); d.set(e.o, (d.get(e.o) || 0) + 1); });
        return d;
      }, [edges]);

      const color = (k) => (kindColors && kindColors[k]) || (k === 'rule' ? PKIND_COLOR.rule : '#78909c');

      function onWheel(e) {
        e.preventDefault();
        const rect = e.currentTarget.getBoundingClientRect();
        const mx = ((e.clientX - rect.left) / rect.width) * W;
        const my = ((e.clientY - rect.top) / rect.height) * H;
        const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
        setTf((t) => { const k2 = Math.max(0.3, Math.min(6, t.k * factor)); const gx = (mx - t.x) / t.k, gy = (my - t.y) / t.k; return { k: k2, x: mx - gx * k2, y: my - gy * k2 }; });
      }
      function onDown(e) { drag.current = { px: e.clientX, py: e.clientY, x: tf.x, y: tf.y, moved: false }; }
      function onMove(e) {
        if (!drag.current) return;
        const rect = e.currentTarget.getBoundingClientRect();
        const sx = W / rect.width, sy = H / rect.height;
        const dx = (e.clientX - drag.current.px) * sx, dy = (e.clientY - drag.current.py) * sy;
        if (Math.abs(dx) + Math.abs(dy) > 2) drag.current.moved = true;
        const base = drag.current;
        setTf((t) => ({ k: t.k, x: base.x + dx, y: base.y + dy }));
      }
      function onUp() { drag.current = null; }
      const zoomBy = (f) => setTf((t) => { const k2 = Math.max(0.3, Math.min(6, t.k * f)); const cx = W / 2, cy = H / 2; const gx = (cx - t.x) / t.k, gy = (cy - t.y) / t.k; return { k: k2, x: cx - gx * k2, y: cy - gy * k2 }; });

      const marks = {};
      const lineEls = [], labelEls = [];
      for (let i = 0; i < edges.length; i++) {
        const e = edges[i];
        const a = pos.get(e.s), b = pos.get(e.o);
        if (!a || !b) continue;
        const kind = edgeKind(e);
        const col = PKIND_COLOR[kind] || PKIND_COLOR.default;
        const hot = selectedId === e.s || selectedId === e.o || hoverNode === e.s || hoverNode === e.o || hoverEdge === i;
        marks[kind] = true;
        lineEls.push(h('line', {
          key: 'e' + i, x1: a.x, y1: a.y, x2: b.x, y2: b.y,
          stroke: col, strokeWidth: hot ? 2 : (kind === 'rule' ? 1.1 : 0.8),
          strokeDasharray: kind === 'rule' ? '5 3' : (kind === 'struct' ? '2 3' : null),
          opacity: hot ? 0.95 : (kind === 'rule' ? 0.62 : 0.34),
          markerEnd: 'url(#obv2-arrow-' + kind + ')',
          onMouseEnter: () => setHoverEdge(i), onMouseLeave: () => setHoverEdge(-1),
          onClick: () => onEdge && onEdge(e), style: { cursor: 'pointer' },
        }));
        if (hoverEdge === i) {
          labelEls.push(h('text', {
            key: 'l' + i, x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 - 3, fill: col, fontSize: 11, textAnchor: 'middle',
            style: { paintOrder: 'stroke', stroke: 'var(--dsw-alias-bg-base,#111)', strokeWidth: 3, pointerEvents: 'none' },
          }, predMeta(e.p).zh));
        }
      }

      const defs = h('defs', null, Object.keys(marks).concat(['default']).map((kind) => {
        const col = PKIND_COLOR[kind] || PKIND_COLOR.default;
        return h('marker', { key: kind, id: 'obv2-arrow-' + kind, viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: 'auto-start-reverse', markerUnits: 'strokeWidth' },
          h('path', { d: 'M0,0 L10,5 L0,10 z', fill: col }));
      }));

      const dots = nodes.map((n) => {
        const p = pos.get(n.id) || { x: 0, y: 0 };
        const d = deg.get(n.id) || 0;
        const isSel = selectedId === n.id, isHov = hoverNode === n.id;
        // backbone (class) nodes always carry a label; others show on
        // hover / selection / zoom-in / high degree.
        const showLabel = n.k === 'class' || isHov || isSel || d >= 5 || tf.k >= 1.25;
        const r = n.k === 'class' ? 5.5 : 3 + Math.min(8, Math.sqrt(d) * 1.7);
        return h('g', {
          key: n.id, transform: 'translate(' + p.x + ',' + p.y + ')', style: { cursor: 'pointer' },
          onMouseEnter: () => setHoverNode(n.id), onMouseLeave: () => setHoverNode(null), onClick: () => onSelect(n.id),
        },
          isSel ? h('circle', { r: r + 5, fill: 'none', stroke: 'var(--dsw-alias-brand-primary,#4a9eff)', strokeWidth: 1.6 }) : null,
          n.k === 'class'
            ? h('rect', { x: -r, y: -r, width: r * 2, height: r * 2, rx: 2.5, fill: color(n.k), stroke: (isHov || isSel) ? 'var(--dsw-alias-label-primary,#fff)' : 'rgba(0,0,0,0.25)', strokeWidth: isHov || isSel ? 1.5 : 0.5 })
            : h('circle', { r, fill: color(n.k), stroke: (isHov || isSel) ? 'var(--dsw-alias-label-primary,#fff)' : 'rgba(0,0,0,0.25)', strokeWidth: isHov || isSel ? 1.5 : 0.5 }),
          showLabel ? h('text', { x: r + 4, y: 3, fill: 'var(--dsw-alias-label-primary,#eee)', fontSize: n.k === 'class' ? 10.5 : 10, style: { pointerEvents: 'none', paintOrder: 'stroke', stroke: 'var(--dsw-alias-bg-base,#111)', strokeWidth: 3 } }, n.l || n.id) : null,
        );
      });

      return h('div', { className: 'obv2-svgwrap' },
        h('svg', {
          viewBox: '0 0 1000 720', className: 'obv2-svg', preserveAspectRatio: 'xMidYMid meet',
          onWheel, onMouseDown: onDown, onMouseMove: onMove, onMouseUp: onUp, onMouseLeave: onUp,
          style: { cursor: drag.current ? 'grabbing' : 'grab', touchAction: 'none' },
        },
          defs,
          h('g', { transform: 'translate(' + tf.x + ',' + tf.y + ') scale(' + tf.k + ')' },
            h('g', null, lineEls), h('g', null, labelEls), h('g', null, dots))),
        h('div', { className: 'obv2-graphctl' },
          h('button', { className: 'obv2-btn obv2-mini', onClick: () => zoomBy(1.2) }, '+'),
          h('button', { className: 'obv2-btn obv2-mini', onClick: () => zoomBy(1 / 1.2) }, '−'),
          h('button', { className: 'obv2-btn obv2-mini', onClick: () => setTf({ k: 1, x: 0, y: 0 }) }, '复位')),
        h('div', { className: 'obv2-muted obv2-svgcap' }, '显示 ' + nodes.length + ' 节点 / ' + edges.length + ' 边 · 滚轮缩放 · 拖拽平移 · 点边看关系 · 点节点看详情'));
    }

    // ---------------------------------------------------------------------
    // detail panels (drawer content)
    // ---------------------------------------------------------------------
    function NodeDetail(props) {
      return h(Safe, { path: '/node?id=' + encodeURIComponent(props.id), deps: [props.id] }, (d) => {
        const n = d.node || {};
        const kb = d.kbRecord || {};
        const inc = d.edges || [];
        const outs = inc.filter((e) => e.s === props.id);
        const ins = inc.filter((e) => e.o === props.id);
        return h('div', null,
          h('div', { className: 'obv2-dt-title' }, h('span', { className: 'obv2-dot', style: { background: '#78909c' } }), n.l || props.id),
          h('div', { className: 'obv2-muted obv2-sm' }, h('code', null, n.id), '  · ', kindLabel(n.k), n.pb === true ? '  · 可发布' : '  · 待核/不可发布'),
          n.def ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '定义'), h('div', null, n.def)) : null,
          kb.label_en ? h('div', { className: 'obv2-muted obv2-sm' }, 'EN: ' + kb.label_en) : null,
          kb.preconditions && kb.preconditions.length ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '前提'), h('ul', { className: 'obv2-list' }, kb.preconditions.map((x, i) => h('li', { key: i }, x)))) : null,
          kb.key_terms && kb.key_terms.length ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '关键术语'), h('div', null, kb.key_terms.map((x, i) => h(Chip, { key: i }, x)))) : null,
          h('div', { className: 'obv2-sec' },
            h('div', { className: 'obv2-h3' }, '关系（出 ' + outs.length + ' / 入 ' + ins.length + '）'),
            h('div', { className: 'obv2-rel' },
              outs.slice(0, 40).map((e, i) => h('div', { key: 'o' + i, className: 'obv2-relrow' }, h('code', null, e.p), ' → ', h('span', null, e.o))),
              ins.slice(0, 40).map((e, i) => h('div', { key: 'i' + i, className: 'obv2-relrow' }, h('code', null, e.p), ' ← ', h('span', null, e.s))))),
        );
      });
    }

    function TermDetail(props) {
      return h(Safe, { path: '/term?id=' + encodeURIComponent(props.id), deps: [props.id] }, (d) => {
        const t = d.term || {};
        const n = d.node || {};
        return h('div', null,
          h('div', { className: 'obv2-dt-title' }, t.name || props.id),
          h('div', { className: 'obv2-muted obv2-sm' }, h('code', null, d.id), t.ontology ? '  · ' + t.ontology : ''),
          n.def ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '知识包定义'), h('div', null, n.def)) : h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, '该术语仅存在于外部本体索引，知识包内暂无对应节点。'));
      });
    }

    function DatasetDetail(props) {
      const d = props.dataset || {};
      return h('div', null,
        h('div', { className: 'obv2-dt-title' }, d.title || d.id),
        h('div', { className: 'obv2-muted obv2-sm' }, h('code', null, d.id), d.kind ? '  · ' + d.kind : '', d.access ? '  · ' + d.access : ''),
        d.action_level ? h('div', { className: 'obv2-sec' }, h(Badge, { tone: toneForStatus(d.action_level) }, d.action_level)) : null,
        d.note ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '说明'), h('div', null, d.note)) : null,
        h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, '统一检索、可比性过滤与连接解释在 P1 数据视图中按记录展开；此处仅登记来源与口径。'));
    }

    function SourceDetail(props) {
      const s = props.source || {};
      return h('div', null,
        h('div', { className: 'obv2-dt-title' }, s.title_zh || s.id),
        h('div', { className: 'obv2-muted obv2-sm' }, h('code', null, s.id), s.type ? '  · ' + s.type : ''),
        h('div', { className: 'obv2-sec' }, h('div', null, h(Badge, { tone: toneForStatus(s.grade) }, '等级 ' + (s.grade || '?')), ' ', h(Badge, { tone: toneForStatus(s.status) }, s.status || '?'))),
        s.title_en ? h('div', { className: 'obv2-muted obv2-sm' }, s.title_en) : null,
        (s.institution || s.year || s.speaker) ? h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, [s.institution, s.speaker, s.year].filter(Boolean).join(' · ')) : null,
        s.locator_scheme ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '定位 scheme'), h('code', null, s.locator_scheme)) : null,
        s.license_note ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '许可 / 使用'), h('div', { className: 'obv2-sm' }, s.license_note)) : null,
        s.note ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '备注'), h('div', { className: 'obv2-sm' }, s.note)) : null,
      );
    }

    // ---------------------------------------------------------------------
    // views
    // ---------------------------------------------------------------------
    function ResearchView(props) {
      const [q, setQ] = useState('');
      const [state, setState] = useState({ loading: false, res: null, err: null });
      const meta = props.meta || {};

      function run() {
        let text = q.trim();
        if (props.context) text = text + '\n\n[workspace_context] ' + JSON.stringify(props.context);
        if (!text) return;
        setState({ loading: true, res: null, err: null });
        apiPost('/ask', { question: text })
          .then((r) => setState({ loading: false, res: r, err: null }))
          .catch((e) => setState({ loading: false, res: null, err: String((e && e.message) || e) }));
      }

      function unwrapToolValue(v) {
        if (!v || typeof v !== 'object') return v;
        if (v.content === undefined) return v;
        const blocks = Array.isArray(v.content) ? v.content : [{ text: String(v.content) }];
        for (const b of blocks) {
          if (b && typeof b.text === 'string') {
            const t = b.text.trim();
            if (t && (t[0] === '{' || t[0] === '[')) { try { return JSON.parse(t); } catch (e) { /* keep */ } }
          }
        }
        return v;
      }
      function normSlots(res) {
        if (!res || !res.task || !res.task.ok) return [];
        const v = unwrapToolValue(res.task.value);
        if (!v) return [];
        const cand = v.required_slots || v.slots || (v.task && (v.task.required_slots || v.task.slots)) || v.core_slots || v.slot_requirements;
        return Array.isArray(cand) ? cand : [];
      }
      function normConcepts(res) {
        if (!res || !res.localConcepts || !res.localConcepts.ok) return [];
        const v = unwrapToolValue(res.localConcepts.value);
        if (!v) return [];
        const cand = Array.isArray(v) ? v : (v.results || v.items || v.matches || v.records || v.concepts || []);
        return Array.isArray(cand) ? cand : [];
      }

      const slots = normSlots(state.res);
      const concepts = normConcepts(state.res);
      const contract = state.res && state.res.task && state.res.task.ok ? unwrapToolValue(state.res.task.value) : null;
      const kernel = state.res && state.res.kernel;

      return h('div', null,
        h('div', { className: 'obv2-card obv2-intro' },
          h('div', { className: 'obv2-h2' }, '从问题出发，而不是从证据出发'),
          h('div', { className: 'obv2-sm obv2-muted' },
            '输入一个研究问题。本面板通过宿主已注册的 ',
            h('code', null, 'ont_task'), ' 工具把它拆成核心槽（结构化任务契约），并从本地本体检索相关概念。',
            '完整的机制/策略答案由宿主智能体在主对话中、结合 ont_search_papers / ont_read_paper 等工具完成——本面板不调用模型、不自行判定 ANSWERED。'),
          h('div', { className: 'obv2-examples' },
            ['苹果耐寒机制的核心原因与证据边界是什么？', '苹果黑星病抗性机制与 QTL 能否直接用于育种？', '如何编排苹果单基因性状的回交导入？'].map((ex, i) =>
              h('button', { key: i, className: 'obv2-ex', onClick: () => setQ(ex) }, ex)))),
        props.context ? h('div', { className: 'obv2-xs obv2-muted', style: { marginBottom: 8 } },
          '工作区上下文：' + (props.context.selected_entities && props.context.selected_entities.length ? ('实体 ' + props.context.selected_entities.map((e) => e.type + ':' + e.id).join(', ')) : '无选中实体') + (props.context.selected_records ? (' · 选中记录 ' + props.context.selected_records.length) : '') + (props.context.filters ? (' · 筛选 ' + JSON.stringify(props.context.filters)) : '') + ' · ' + (props.context.workspace_id || '')) : null,
        h('div', { className: 'obv2-row' },
          h('textarea', {
            className: 'obv2-input obv2-ta', value: q, rows: 3,
            placeholder: '例如：苹果果实酸度（TA/pH）与可溶性固形物的测量口径不同，能否跨研究比较？',
            onChange: (e) => setQ(e.target.value),
          }),
          h('button', { className: 'obv2-btn primary', disabled: state.loading || !q.trim(), onClick: run }, state.loading ? '拆解中…' : '拆解核心槽')),

        state.err ? ErrBox({ error: state.err }) : null,

        state.res ? h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-row obv2-spread' },
            h('div', { className: 'obv2-h2' }, '任务契约'),
            kernel ? h(Badge, { tone: kernel.available ? 'ok' : 'err' }, kernel.available ? ('内核可用 · ' + Object.values(kernel.tools || {}).filter(Boolean).join(' / ')) : '内核不可用') : null),
          kernel && !kernel.available ? h('div', { className: 'obv2-muted obv2-sm' }, '原因：' + (kernel.reason || '未知') + '（宿主可能未挂载 ontbreed MCP 工具）') : null,
          contract ? h('div', { className: 'obv2-muted obv2-sm' },
            '意图 ' + (contract.interpreted_intent || contract.task_family || '—'),
            contract.task_family && contract.task_family !== contract.interpreted_intent ? ' · ' + contract.task_family : '',
            contract.species ? ' · 物种 ' + contract.species : '',
            contract.trait_mode && contract.trait_mode !== 'none' ? ' · 性状 ' + contract.trait_mode : '',
            contract.task_id ? ' · ' + contract.task_id : '') : null,

          slots.length ? h('div', { className: 'obv2-slots' }, slots.map((s, i) => {
            const imp = String(s.importance || s.priority || s.level || '').toUpperCase();
            const isCore = imp.includes('CORE') || imp === 'S1' || imp === 'S2' || imp === 'S3' || imp === 'S4';
            return h('div', { key: i, className: 'obv2-slot' + (isCore ? ' core' : '') },
              h('div', { className: 'obv2-row obv2-gap' },
                h(Badge, { tone: isCore ? 'warn' : 'idle' }, (s.importance || s.priority || (isCore ? 'CORE' : 'SUPPORTING')) + (s.slot_id || s.id ? ' · ' + (s.slot_id || s.id) : '')),
                s.status ? h(Badge, { tone: toneForStatus(s.status) }, s.status) : null,
                s.expected_answer_type || s.expected_type ? h('span', { className: 'obv2-muted obv2-sm' }, '期望：' + (s.expected_answer_type || s.expected_type)) : null),
              h('div', { className: 'obv2-slot-q' }, s.question_fragment || s.question || s.label || s.text || JSON.stringify(s)));
          })) : h('div', { className: 'obv2-muted obv2-sm' }, (state.res.task && state.res.task.ok) ? '已返回 ont_task 结果，但未识别到标准 slots 结构；见下方原始结果。' : '未得到 ont_task 结构化结果。'),

          concepts.length ? h('div', { className: 'obv2-sec' },
            h('div', { className: 'obv2-h3' }, '本地本体相关概念（ont_search）'),
            h('div', { className: 'obv2-chips' }, concepts.slice(0, 20).map((c, i) => {
              const id = c.id || c.term_id || c.concept_id;
              const label = c.label_zh || c.label || c.name || c.prefLabel || id;
              return h('button', { key: i, className: 'obv2-term', onClick: () => id && props.openDrawer('概念 · ' + label, h(TermDetail, { id })) }, label, id ? h('code', null, id) : null);
            }))) : null,

          h('details', { className: 'obv2-details' },
            h('summary', null, '原始内核返回（JSON）'),
            h('pre', { className: 'obv2-pre' }, JSON.stringify(state.res, null, 2))),

          h('div', { className: 'obv2-note' },
            '答案契约（WP0C）：ANSWERED 只由「所有核心槽真解」推出；声明 ANSWERED 但核心槽未解 = REJECT。',
            '证据认证与完成度是两条独立轴（cited ≠ answered）。背景材料不能解决核心槽。'),
        ) : null);
    }

    // ---------------------------------------------------------------------
    // P0-A: live research view — submits to the host Agent via /research (SSE),
    // streams tool calls + answer tokens. The panel shows only the answer and
    // sources; task decomposition / gates stay server-side (design §1/§10).
    // ---------------------------------------------------------------------
    // Product-LIVE: explicit operator UI only. Data never enters q/props.context or an Agent turn.
    function ProductLiveResults({job, onUseScope, running}) {
      const [scopes,setScopes]=useState(null),[selected,setSelected]=useState(''),[data,setData]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
      const [direction,setDirection]=useState('at_least'),[threshold,setThreshold]=useState(''),[lookup,setLookup]=useState(false);
      const seq=useRef(0),ctl=useRef(null);
      useEffect(()=>{seq.current++;ctl.current?.abort();setData(null);setError('');setBusy(false);return()=>{seq.current++;ctl.current?.abort();};},[job]);
      async function read(body){const n=++seq.current;ctl.current?.abort();const ac=new AbortController();ctl.current=ac;setBusy(true);setError('');setData(null);
        try{const r=await fetch(API+'/product_live',{method:'POST',headers:{'Content-Type':'application/json','X-OntBreeding-Local-Task':'v1','X-OntBreeding-Local-Display':'v1'},body:JSON.stringify(body),signal:ac.signal,cache:'no-store'});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'HTTP '+r.status);if(n!==seq.current)return;
          if(body.op==='scopes'){setScopes(d);setSelected('');}else setData(d);
        }catch(e){if(n===seq.current&&e.name!=='AbortError')setError(String(e.message||e));}finally{if(n===seq.current)setBusy(false);}}
      const page=offset=>read({op:'report',job_id:job,offset,limit:50});
      const line=(label,value)=>h('div',{className:'obv2-xs',key:label},h('strong',null,label+'：'),typeof value==='object'?JSON.stringify(value):String(value??'UNKNOWN'));
      return h('div',{className:'obv2-card',style:{marginTop:10}},h('div',{className:'obv2-h2'},'真实本地科研操作与结果'),
        h('p',{className:'obv2-xs obv2-muted'},'只读当前宿主完成的实际报告；读取前重新核验源数据及独立本地显示授权。不会发给 Agent。报告是已执行记录，不是再次计算。'),
        h('div',{className:'obv2-row'},h('button',{className:'obv2-btn',disabled:busy||running,onClick:()=>read({op:'scopes'})},'读取真实表型范围'),job?h('button',{className:'obv2-btn',disabled:busy||running,onClick:()=>page(0)},'打开本次实际结果'):null),
        scopes?h('div',null,h('p',{className:'obv2-xs'},'数据实际包含 '+scopes.scopes.length+' 个精确范围；记录数不等于材料身份。'),h('select',{className:'obv2-input',value:selected,disabled:busy||running,onChange:e=>setSelected(e.target.value)},h('option',{value:''},'选择实际数据范围'),scopes.scopes.map((x,i)=>h('option',{key:i,value:String(i)},JSON.stringify(x.scope)+' · 记录 '+x.source_rows))),h('div',{className:'obv2-row'},h('select',{className:'obv2-input',value:direction,onChange:e=>setDirection(e.target.value),disabled:running},h('option',{value:'at_least'},'不低于'),h('option',{value:'at_most'},'不高于')),h('input',{className:'obv2-input',type:'number',step:'any',value:threshold,placeholder:'输入原始单位阈值',onChange:e=>setThreshold(e.target.value),disabled:running}),h('label',null,h('input',{type:'checkbox',checked:lookup,disabled:running||!scopes.genotype_lookup_allowed,onChange:e=>setLookup(e.target.checked)}),'授权基因型候选查询')),h('button',{className:'obv2-btn',disabled:selected===''||busy||running||threshold.trim()===''||!Number.isFinite(Number(threshold)),onClick:()=>onUseScope(scopes.scopes[Number(selected)].scope,direction,Number(threshold),lookup&&scopes.genotype_lookup_allowed)},'采用任务条件（复核后点击执行）')):null,
        busy?h('p',{className:'obv2-xs'},'正在核验实际文件及权限…'):null,error?h('p',{className:'obv2-xs',style:{color:'#f06a6a'}},error+'。未显示任何替代结果；检查独立本地显示授权及资源。'):null,
        data?h('div',null,line('状态',data.status),line('实际范围',data.scope),line('阈值',[data.direction,data.threshold]),line('实际候选数',data.total_candidates),line('排除原因',data.exclusion_counts),line('科研执行轨迹',data.execution_trace),line('下一步',data.decision),line('后续操作',data.followup),line('实际报告 SHA256',data.report_sha256),line('源数据证明',data.source_proof),h('p',{className:'obv2-xs'},'材料身份 UNKNOWN；亲本推荐 UNKNOWN；遗传效应不允许估计；科学接受度 0。'),
          h('div',{style:{overflowX:'auto'}},h('table',{style:{width:'100%',fontSize:12}},h('thead',null,h('tr',null,['来源材料标签','原始值','候选连接状态','观测投影 SHA256'].map(x=>h('th',{key:x},x)))),h('tbody',null,data.candidates.map((x,i)=>h('tr',{key:i},h('td',null,x.accession),h('td',null,String(x.source_value)),h('td',null,data.genotype.map(g=>g.dataset+': '+(g.candidate_matches[x.accession]||'未匹配')).join('; ')||'未执行'),h('td',{style:{overflowWrap:'anywhere'}},x.projection_sha256)))))),
          h('div',{className:'obv2-row'},h('button',{className:'obv2-btn',disabled:busy||data.offset===0,onClick:()=>page(Math.max(0,data.offset-50))},'上一页'),h('span',null,`${data.offset+data.candidates.length}/${data.total_candidates}`),h('button',{className:'obv2-btn',disabled:busy||data.offset+data.candidates.length>=data.total_candidates,onClick:()=>page(data.offset+50)},'下一页')),
          data.public_research.length?h('div',null,h('strong',null,'公开文献检索回执（元数据匹配，不是语义证据）'),data.public_research.map((x,i)=>line(String(i+1),x))):null):null);
    }

    // Model proposes a public structural plan; only an operator can adopt and execute it.
    function extractRefpopPlan(text) {
      if(typeof text!=='string'||text.length>30000)return null;
      const parse=v=>{try{const p=JSON.parse(v),keys=['task','country','year','management','direction','threshold','min_trees','marker_id'];return p&&typeof p==='object'&&!Array.isArray(p)&&Object.keys(p).length===keys.length&&keys.every(k=>Object.hasOwn(p,k))&&p.task==='REFPOP_LOCAL_RESEARCH'&&['BEL','CHE','ESP','FRA','ITA'].includes(p.country)&&Number.isInteger(p.year)&&p.year>=2018&&p.year<=2022&&['1','2'].includes(p.management)&&['at_least','at_most'].includes(p.direction)&&typeof p.threshold==='number'&&Number.isFinite(p.threshold)&&p.threshold>=0&&p.threshold<=100&&Number.isInteger(p.min_trees)&&p.min_trees>=1&&p.min_trees<=20&&(p.marker_id===null||typeof p.marker_id==='string'&&/^AX-[0-9]{1,30}$/.test(p.marker_id))?p:null;}catch{return null;}};
      const direct=parse(text.trim());if(direct)return direct;const blocks=Array.from(text.matchAll(/```json\s*([\s\S]*?)```/gi));return blocks.length===1?parse(blocks[0][1]):null;
    }

    function ResearchLive(props) {
      const [q, setQ] = useState('');
      const [localMode, setLocalMode] = useState(false);
      const [liveJob,setLiveJob]=useState(null);
      const [cycleStrategy, setCycleStrategy] = useState(null);
      const [publicTopic, setPublicTopic] = useState('GENERAL');
      const [running, setRunning] = useState(false);
      const [status, setStatus] = useState('');
      const [tools, setTools] = useState([]);
      const [stream, setStream] = useState('');
      const [answer, setAnswer] = useState(null);
      const [err, setErr] = useState(null);
      const [sessionId, setSessionId] = useState(null);
      const abortRef = useRef(null);

      useEffect(() => { if (props.prefill && props.prefill.question) { setQ(props.prefill.question); if (props.onPrefillConsumed) props.onPrefillConsumed(); } }, [props.prefill]);

      useEffect(() => () => { if (abortRef.current) { try { abortRef.current.abort(); } catch (e) {} } }, []);

      async function run(cont) {
        let text = q.trim();
        if (!text || running) return;
        let payload;
        if (localMode) {
          try { payload = { mode: 'local-task-v1', task: JSON.parse(text) }; if(cycleStrategy) payload = {mode:'hybrid-cycle-v2',strategy:cycleStrategy,task:payload.task,public_topic:publicTopic}; }
          catch { setErr('本地任务必须是精确 T01 JSON；未发送、未转交 Agent。'); return; }
        } else {
          if (/^T01\s*[:{]/i.test(text) || (/^\{/.test(text) && /T01_SOURCE_SCOPED_MATERIAL_SCREEN/.test(text))) { setErr('请切换到本地科研任务模式；未发送。'); return; }
          if (props.context) text = text + '\n\n[workspace_context] ' + JSON.stringify(props.context);
          payload = { question: text, sessionId: cont ? sessionId : undefined };
        }
        setLiveJob(null); setRunning(true); setErr(null); setTools([]); setStream(''); setAnswer(null); setStatus('准备…');
        const ac = new AbortController(); abortRef.current = ac;
        try {
          const res = await fetch(API + '/research', {
            method: 'POST', headers: localMode ? { 'Content-Type': 'application/json', 'X-OntBreeding-Local-Task': 'v1' } : { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
            signal: ac.signal,
          });
          if (!res.ok || !res.body) throw new Error('HTTP ' + res.status);
          const reader = res.body.getReader();
          const dec = new TextDecoder();
          let buf = '';
          for (;;) {
            const rd = await reader.read();
            if (rd.done) break;
            buf += dec.decode(rd.value, { stream: true });
            let idx;
            while ((idx = buf.indexOf('\n\n')) >= 0) {
              const chunk = buf.slice(0, idx); buf = buf.slice(idx + 2);
              const line = chunk.split('\n').find((l) => l.indexOf('data: ') === 0);
              if (!line) continue;
              let ev; try { ev = JSON.parse(line.slice(6)); } catch (e) { continue; }
              if (ev.t === 'status') setStatus(ev.msg || '');
              else if (ev.t === 'session') setSessionId(ev.sessionId);
              else if (ev.t === 'tool') setTools((ts) => ts.concat({ name: ev.name, args: ev.args, err: false }));
              else if (ev.t === 'tool_result') setTools((ts) => ts.map((t, i) => (i === ts.length - 1 ? { name: t.name, args: t.args, err: !!ev.isError } : t)));
              else if (ev.t === 'delta') setStream((s) => s + (ev.text || ''));
              else if (ev.t === 'done') { setAnswer(ev.answer != null ? ev.answer : ''); setStatus(''); if(localMode&&/^[a-f0-9]{32}$/.test(ev.job_id||'')&&['PRIVATE_RESULT_WRITTEN','PRIVATE_HYBRID_CYCLE_WRITTEN'].includes(ev.reason))setLiveJob(ev.job_id); }
              else if (ev.t === 'error') setErr(ev.error || '未知错误');
            }
          }
        } catch (e) {
          if (e && e.name === 'AbortError') setStatus('已取消');
          else setErr(String((e && e.message) || e));
        } finally { setRunning(false); abortRef.current = null; }
      }
      function cancel() { if (abortRef.current) { try { abortRef.current.abort(); } catch (e) {} } if (!localMode && sessionId) apiPost('/cancel', { sessionId }).catch(() => {}); }
      function reset() { setLiveJob(null); setSessionId(null); setAnswer(null); setStream(''); setTools([]); setStatus(''); setErr(null); }

      function changeMode(v) { if (running) return; setCycleStrategy(null); setLocalMode(v); if(v!==localMode)setQ(''); reset(); }
      function chooseCycle(strategy) { if(running)return; if(!localMode)setQ(''); setLocalMode(true); setCycleStrategy(strategy); reset(); }
      // B5B_PLAN_EXTRACT_BEGIN
      function extractT01Plan(text) {
        if (typeof text !== 'string' || text.length > 30000) return null;
        const parse = (v) => { try { const p=JSON.parse(v); if (!p || typeof p!=='object' || Array.isArray(p) || p.task!=='T01_SOURCE_SCOPED_MATERIAL_SCREEN') return null;
          const keys=['task','scope','direction','threshold','lookup_genotype']; if(Object.keys(p).length!==keys.length||!keys.every(k=>Object.prototype.hasOwnProperty.call(p,k))||!Array.isArray(p.scope)||p.scope.length!==8||!['Malus domestica','Prunus avium','Prunus persica'].includes(p.scope[0])||typeof p.scope[1]!=='string'||!p.scope[1].trim()||typeof p.scope[2]!=='string'||!p.scope[2].trim()||!['at_most','at_least'].includes(p.direction)||typeof p.threshold!=='number'||!Number.isFinite(p.threshold)||typeof p.lookup_genotype!=='boolean')return null;
          return p; } catch { return null; } };
        const direct=parse(text.trim()); if(direct)return direct;
        const blocks=Array.from(text.matchAll(/```json\s*([\s\S]*?)```/gi));
        if(blocks.length!==1)return null;
        return parse(blocks[0][1]);
      }
      // B5B_PLAN_EXTRACT_END
      const proposedPlan = !localMode && !running && answer != null ? extractT01Plan(answer) : null;
      function adoptPlan() { if (!proposedPlan || running) return; setLocalMode(true); setCycleStrategy(null); setQ(JSON.stringify(proposedPlan,null,2)); reset(); }
      const refpopPlan=!localMode&&!running&&answer!=null?extractRefpopPlan(answer):null;
      const shown = answer != null ? answer : stream;
      const RE_CITE = /(https?:\/\/[^\s\)\]，。；]+|PMC\d{6,}|10\.\d{4,9}\/[^\s\)\]，。；]+|\[\d+\])/g;
      function linkifyLine(line) {
        const parts = []; let last = 0; let m; RE_CITE.lastIndex = 0; let i = 0;
        while ((m = RE_CITE.exec(line))) {
          if (m.index > last) parts.push(line.slice(last, m.index));
          const tok = m[0]; let href = tok;
          if (/^PMC/.test(tok)) href = 'https://www.ncbi.nlm.nih.gov/pmc/articles/' + tok + '/';
          else if (/^10\./.test(tok)) href = 'https://doi.org/' + tok;
          else if (tok.charAt(0) === '[') href = '#obv2-ref-' + tok.slice(1, -1);
          parts.push(h('a', { key: 'a' + i++, href: href, target: tok.charAt(0) === '[' ? undefined : '_blank', rel: 'noreferrer', style: { color: '#7aa2f7', textDecoration: 'underline' } }, tok));
          last = m.index + tok.length;
        }
        if (last < line.length) parts.push(line.slice(last));
        return parts;
      }
      function answerLines(text) {
        return String(text || '').split('\n').map((ln, i) => {
          const mm = /^\s*(\d+)\.\s/.exec(ln);
          return h('div', { key: i, id: mm ? ('obv2-ref-' + mm[1]) : undefined, style: { minHeight: 14, whiteSpace: 'pre-wrap' } }, linkifyLine(ln));
        });
      }
      return h('div', null,
        h('div', { className: 'obv2-card obv2-intro' },
          h('div', { className: 'obv2-h2' }, '科学研究'),
          h('div', { className: 'obv2-sm obv2-muted' }, '提出问题 → 宿主 Agent 用你当前的模型，先查本地知识与真实数据（ont_find_* / 本体 / 文献），不足再检索；直接给出带参考文献的科研答案，并说明证据层级与仍存缺口。'),
          h('div', { className: 'obv2-examples' },
            ['苹果果实可滴定酸相关 QTL 分布在哪些染色体？', '查 Fuji 的种质护照记录并按原产国统计。', '苹果黑星病抗性机制与能否直接用于育种？'].map((ex, i) =>
              h('button', { key: i, className: 'obv2-ex', disabled: localMode || running, onClick: () => setQ(ex) }, ex)))),
        h('div', {className:'obv2-row', style:{marginBottom:8}},
          h('button',{className:'obv2-btn'+(!localMode?' primary':''),disabled:running,onClick:()=>changeMode(false)},'现有 Agent 研究'),
          props.openRefpop?h('button',{className:'obv2-btn',disabled:running,onClick:()=>props.openRefpop(null)},'已安装 REFPOP · 真实本地科研'):null,
          h('button',{className:'obv2-btn'+(localMode&&!cycleStrategy?' primary':''),disabled:running,onClick:()=>changeMode(true)},'本地科研任务 T01'),
          h('button',{className:'obv2-btn'+(cycleStrategy==='public-first'?' primary':''),disabled:running,onClick:()=>chooseCycle('public-first')},'混合科研：公开方法优先'),
          h('button',{className:'obv2-btn'+(cycleStrategy==='reviewed-feedback'?' primary':''),disabled:running,onClick:()=>chooseCycle('reviewed-feedback')},'混合科研：受审结果反馈'),
          localMode?h('button',{className:'obv2-btn',disabled:running,onClick:()=>setQ(JSON.stringify({task:'T01_SOURCE_SCOPED_MATERIAL_SCREEN',scope:['Prunus persica','填写精确来源标签','填写精确性状标签',null,null,null,null,null],direction:'at_least',threshold:null,lookup_genotype:false},null,2))},'填写任务模板'):null),
        h('div',{className:'obv2-xs obv2-muted',style:{marginBottom:8}},cycleStrategy ? (cycleStrategy==='public-first'?'原 Agent 仅接收固定公开方法问题；本地数据不进入模型。':'仅在独立派生结果许可允许时反馈两个布尔字段；默认阻断。')+' 需要经过真实隔离审查的宿主会话。最多两轮 Agent 方法研究；本地执行与证据保存在私有目录。八字段 scope 同 T01。' : localMode?'此模式直接调度本地科研任务，不提交当前问题、工作区上下文或私有结果到 Agent。需要真实本地调用许可；结果保存在本地私有目录。八字段 scope 顺序：物种、来源、性状、单位、年份、处理、重复、方法。':'现有 Agent 研究使用当前模型及已注册工具；不要在此模式粘贴受限数据。可使用 ont_hybrid_task_contract 规划科研任务；它不读取数据。'),
        cycleStrategy ? h('div',{className:'obv2-row',style:{marginBottom:8}}, h('span',{className:'obv2-xs obv2-muted'},'公开研究主题（主动选择，发送给现有 Agent；不含本地记录）'),h('select',{className:'obv2-input',disabled:running,value:publicTopic,onChange:e=>setPublicTopic(e.target.value)},[['GENERAL','通用方法'],['PEACH_SSC','桃 SSC'],['CHERRY_CRACKING','甜樱桃裂果'],['CHERRY_FIRMNESS','甜樱桃硬度'],['APPLE_ARCHITECTURE','苹果树体架构']].map(([id,label])=>h('option',{key:id,value:id},label)))) : null,
        !localMode && props.context ? h('div', { className: 'obv2-xs obv2-muted', style: { marginBottom: 8 } },
          '工作区上下文：' + (props.context.selected_entities && props.context.selected_entities.length ? ('实体 ' + props.context.selected_entities.map((e) => e.type + ':' + e.id).join(', ')) : '无选中实体') + (props.context.selected_records ? (' · 选中记录 ' + props.context.selected_records.length) : '') + (props.context.filters ? (' · 筛选 ' + JSON.stringify(props.context.filters)) : '') + ' · ' + (props.context.workspace_id || '')) : null,
        h('div', { className: 'obv2-row' },
          h('textarea', { className: 'obv2-input obv2-ta', rows: localMode ? 10 : 3, value: q, placeholder: localMode ? '粘贴经确认的精确 T01 JSON 任务…' : '输入一个果树育种 / 遗传研究问题…', onChange: (e) => setQ(e.target.value) }),
          h('div', { style: { display: 'flex', flexDirection: 'column', gap: 6 } },
            h('button', { className: 'obv2-btn primary', disabled: running || !q.trim(), onClick: () => run(false) }, running ? '研究中…' : (cycleStrategy ? '启动混合科研循环' : localMode ? '执行本地任务' : '开始研究')),
            sessionId ? h('button', { className: 'obv2-btn', disabled: running, onClick: () => run(true) }, '同一会话继续追问') : null,
            running ? h('button', { className: 'obv2-btn', onClick: cancel }, '停止') : null,
            sessionId ? h('button', { className: 'obv2-btn', onClick: reset }, '新会话') : null)),
        status ? h('div', { className: 'obv2-sm obv2-muted', style: { marginTop: 8 } }, (running ? '⏳ ' : '') + status) : null,
        tools.length ? h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 10 } },
          tools.map((t, i) => h('span', { key: i, className: 'obv2-chip', style: t.err ? { color: '#f06a6a' } : null }, '🔧 ' + t.name + (t.args ? ' ' + String(t.args).slice(0, 48) : '')))) : null,
        err ? ErrBox({ error: err }) : null,
        proposedPlan ? h('div',{className:'obv2-row',style:{marginTop:8}},h('button',{className:'obv2-btn',onClick:adoptPlan},'采用 Agent 拟议 T01 计划（复核后执行）'),h('span',{className:'obv2-xs obv2-muted'},'仅采用结构，不自动执行，不证明范围存在或科学正确。')) : null,
        refpopPlan&&props.openRefpop?h('div',{className:'obv2-row'},h('button',{className:'obv2-btn',onClick:()=>props.openRefpop(refpopPlan)},'采用 REFPOP 计划（本地复核，不自动执行）')):null,
        shown ? h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h2' }, answer != null ? '答案' : '生成中…'),
          h('div', { style: { lineHeight: 1.65, fontSize: 13 } }, answerLines(shown))) : null,
        localMode?h(ProductLiveResults,{job:liveJob,running,onUseScope:(scope,direction,threshold,lookup_genotype)=>{setQ(JSON.stringify({task:'T01_SOURCE_SCOPED_MATERIAL_SCREEN',scope,direction,threshold,lookup_genotype},null,2));setLiveJob(null);}}):null,
        sessionId ? h('div', { className: 'obv2-xs obv2-muted', style: { marginTop: 14 } }, '宿主研究会话：' + sessionId) : null);
    }

    // ---------------------------------------------------------------------
    // P0-B: scientific data workspace — real /q rows (search / paginate / detail)
    // ---------------------------------------------------------------------
    function DataLive(props) {
      const ENT = {
        germplasm: { label: '种质资源', op: 'germplasm', filters: [{ k: 'q', ph: '品种/名称，如 Fuji' }],
          cols: [['Name', '名称'], ['Accession', '登记号'], ['Cultivar', '品种'], ['Country', '来源国'], ['Dataset', '数据集']],
          help: '护照记录≠表型；记录数≠独立品种数。' },
        accession: { label: '种质护照 (Genesys)', op: 'accession', filters: [{ k: 'q', ph: '名称 / ACCENUMB' }, { k: 'source', ph: 'genesys_malus', def: 'genesys_malus' }],
          cols: [['ACCENAME', '名称'], ['ACCENUMB', '编号'], ['INSTCODE', '机构'], ['ORIGCTY', '原产国'], ['SPECIES', '物种']],
          help: '护照身份/地理；无表型无基因型。' },
        gene: { label: '基因与功能', op: 'gene', filters: [{ k: 'name', ph: '基因ID或符号，如 ALMT9 / MD16G1045200' }],
          cols: [['gene_id', '基因ID'], ['symbol', '符号'], ['match_type', '匹配'], ['chr', '染色体'], ['start', '起点'], ['end', '终点'], ['transcript_count', '转录本']],
          help: '符号/别名匹配是最佳同源，非同一功能基因；用坐标核验。' },
        marker: { label: '遗传标记', op: 'marker', filters: [{ k: 'chr', ph: 'Chr16', def: 'Chr16' }, { k: 'start', ph: '起点', def: '1000000' }, { k: 'end', ph: '终点', def: '3000000' }, { k: 'assembly', ph: 'GDDH13', def: 'GDDH13' }],
          cols: [['Marker Name', '标记'], ['Landmark', '染色体'], ['Genome Position (Start)', '起点'], ['Genome Position (Stop)', '终点'], ['Marker Type', '类型'], ['Genome', '组装']],
          help: '位点≠基因型；非数字坐标拒绝；跨组装不连接。' },
        qtl: { label: 'QTL / GWAS', op: 'qtl', filters: [{ k: 'concept', ph: '已登记的标准概念ID（可留空）' }, { k: 'organism', ph: 'apple', def: 'apple' }, { k: 'trait', ph: '可选：性状文本' }],
          cols: [['QTL/GWAS Label', '记录'], ['Trait Name', '性状'], ['Organism', '物种'], ['Location', '位置'], ['Genome', '组装'], ['Map', '遗传图'], ['Start (cM)', 'cM起'], ['Stop (cM)', 'cM止'], ['Dataset', '数据集'], ['statistic_scale', '统计尺度']],
          help: '统计关联≠因果；P 值尺度不明不排序；重叠≠同一位点。' },
        phenotype: { label: '表型数据', op: 'phenotype', filters: [{ k: 'q', ph: '品种/材料名，如 Alkmene' }, { k: 'trait', ph: '性状关键词，如 Firmness' }],
          cols: [['accession', '材料'], ['species', '物种'], ['trait', '性状'], ['value', '值'], ['unit', '单位'], ['year', '年'], ['treatment', '处理'], ['source', '来源']],
          help: 'GDR 出版物数据集观测值（苹果树体结构 23.6k + 甜樱桃裂果/硬度 1.5k）；观测≠遗传估计；跨数据集口径不可合并。' },
        sequence: { label: '序列资源', op: 'sequence', filters: [{ k: 'id', ph: '转录本/蛋白 ID，如 MD00G1000100' }, { k: 'kind', ph: 'mrna | prot', def: 'mrna' }],
          cols: [['id', 'ID'], ['kind', '类型'], ['length', '长度']], help: '真实 FASTA；可复制/导出序列。' },
      };
      const TABS = ['germplasm', 'accession', 'gene', 'marker', 'qtl', 'phenotype', 'sequence'];
      const [entity, setEntity] = useState('germplasm');
      const [filters, setFilters] = useState({});
      const [rows, setRows] = useState([]);
      const [total, setTotal] = useState(null);
      const [offset, setOffset] = useState(0);
      const [loading, setLoading] = useState(false);
      const [err, setErr] = useState(null);
      const [selected, setSelected] = useState([]);
      const [ran, setRan] = useState(false);
      const [groups, setGroups] = useState(null);
      const [track, setTrack] = useState(null);
      const LIMIT = 20;
      const cfg = ENT[entity];
      function cell(v) { const s = v == null ? '' : String(v); return s.length > 60 ? s.slice(0, 60) + '…' : s; }
      function fv(k) { return filters[k] != null ? filters[k] : ''; }
      function setF(k, v) { setFilters((o) => Object.assign({}, o, { [k]: v })); }
      function payload(off, ent, filt) {
        ent = ent || entity; filt = filt || filters;
        const c2 = ENT[ent];
        const p = { op: c2.op, limit: LIMIT, offset: off };
        (c2.filters || []).forEach((f) => { const v = filt[f.k] != null ? filt[f.k] : ''; if (v !== '') p[f.k] = (f.k === 'start' || f.k === 'end') ? Number(v) : v; else if (f.def) p[f.k] = f.def; });
        return p;
      }
      function run(off, ent, filt) {
        const c2 = ENT[ent || entity];
        if (c2.empty) { setRows([]); setTotal(0); setRan(true); return; }
        off = off || 0;
        setLoading(true); setErr(null); setOffset(off); setSelected([]);
        const qs = new URLSearchParams(); const p = payload(off, ent, filt);
        for (const k in p) if (p[k] !== undefined && p[k] !== null && p[k] !== '') qs.set(k, String(p[k]));
        fetch(API + '/q?' + qs.toString()).then((r) => r.json()).then((d) => {
          if (!d.ok) throw new Error(d.error || 'query failed');
          if (d.status === 'ERROR') throw new Error(d.error || 'query error');
          setRows(d.rows || []); setTotal(typeof d.total === 'number' ? d.total : null); setRan(true); setLoading(false);
        }).catch((e) => { setErr(String((e && e.message) || e)); setLoading(false); setRan(true); });
      }
      // 模板工作流（R1B）：一键进入 W01–W03 的真实数据查询入口
      const TEMPLATES = [
        { id: 'W01', label: 'W01 性状遗传基础', desc: '概念 → QTL/GWAS 位点', go: () => { setEntity('qtl'); setRows([]); setFilters({}); setRan(false); setGroups(null); setTrack(null); setSelected([]); } },
        { id: 'W02', label: 'W02 区间候选基因', desc: '选 QTL → 定位 → 邻近基因', go: () => props.askAgent('W02 区间候选基因探索：请在知识探索或科研数据中选定一个 QTL（或给我 chr/start/end 区间），提取区间内基因、汇总功能注释与文献线索，并说明位置候选的局限。', { workflow: 'W02' }) },
        { id: 'W03', label: 'W03 基因功能证据', desc: '基因 → 注释/文献 → 证据判断', go: () => { setEntity('gene'); setRows([]); setRan(false); setFilters({}); } },
        { id: 'W04', label: 'W04 种质资源调查', desc: '品种 → 护照 → 研究', go: () => { setEntity('germplasm'); setRows([]); setFilters({}); setRan(false); setGroups(null); setTrack(null); setSelected([]); } },
      ];
      function runAgg() {
        let p = null;
        if (entity === 'germplasm') p = { op: 'aggregate', dataset: 'gdr_germplasm', group_by: 'Country' };
        else if (entity === 'qtl') p = { op: 'aggregate', dataset: 'gdr_qtl', group_by: 'Linkage Group', concept: fv('concept') || '', organism: fv('organism') || 'apple', trait: fv('trait') || '' };
        if (!p) return;
        setGroups(null); setErr('聚合暂缓：尚未验证当前筛选与聚合查询使用同一记录集合。请导出查询结果核查。'); return;
        const qs = new URLSearchParams(); for (const k in p) qs.set(k, String(p[k]));
        fetch(API + '/q?' + qs.toString()).then((r) => r.json()).then((d) => { if (!d.ok) throw new Error(d.error || 'agg failed'); if (d.status === 'ERROR') throw new Error(d.error || 'agg error'); setGroups(d.groups || []); }).catch((e) => setErr(String((e && e.message) || e)));
      }
      function runTrack() {
        const row = (selected[0] && selected[0].row) || rows[0];
        if (!row) { setTrack({ err: '先查询一条 QTL 记录，再打开定位视图' }); return; }
        const loc = String(row['Location'] || '');
        const m = /^(Chr[0-9A-Za-z]+):([0-9]+)/.exec(loc);
        const asm = row['Genome'] || 'GDDH13';
        const cm = { map: row['Map'] || '', lg: row['Linkage Group'] || '', start: row['Start (cM)'], stop: row['Stop (cM)'] };
        if (!m) { setTrack({ err: '该记录无物理位置（Location=' + (loc || '空') + '），仅有遗传图/标记名坐标，不叠加 bp 轴', cm }); return; }
        const c = parseInt(m[2], 10); const lo = Math.max(0, c - 100000); const hi = c + 100000;
        const qs = new URLSearchParams({ op: 'nearby', chr: m[1], start: String(lo), end: String(hi), assembly: asm, organism: 'apple', limit: '50' });
        setTrack({ loading: true, chr: m[1], lo, hi, asm, cm });
        fetch(API + '/q?' + qs.toString()).then((r) => r.json()).then((d) => {
          if (!d.ok || d.status === 'ERROR') throw new Error(d.error || 'track failed');
          setTrack({ chr: m[1], lo, hi, center: c, asm, markers: d.markers || [], qtls: d.qtls || [], loc, cm });
        }).catch((e) => setTrack({ err: String((e && e.message) || e), cm }));
      }
      function showRow(row) {
        const body = h('div', null,
          h('div', { className: 'obv2-sm obv2-muted' }, cfg.help || ''),
          h('div', { className: 'obv2-sec' }, Object.keys(row).filter((k) => typeof row[k] !== 'object').map((k) => h('div', { key: k, className: 'obv2-relrow' }, h('b', null, k + '：'), String(row[k])))),
          row.transcripts ? h('div', { className: 'obv2-sec obv2-sm' }, '转录本：' + ((row.transcripts.map((t) => t.mrna_id).join(', ')) || '无')) : null,
          props.openKnowledge ? h('button', { className: 'obv2-btn', style: { marginTop: 8 }, onClick: () => props.openKnowledge(entity, row) }, '在知识探索中查看') : null,
          h('div', { className: 'obv2-sec' }, h('details', null, h('summary', { className: 'obv2-muted obv2-sm' }, '原始 JSON（高级）'), h('pre', { className: 'obv2-pre' }, JSON.stringify(row, null, 2)))));
        props.openDrawer('记录详情', body);
      }
      function toggle(row, idx) {
        setSelected((sel) => { const exists = sel.find((s) => s.key === idx); return exists ? sel.filter((s) => s.key !== idx) : sel.concat({ key: idx, row }); });
      }
      function download(name, text, mime) { try { const blob = new Blob([text], { type: mime + ';charset=utf-8' }); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); } catch (e) { setErr(String(e)); } }
      function exportAs(kind) {
        const cols = cfg.cols.map((c) => c[0]);
        if (kind === 'json') { download('ontbreed_' + entity + '.json', JSON.stringify(rows, null, 2), 'application/json'); return; }
        const head = cfg.cols.map((c) => '"' + c[1] + '"').join(',');
        const lines = rows.map((r) => cols.map((c) => '"' + String(r[c] == null ? '' : r[c]).replace(/"/g, '""') + '"').join(','));
        download('ontbreed_' + entity + '.csv', head + '\n' + lines.join('\n'), 'text/csv');
      }
      function exportAll() {
        const base = payload(0);
        const q0 = new URLSearchParams();
        for (const k in base) if (base[k] !== undefined && base[k] !== null && base[k] !== '') q0.set(k, String(base[k]));
        q0.set('limit', '500'); q0.set('offset', '0');
        setErr(null); setLoading(true);
        fetch(API + '/q?' + q0.toString()).then((r) => r.json()).then(async (d0) => {
          if (!d0.ok || d0.status === 'ERROR') throw new Error(d0.error || 'export failed');
          let all = d0.rows || [];
          const total = typeof d0.total === 'number' ? d0.total : all.length;
          let off = all.length;
          while (off < total && off < 20000) {
            const qs = new URLSearchParams(q0.toString()); qs.set('offset', String(off));
            const d = await fetch(API + '/q?' + qs.toString()).then((r) => r.json());
            if (!d.ok || d.status === 'ERROR') break;
            const rs = d.rows || []; if (!rs.length) break;
            all = all.concat(rs); off = all.length;
          }
          const cols = cfg.cols.map((c) => c[0]);
          const head = cfg.cols.map((c) => '"' + c[1] + '"').join(',');
          const lines = all.map((r) => cols.map((c) => '"' + String(r[c] == null ? '' : r[c]).replace(/"/g, '""') + '"').join(','));
          download('ontbreed_' + entity + '_all.csv', head + '\n' + lines.join('\n'), 'text/csv');
          setLoading(false);
        }).catch((e) => { setErr(String((e && e.message) || e)); setLoading(false); });
      }
      function askAgent() {
        const sel = selected.slice(0, 5).map((s) => s.row);
        const ids = sel.map((r) => r.gene_id || r['Marker Name'] || r['QTL/GWAS Label'] || r.Name || r.id || r.ACCENUMB || '').filter(Boolean);
        const question = '我在科研数据中选取了 ' + selected.length + ' 条「' + cfg.label + '」记录' + (ids.length ? '（' + ids.join('，') + '）' : '') + '，筛选条件 ' + JSON.stringify(filters) + '。请基于这些真实记录，说明其科研含义、可进行的后续查询（如邻近基因/标记/QTL、文献功能证据），并指出证据层级与限制。';
        props.askAgent(question, { entity, filters, selected_records: sel });
      }
      const head = h('div', { className: 'obv2-h2' }, '科研数据');
      const intro = h('div', { className: 'obv2-sm obv2-muted' }, '按科研对象查询本地真实数据；字段显式、来源可溯；缺失如实为空，不造表型/基因型。');
      const tplRow = h('div', { className: 'obv2-row obv2-wrap', style: { marginTop: 8, gap: 6 } },
        h('span', { className: 'obv2-xs obv2-muted', style: { alignSelf: 'center' } }, '模板工作流：'),
        TEMPLATES.map((w) => h('button', { key: w.id, className: 'obv2-btn obv2-mini', title: w.desc, onClick: w.go }, w.label)));
      const tabs = h('div', { className: 'obv2-chips', style: { marginTop: 8 } },
        TABS.map((t) => h('button', { key: t, className: 'obv2-btn' + (entity === t ? ' primary' : ''), onClick: () => { setEntity(t); setRows([]); setTotal(null); setSelected([]); setRan(false); setErr(null); } }, ENT[t].label)));
      let inner;
      if (cfg.empty) {
        inner = h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-muted obv2-sm' }, '本地暂无按品种的表型测量记录（raw 无表型矩阵）。可发起外部研究，不编造数值。'),
          h('button', { className: 'obv2-btn', style: { marginTop: 8 }, onClick: () => props.askAgent('请研究某一苹果性状是否有公开表型测量数据，说明数据来源与可比性；本地无表型矩阵。', { entity: 'phenotype' }) }, '交给 Agent 研究'));
      } else {
        const filterInputs = (cfg.filters || []).map((f) => h('input', { key: f.k, className: 'obv2-input', style: { maxWidth: 220 }, value: fv(f.k), placeholder: f.ph, onChange: (e) => setF(f.k, e.target.value), onKeyDown: (e) => { if (e.key === 'Enter') run(0); } }));
        const filterRow = h('div', { className: 'obv2-row obv2-wrap', style: { marginTop: 8, gap: 8 } },
          filterInputs.concat([
            h('button', { key: 'go', className: 'obv2-btn primary', disabled: loading, onClick: () => run(0) }, loading ? '查询…' : '查询'),
            (entity === 'germplasm' || entity === 'qtl') ? h('button', { key: 'agg', className: 'obv2-btn', onClick: runAgg }, entity === 'germplasm' ? '按来源国统计' : '按染色体(LG)统计') : null,
            entity === 'qtl' ? h('button', { key: 'tk', className: 'obv2-btn', onClick: runTrack }, '定位视图 ±100kb') : null,
          ]));
        const helpRow = h('div', { className: 'obv2-xs obv2-muted', style: { marginTop: 6 } }, cfg.help || '');
        let tableBlock;
        if (rows.length) {
          const ths = cfg.cols.map((c) => h('th', { key: c[0], style: { textAlign: 'left', padding: '4px 6px', borderBottom: '1px solid var(--dsw-alias-border-l1,#2a2f36)', whiteSpace: 'nowrap' } }, c[1]));
          const thead = h('thead', null, h('tr', null, [h('th', { key: '_sel' })].concat(ths)));
          const trs = rows.map((row, i) => {
            const on = !!selected.find((s) => s.key === i);
            const check = h('td', { key: '_sel', style: { padding: '4px 6px' } }, h('input', { type: 'checkbox', checked: on, onChange: () => toggle(row, i), onClick: (e) => e.stopPropagation() }));
            const tds = cfg.cols.map((c) => h('td', { key: c[0], style: { padding: '4px 6px', borderBottom: '1px solid var(--dsw-alias-border-l1,#22272e)', verticalAlign: 'top' }, onClick: () => showRow(row) }, cell(row[c[0]])));
            return h('tr', { key: i, style: { cursor: 'pointer', background: on ? 'rgba(40,104,76,.12)' : undefined } }, [check].concat(tds));
          });
          const table = h('table', { style: { width: '100%', borderCollapse: 'collapse', fontSize: 12 } }, thead, h('tbody', null, trs));
          const prev = h('button', { key: 'p', className: 'obv2-btn', disabled: offset <= 0, onClick: () => run(Math.max(0, offset - LIMIT)) }, '上一页');
          const info = h('span', { key: 'i', className: 'obv2-muted obv2-sm' }, '第 ' + (offset + 1) + '–' + (offset + rows.length) + (total != null ? ' / 共 ' + total : ''));
          const next = h('button', { key: 'n', className: 'obv2-btn', disabled: !(total == null ? rows.length >= LIMIT : offset + LIMIT < total), onClick: () => run(offset + LIMIT) }, '下一页');
          const csv = h('button', { key: 'c', className: 'obv2-btn', onClick: () => exportAs('csv') }, '导出 CSV');
          const js = h('button', { key: 'j', className: 'obv2-btn', onClick: () => exportAs('json') }, '导出 JSON');
          const allBtn = h('button', { key: 'all', className: 'obv2-btn', onClick: exportAll }, '导出全部');
          const pager = h('div', { className: 'obv2-row', style: { marginTop: 8, gap: 8, flexWrap: 'wrap' } },
            [prev, info, next, csv, js, allBtn].concat(selected.length ? [h('button', { key: 'a', className: 'obv2-btn primary', onClick: askAgent }, '选中 ' + selected.length + ' 条 → 交给 Agent')] : []));
          tableBlock = h('div', { className: 'obv2-sec' }, h('div', { style: { overflow: 'auto' } }, table), pager);
        } else if (loading) {
          tableBlock = Spinner();
        } else {
          tableBlock = h('div', { className: 'obv2-muted obv2-sm', style: { marginTop: 10 } }, ran ? '无匹配记录。' : '设定筛选后查询真实记录。点击行查看详情，勾选后可交给 Agent。');
        }
        let trackCard = null;
        if (track) {
          const posOf = (s) => { const q = /:(\d+)/.exec(String(s || '')); return q ? parseInt(q[1], 10) : null; };
          const pct = (v) => Math.max(0, Math.min(100, (v - track.lo) / (track.hi - track.lo) * 100));
          const axis = track.err ? null : h('div', { style: { position: 'relative', height: 46, background: 'rgba(20,24,30,.6)', borderRadius: 4, border: '1px solid var(--dsw-alias-border-l1,#2a2f36)', marginTop: 6 } },
            h('div', { style: { position: 'absolute', left: 0, right: 0, top: 23, height: 1, background: '#3a4553' } }),
            (track.markers || []).slice(0, 60).map((mk, i) => { const p = Number(mk['Genome Position (Start)']); if (!isFinite(p)) return null; return h('div', { key: 'm' + i, title: (mk['Marker Name'] || '') + ' @' + p, style: { position: 'absolute', left: pct(p) + '%', top: 10, width: 1, height: 26, background: '#7aa2f7' } }); }),
            (track.qtls || []).slice(0, 30).map((q, i) => { const p = posOf(q['Location']); if (p == null) return null; return h('div', { key: 'q' + i, title: (q['QTL/GWAS Label'] || '') + ' @' + q['Location'], style: { position: 'absolute', left: pct(p) + '%', top: 20, width: 7, height: 7, background: '#e0af68', transform: 'rotate(45deg)' } }); }),
            h('div', { style: { position: 'absolute', left: 4, top: 1, fontSize: 10, color: '#8b949e' } }, String(track.lo)),
            h('div', { style: { position: 'absolute', right: 4, top: 1, fontSize: 10, color: '#8b949e' } }, String(track.hi)),
            h('div', { style: { position: 'absolute', left: 0, right: 0, bottom: 1, textAlign: 'center', fontSize: 10, color: '#8b949e' } }, (track.chr || '') + ' · 物理 bp 轴（组装 ' + track.asm + '）'));
          trackCard = h('div', { className: 'obv2-sec' },
            h('div', { className: 'obv2-h3' }, '染色体定位视图'),
            track.err ? h('div', { className: 'obv2-sm' }, track.err) : axis,
            track.cm && (track.cm.map || track.cm.start != null) ? h('div', { className: 'obv2-xs obv2-muted', style: { marginTop: 4 } }, '遗传图坐标（cM，不叠加到 bp 轴）：Map ' + (track.cm.map || '—') + ' · LG ' + (track.cm.lg || '—') + ' · cM ' + (track.cm.start != null ? track.cm.start : '—') + '–' + (track.cm.stop != null ? track.cm.stop : '—')) : null,
            !track.err && track.markers && track.markers.length ? h('div', { className: 'obv2-xs', style: { marginTop: 4 } }, '附近标记（位点≠基因型）：' + track.markers.slice(0, 8).map((m) => m['Marker Name']).join(', ')) : null,
            !track.err && track.qtls && track.qtls.length ? h('div', { className: 'obv2-xs' }, '附近 QTL（关联≠因果）：' + track.qtls.slice(0, 5).map((q) => q['QTL/GWAS Label'] || q['Location']).join(', ')) : null);
        }
        inner = h('div', null, filterRow, helpRow, err ? ErrBox({ error: err }) : null,
          groups ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '统计（全量 SQL GROUP BY · 记录数≠独立品种数）'), h('div', { className: 'obv2-sm' }, groups.slice(0, 12).map((gp) => (gp.grp || '(空)') + ' : ' + gp.n).join(' · '))) : null,
          trackCard,
          tableBlock);
      }
      return h('div', null, h('div', { className: 'obv2-card' }, head, intro, tplRow, tabs, inner));
    }

    // ---------------------------------------------------------------------
    // Settings: internal asset inventory + evidence registry (not a main workspace)
    // ---------------------------------------------------------------------
    function SettingsView(props) {
      const assets = useApi('/assets', []);
      const ev = useApi('/evidence', []);
      const hc = useApi('/health', []);
      if (assets.loading) return Spinner();
      const a = assets.data || {};
      const raw = a.rawTree || [];
      const sources = (ev.data && ev.data.items) || [];
      const total = (ev.data && ev.data.total) || sources.length;
      return h('div', null,
        h('div', { className: 'obv2-card' },
          h('div', { className: 'obv2-h2' }, '设置 · 资产与证据'),
          h('div', { className: 'obv2-sm obv2-muted' }, '内部数据管理与证据登记，不属于主研究工作区。'),
          hc.data && hc.data.dataEngine ? h('div', { className: 'obv2-sm', style: { marginTop: 6 } }, '数据引擎：' + (hc.data.dataEngine.built ? '已构建 ✓' : '未构建') + ' · ' + hc.data.dataEngine.db) : null,
          h('div', { className: 'obv2-h3', style: { marginTop: 10 } }, '本地资产（raw）'),
          h('div', null, raw.map((g, i) => h('div', { key: i, className: 'obv2-sm' }, (g.name || g.dir || g) + ' — ' + ((g.files && g.files.length) || g.count || 0) + ' 文件')))),
        h('div', { className: 'obv2-card', style: { marginTop: 10 } },
          h('div', { className: 'obv2-h3' }, '证据来源登记（' + total + '）'),
          h('div', { style: { maxHeight: 280, overflow: 'auto' } },
            sources.slice(0, 80).map((s, i) => h('div', { key: i, className: 'obv2-sm' }, (s.id || '') + ' · ' + (s.title || s.label || ''))))),
        h('div', { className: 'obv2-card', style: { marginTop: 10 } },
          h('div', { className: 'obv2-h3' }, '开发者调试'),
          h('div', { className: 'obv2-sm obv2-muted' }, '本体全图、规则登记与映射登记已移至内部调试区，不属于科研工作区。'),
          h('button', { className: 'obv2-btn', style: { marginTop: 6 }, onClick: props.openDebug }, '进入调试区')));
    }

    function MiniGraph(props) {
      const nodes = props.nodes || [];
      const edges = props.edges || [];
      const focus = props.focus;
      if (!nodes.length) return h('div', { className: 'obv2-muted obv2-sm' }, '无可显示子图。');
      const W = 720, H = 340, cx = W / 2, cy = H / 2;
      const others = nodes.filter((n) => n.id !== focus);
      const pos = new Map();
      pos.set(focus, { x: cx, y: cy });
      others.forEach((n, i) => { const ang = (2 * Math.PI * i) / Math.max(1, others.length); const r = 120 + (i % 2) * 40; pos.set(n.id, { x: cx + r * Math.cos(ang), y: cy + r * Math.sin(ang) }); });
      const fmt = (s) => (String(s || '').length > 16 ? String(s).slice(0, 16) + '…' : s);
      const edgeEls = edges.map((e, i) => { const a = pos.get(e.s), b = pos.get(e.o); if (!a || !b) return null; const m = predMeta(e.p); return h('g', { key: 'e' + i }, h('line', { x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: '#4b6b5d', strokeWidth: 1.2, strokeDasharray: (m.kind === 'recommendation' || m.kind === 'mapping') ? '5,4' : undefined }), h('text', { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 - 2, fill: '#9aa0a6', fontSize: 9, textAnchor: 'middle' }, fmt(m.zh || e.p))); });
      const nodeEls = nodes.map((n) => { const p = pos.get(n.id); const isF = n.id === focus; return h('g', { key: n.id, style: { cursor: 'pointer' }, onClick: () => props.onPick && props.onPick(n) }, h('circle', { cx: p.x, cy: p.y, r: isF ? 14 : 8, fill: isF ? '#28684C' : '#3a4a44', stroke: '#8fb7a5', strokeWidth: isF ? 2 : 1 }), h('text', { x: p.x, y: p.y + (isF ? 26 : 20), fill: '#dfe7e2', fontSize: isF ? 12 : 10, textAnchor: 'middle' }, fmt(n.l || n.id))); });
      return h('svg', { viewBox: '0 0 ' + W + ' ' + H, style: { width: '100%', height: 340, background: 'var(--dsw-alias-bg-layer-1,#171b20)', borderRadius: 10 } }, edgeEls, nodeEls);
    }

    function K01(props) {
      const st = useApi('/hierarchy', []);
      const [open, setOpen] = useState(null);
      if (st.loading) return Spinner();
      if (st.error) return ErrBox({ error: st.error });
      const groups = (st.data && st.data.groups) || [];
      const total = (st.data && st.data.total) || 0;
      return h('div', null,
        h('div', { className: 'obv2-muted obv2-sm' }, '共 ' + total + ' 个知识节点，按类型组织（来自本地本体包）。点击类别展开，点节点看定义。'),
        groups.map((gp) => h('div', { key: gp.kind, className: 'obv2-sec' },
          h('button', { className: 'obv2-btn', onClick: () => setOpen(open === gp.kind ? null : gp.kind) }, gp.label + '（' + gp.count + '）'),
          open === gp.kind ? h('div', { className: 'obv2-chips', style: { marginTop: 8, flexWrap: 'wrap' } },
            gp.nodes.map((n) => h('button', { key: n.id, className: 'obv2-chip', title: n.id, onClick: () => props.openDrawer('节点 · ' + (n.l || n.id), h(NodeDetail, { id: n.id })) }, n.l || n.id))) : null)));
    }

    function K02(props) {
      const [q, setQ] = useState('酸度');
      const [sub, setSub] = useState(null);
      const [err, setErr] = useState(null);
      const [loading, setLoading] = useState(false);
      function find() {
        setLoading(true); setErr(null);
        fetch(API + '/search?q=' + encodeURIComponent(q) + '&scope=pack').then((r) => r.json()).then((d) => {
          const first = (d.pack || [])[0];
          if (!first) { setSub(null); setErr('未找到匹配概念'); setLoading(false); return; }
          return fetch(API + '/subgraph?id=' + encodeURIComponent(first.id) + '&depth=1&budget=30').then((r) => r.json()).then((s) => { setSub(s); setLoading(false); });
        }).catch((e) => { setErr(String((e && e.message) || e)); setLoading(false); });
      }
      let body = null;
      if (loading) body = Spinner();
      else if (sub) {
        const focusId = sub.focus && sub.focus.id;
        body = h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-sm obv2-muted' }, '焦点：' + (sub.focus && (sub.focus.l || sub.focus.id)) + ' · 节点 ' + sub.counts.nodes + ' / 边 ' + sub.counts.edges + '（仅真实边）'),
          sub.edges.length ? h(MiniGraph, { nodes: sub.nodes, edges: sub.edges, focus: focusId, onPick: (n) => props.openDrawer('节点 · ' + (n.l || n.id), h(NodeDetail, { id: n.id })) }) : h('div', { className: 'obv2-muted obv2-sm' }, '该概念暂无已登记关系（不伪造边）。'),
          h('button', { className: 'obv2-btn', style: { marginTop: 8 }, onClick: () => props.askAgent('请解释「' + q + '」的生物学机制：哪些是已验证关系、哪些是缺口？', { entity: 'concept', focus: focusId }) }, '交给 Agent 研究机制'));
      }
      return h('div', null,
        h('div', { className: 'obv2-row', style: { marginTop: 8, gap: 8 } },
          h('input', { className: 'obv2-input', value: q, onChange: (e) => setQ(e.target.value), onKeyDown: (e) => { if (e.key === 'Enter') find(); } }),
          h('button', { className: 'obv2-btn primary', onClick: find }, '聚焦')),
        err ? ErrBox({ error: err }) : null, body);
    }

    function K03(props) {
      const [q, setQ] = useState(props.initial || 'MD16G1045200');
      const [cands, setCands] = useState(null);
      const [ent, setEnt] = useState(null);
      const [err, setErr] = useState(null);
      const [busy, setBusy] = useState(false);
      const [rg, setRg] = useState({ chr: 'Chr16', start: '3440000', end: '3896000', kw: 'bitter pit' });
      const [region, setRegion] = useState(null);
      const [paths, setPaths] = useState(null);
      const [edgeHidden, setEdgeHidden] = useState({});
      useEffect(() => { if (props.initial) { setQ(props.initial); resolveQuery(props.initial); } }, [props.initial]);
      function load(type, id) {
        setBusy(true); setErr(null); setEnt(null); setPaths(null); setEdgeHidden({});
        fetch(API + '/entity?type=' + encodeURIComponent(type) + '&id=' + encodeURIComponent(id))
          .then((r) => r.json()).then((d) => {
            if (!d.ok || d.status === 'ERROR') throw new Error(d.error || 'entity error');
            setEnt(d); setBusy(false);
            if (type === 'gene') loadPaths(id);
          }).catch((e) => { setErr(String((e && e.message) || e)); setBusy(false); });
      }
      function loadPaths(id) {
        fetch(API + '/paths?id=' + encodeURIComponent(id) + '&keywords=' + encodeURIComponent(rg.kw || ''))
          .then((r) => r.json()).then((d) => setPaths(d)).catch(() => setPaths(null));
      }
      function findRegion() {
        setBusy(true); setErr(null); setRegion(null);
        const u = API + '/region_candidates?chr=' + encodeURIComponent(rg.chr) + '&start=' + encodeURIComponent(rg.start) + '&end=' + encodeURIComponent(rg.end) + '&keywords=' + encodeURIComponent(rg.kw || '') + '&limit=20';
        fetch(u).then((r) => r.json()).then((d) => { if (d.status === 'ERROR') throw new Error(d.error || 'region error'); setRegion(d); setBusy(false); })
          .catch((e) => { setErr(String((e && e.message) || e)); setBusy(false); });
      }
      function exportTsv() {
        if (!region || !region.rows) return;
        const head = ['gene_id', 'symbol', 'score', 'evidence_qtl', 'evidence_marker', 'annotation', 'keyword', 'distance', 'matched_traits', 'chr', 'start', 'end'];
        const lines = [head.join('\t')];
        region.rows.forEach((r) => {
          lines.push([r.gene_id, r.symbol || '', r.score, r.score_parts.evidence_qtl, r.score_parts.evidence_marker, r.score_parts.annotation, r.score_parts.keyword, r.score_parts.distance, (r.matched_traits || []).join(';'), r.chr, r.start, r.end].join('\t'));
        });
        const blob = new Blob([lines.join('\n')], { type: 'text/tab-separated-values' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob); a.download = 'region_candidates_' + rg.chr + '_' + rg.start + '-' + rg.end + '.tsv'; a.click();
      }
      function resolveQuery(val) {
        setBusy(true); setErr(null); setCands(null); setEnt(null);
        fetch(API + '/resolve?q=' + encodeURIComponent(val) + '&limit=10').then((r) => r.json()).then((d) => {
          const rows = d.rows || [];
          setCands(rows); setBusy(false);
          if (rows.length === 1) load(rows[0].type, rows[0].id);
        }).catch((e) => { setErr(String((e && e.message) || e)); setBusy(false); });
      }
      function resolve() { resolveQuery(q); }
      useEffect(() => { if (props.initial) { setQ(props.initial); resolveQuery(props.initial); } }, [props.initial]);
      let body = null;
      if (busy) body = Spinner();
      else if (err) body = ErrBox({ error: err });
      else if (ent && ent.status === 'UNRESOLVED') body = h('div', { className: 'obv2-sec' },
        h('div', { className: 'obv2-h3' }, '未解析到实体'),
        h('div', { className: 'obv2-sm obv2-muted' }, '本地无该 ID 的登记记录；不猜测、不生成占位关系。可交给 Agent 做外部研究。'),
        h('button', { className: 'obv2-btn primary', style: { marginTop: 8 }, onClick: () => props.askAgent('本地未解析到实体 ' + q + '，请用真实文献/数据库工具核实其身份与可用证据，并说明缺口。', { query: q }) }, '交给 Agent 研究'));
      else if (ent) {
        const attrs = ent.attributes || (ent.nodes && ent.nodes[0] && ent.nodes[0].attributes) || {};
        const scalar = Object.keys(attrs).filter((k) => attrs[k] != null && String(attrs[k]).length <= 160).slice(0, 8);
        const asm = (ent.edges || []).map((e) => e.assembly).filter(Boolean)[0] || '';
        const edgeList = ent.edges || [];
        const preds = []; const pc = {};
        edgeList.forEach((e) => { pc[e.predicate] = (pc[e.predicate] || 0) + 1; if (preds.indexOf(e.predicate) < 0) preds.push(e.predicate); });
        const visibleEdges = edgeList.filter((e) => !edgeHidden[e.predicate]);
        body = h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '身份'),
          h('div', { className: 'obv2-sm' }, ent.type + ' · ' + ent.center + (asm ? ' · 组装 ' + asm : '')),
          scalar.map((k) => h('div', { key: k, className: 'obv2-sm' }, k + '：' + String(attrs[k]))),
          h('div', { className: 'obv2-sec' },
            h('div', { className: 'obv2-h3' }, '真实关系（' + visibleEdges.length + '/' + edgeList.length + '，点谓词隐藏/显示）'),
            preds.length ? h('div', { className: 'obv2-chips', style: { marginBottom: 6 } },
              preds.map((p) => h('button', { key: p, className: 'obv2-chip' + (edgeHidden[p] ? ' obv2-muted' : ''), onClick: () => setEdgeHidden(Object.assign({}, edgeHidden, { [p]: !edgeHidden[p] })) }, p + '(' + pc[p] + ')'))) : null,
            visibleEdges.length ? h('table', { className: 'obv2-table' },
              h('thead', null, h('tr', null, ['谓词', '对象', '语义状态', '来源'].map((c) => h('th', { key: c }, c)))),
              h('tbody', null, visibleEdges.map((e, i) => h('tr', { key: i },
                h('td', null, e.predicate),
                h('td', null, e.object_id),
                h('td', null, h(Badge, { tone: e.semantic_status === 'asserted' ? 'ok' : 'idle' }, e.semantic_status)),
                h('td', null, e.provenance))))) : h('div', { className: 'obv2-muted obv2-sm' }, edgeList.length ? '当前过滤隐藏了全部边（数据仍在，未删除）。' : '该实体暂无已登记关系（不伪造边）。')),
          (ent.absent_relations || []).length ? h('div', { className: 'obv2-sec' },
            h('div', { className: 'obv2-h3' }, '缺失关系（如实说明）'),
            (ent.absent_relations || []).map((a, i) => h('div', { key: i, className: 'obv2-sm' }, '• ' + a.relation + ' — ' + a.reason))) : null,
          paths ? ((paths.paths || []).length ? h('div', { className: 'obv2-sec' },
            h('div', { className: 'obv2-h3' }, '证据路径（' + paths.total + ' 条' + (rg.kw ? '，关键词：' + rg.kw : '') + '）'),
            (paths.paths || []).map((p, i) => h('div', { key: i, className: 'obv2-sm' }, '• ' + p.nodes.map((n) => n.label).join(' → ') + '（' + p.edges.map((e) => e.predicate).join(' / ') + '）'))) :
            h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-h3' }, '证据路径'), h('div', { className: 'obv2-sm obv2-muted' }, '无匹配性状的路径（如实为空）。'))) : null,
          h('button', { className: 'obv2-btn primary', style: { marginTop: 8 }, onClick: () => props.askAgent('实体 ' + ent.type + ' ' + ent.center + (asm ? '（组装 ' + asm + '）' : '') + '：请解释其身份、真实关系与证据边界。', { entity: ent.type, id: ent.center, assembly: asm || undefined }) }, '交给 Agent'));
      }
      const candList = (cands && cands.length > 1) ? h('div', { className: 'obv2-sec' },
        h('div', { className: 'obv2-h3' }, '解析候选（' + cands.length + '）'),
        cands.map((c, i) => h('button', { key: i, className: 'obv2-chip', onClick: () => load(c.type, c.id) }, c.type + ' · ' + c.id + (c.detail ? ' · ' + c.detail : '')))) : null;
      const empty = (cands && cands.length === 0) ? h('div', { className: 'obv2-sec' },
        h('div', { className: 'obv2-h3' }, '未解析到匹配实体'),
        h('div', { className: 'obv2-sm obv2-muted' }, '本地无「' + q + '」的登记记录；不猜测、不生成占位关系。'),
        h('button', { className: 'obv2-btn primary', style: { marginTop: 8 }, onClick: () => props.askAgent('本地未解析到「' + q + '」，请用真实文献/数据库工具核实其身份与可用证据，并说明缺口。', { query: q }) }, '交给 Agent 研究')) : null;
      const regionCard = h('div', { className: 'obv2-sec' },
        h('div', { className: 'obv2-h3' }, '区间 → 候选基因（简化排序，非 KnetMiner SDR）'),
        h('div', { className: 'obv2-row', style: { gap: 6, flexWrap: 'wrap' } },
          h('input', { className: 'obv2-input', style: { width: 70 }, value: rg.chr, onChange: (e) => setRg({ ...rg, chr: e.target.value }) }),
          h('input', { className: 'obv2-input', style: { width: 110 }, value: rg.start, onChange: (e) => setRg({ ...rg, start: e.target.value }) }),
          h('input', { className: 'obv2-input', style: { width: 110 }, value: rg.end, onChange: (e) => setRg({ ...rg, end: e.target.value }) }),
          h('input', { className: 'obv2-input', style: { width: 150 }, placeholder: '关键词，如 bitter pit', value: rg.kw, onChange: (e) => setRg({ ...rg, kw: e.target.value }) }),
          h('button', { className: 'obv2-btn primary', onClick: findRegion }, '找候选')),
        region ? h('div', null,
          h('div', { className: 'obv2-sm obv2-muted' }, '候选 ' + region.total + ' · ' + ((region.warnings || []).join(' / ') || '')),
          (region.rows && region.rows.length) ? h('table', { className: 'obv2-table' },
            h('thead', null, h('tr', null, ['基因', '符号', '分数', '分项 q/m/a/k/d', '命中性状', ''].map((c) => h('th', { key: c }, c)))),
            h('tbody', null, region.rows.map((r, i) => h('tr', { key: i },
              h('td', null, r.gene_id), h('td', null, r.symbol || '—'), h('td', null, String(r.score)),
              h('td', null, [r.score_parts.evidence_qtl, r.score_parts.evidence_marker, r.score_parts.annotation, r.score_parts.keyword, r.score_parts.distance].join('/')),
              h('td', null, (r.matched_traits || []).join('; ') || '—'),
              h('td', null, h('button', { className: 'obv2-btn', onClick: () => load('gene', r.gene_id) }, '查看')))))) :
            h('div', { className: 'obv2-muted obv2-sm' }, '区间内无候选（如实为空）。'),
          h('button', { className: 'obv2-btn', style: { marginTop: 6 }, onClick: exportTsv }, '导出 TSV')) : null);
      return h('div', null,
        h('div', { className: 'obv2-row', style: { marginTop: 8, gap: 8 } },
          h('input', { className: 'obv2-input', value: q, placeholder: '基因ID / 标记名 / QTL标签 / 种质ACCENUMB / 性状词', onChange: (e) => setQ(e.target.value), onKeyDown: (e) => { if (e.key === 'Enter') resolve(); } }),
          h('button', { className: 'obv2-btn primary', onClick: resolve }, '解析实体')),
        candList, empty, regionCard, body);
    }

    function K04(props) {
      const st = useApi('/rules', []);
      if (st.loading) return Spinner();
      if (st.error) return ErrBox({ error: st.error });
      const items = (st.data && st.data.items) || [];
      return h('div', null,
        h('div', { className: 'obv2-muted obv2-sm' }, '规则来自本地本体包；前提未执行，一律标注 UNKNOWN，不得当作已满足（条件决策，非成功预测）。'),
        items.slice(0, 40).map((r, i) => h('div', { key: i, className: 'obv2-card', style: { marginTop: 8 } },
          h('div', { className: 'obv2-h3' }, (r.id || r.rule_id || ('rule ' + i)) + ' · ' + (r.title || '')),
          h('div', { className: 'obv2-sm' }, '状态：' + (r.state || '—') + ' / ' + (r.status || '—')),
          h('div', { className: 'obv2-sm', style: { marginTop: 4 } }, h(Badge, { tone: 'idle' }, 'UNKNOWN 未执行'), ' 条件决策：前提未执行，不得视为满足'),
          h('button', { className: 'obv2-btn', style: { marginTop: 6 }, onClick: () => props.askAgent('请按育种规则 ' + (r.id || i) + ' 分析：需要哪些前提、当前材料满足与否、不满足时的分支。', { entity: 'rule', rule_id: r.id }) }, '交给 Agent 分析'))));
    }

    function K05() {
      const st = useApi('/mappings', []);
      const [concept, setConcept] = useState('fruit_acidity');
      if (st.loading) return Spinner();
      if (st.error) return ErrBox({ error: st.error });
      const allRows = (st.data && st.data.rows) || [];
      const rows = allRows.filter((m) => !concept || m.concept === concept);
      const ver = (st.data && st.data.version) || '';
      const ths = ['源字段 raw_term', '映射类型', '本体概念', '解剖范围', '排除/限制'].map((c) => h('th', { key: c, style: { textAlign: 'left', padding: '4px 6px' } }, c));
      const trs = rows.map((m, i) => h('tr', { key: i, style: { background: m.mapping_type === 'REJECTED' ? 'rgba(200,60,60,.12)' : undefined } },
        h('td', { style: { padding: '4px 6px' } }, m.raw_term),
        h('td', { style: { padding: '4px 6px' } }, m.mapping_type),
        h('td', { style: { padding: '4px 6px' } }, m.canonical_concept_id),
        h('td', { style: { padding: '4px 6px' } }, m.anatomical_scope || '—'),
        h('td', { style: { padding: '4px 6px' } }, (m.restrictions || []).join('; ') || '—')));
      return h('div', null,
        h('div', { className: 'obv2-muted obv2-sm' }, '版本 ' + ver + ' · 映射为待审语义登记，candidate/related ≠ identity；红色为果实酸度查询中排除的脂肪酸项。'),
        h('div', { className: 'obv2-chips', style: { marginTop: 8 } }, ['fruit_acidity', 'fruit_size', 'fruit_firmness', 'fruit_skin_color'].map((c) => h('button', { key: c, className: 'obv2-btn' + (concept === c ? ' primary' : ''), onClick: () => setConcept(c) }, c))),
        h('div', { style: { overflow: 'auto', marginTop: 8 } }, h('table', { style: { width: '100%', borderCollapse: 'collapse', fontSize: 12 } }, h('thead', null, h('tr', null, ths)), h('tbody', null, trs))));
    }

    // ---------------------------------------------------------------------
    // entity report templates (R1C: 统一搜索 → 实体详情 → 关系网络 → 科研任务)
    // ---------------------------------------------------------------------
    const ETYPE_ZH = { gene: '基因', qtl: 'QTL/GWAS', marker: '标记', accession: '种质', cultivar: '品种', domain: '结构域', pathway: '通路', trait_term: '标准性状术语', trait: '性状', method: '育种方法', technique: '育种技术', procedure: '育种途径', step: '育种步骤', knode: '知识对象' };
    // 证据类型纪律：不同来源的信息不混为一谈（annotation_policy）
    const EVIDENCE_BADGE = {
      has_domain: ['结构域预测', 'idle', 'InterPro 结构域预测；非功能实验验证'],
      annotated_by_go: ['GO 注释', 'info', '含 InterPro2GO 等电子注释；按注释对待，不等于实验验证'],
      has_ko: ['KO 注释', 'idle', 'KEGG 直系同源计算注释'],
      member_of_pathway: ['通路成员', 'idle', '通路归属非因果；KEGG 学术许可（非商用）'],
      overlaps_qtl_interval: ['位置候选', 'warn', '仅因基因组区间重叠入选，非功能证据'],
      associates_trait: ['遗传关联', 'warn', 'QTL/GWAS 关联 ≠ 因果 ≠ 已克隆'],
      cooccurs_with: ['文献共现', 'warn', '摘要/题录级共现弱证据，仅作线索'],
      cites: ['文献题录', 'idle', '原始记录中的文献引用'],
      has_transcript: ['数据断言', 'ok', 'GDR 注释记录'],
      has_sequence: ['数据断言', 'ok', 'GDR 注释记录'],
      has_transcript_structure: ['数据断言', 'ok', 'GFF3 结构注释'],
      located_on_assembly: ['坐标断言', 'ok', '物理坐标（GDDH13 v1.1）'],
      located_at: ['坐标断言', 'ok', 'QTL 位置字段（多为遗传图位点）'],
      belongs_to_taxon: ['数据断言', 'ok', 'Genesys 护照'],
      held_by_institute: ['数据断言', 'ok', 'Genesys 护照'],
      typed_by_array: ['平台信息', 'idle', 'SNP 芯片平台'],
      has_homology_annotation: ['同源推断', 'warn', '同源 ≠ 同一基因；跨物种结论须谨慎迁移'],
      has_ortholog: ['直系同源', 'info', 'Ensembl Compara 同源（经坐标桥映射）；同源 ≠ 相同功能'],
      interacts_with: ['互作(转移)', 'warn', 'STRING 经拟南芥直系同源转移；非苹果实验证据；渠道分值见详情'],
    };
    const evBadge = (pred) => { const m = EVIDENCE_BADGE[pred] || ['关系', 'idle', '']; return h(Badge, { tone: m[1], title: m[2] }, m[0]); };
    const dataNodeType = (t) => ({ Gene: 'gene', QTL: 'qtl', GWAS: 'qtl', MTL: 'qtl', Marker: 'marker', Accession: 'accession', Cultivar: 'cultivar', TraitTerm: 'trait_term', Domain: 'domain', Pathway: 'pathway' })[t] || null;

    function Section(props, children) {
      const ch = children !== undefined ? children : props.children;
      return h('div', { className: 'obv2-sec' },
        h('div', { className: 'obv2-row obv2-spread' }, h('div', { className: 'obv2-h3' }, props.title), props.extra || null),
        ch);
    }
    function KVTable(props) {
      const rows = (props.rows || []).filter((r) => r[1] !== undefined && r[1] !== null && String(r[1]) !== '');
      if (!rows.length) return h('div', { className: 'obv2-muted obv2-sm' }, props.empty || '源数据无此字段（如实留空，不猜测）');
      return h('div', { className: 'obv2-table' }, rows.map((r, i) => h('div', { key: i, className: 'obv2-trow' },
        h('span', { className: 'obv2-muted', style: { whiteSpace: 'nowrap' } }, r[0]), h('span', null, String(r[1])))));
    }

    function EntityReport(props) {
      const etype = props.etype, eid = props.eid;
      const [tab, setTab] = useState('overview');
      useEffect(() => { setTab('overview'); }, [etype, eid]);
      const isKb = etype === 'method' || etype === 'technique' || etype === 'procedure' || etype === 'step' || etype === 'knode';
      const isTrait = etype === 'trait' || etype === 'trait_term';
      const health = '/health';
      const ent = useApi(isKb ? health : '/entity?type=' + encodeURIComponent(etype) + '&id=' + encodeURIComponent(eid), [etype, eid]);
      const kb = useApi(isKb ? '/node?id=' + encodeURIComponent(eid) : health, [etype, eid]);
      const ann = useApi(etype === 'gene' ? '/annotations?id=' + encodeURIComponent(eid) + '&limit=200' : health, [etype, eid]);
      const lit = useApi(etype === 'gene' ? '/literature?q=' + encodeURIComponent(eid) + '&limit=10' : health, [etype, eid]);
      const net = useApi(etype === 'gene' ? '/gene_network?id=' + encodeURIComponent(eid) : health, [etype, eid]);
      const pheno = useApi((etype === 'accession' || etype === 'cultivar') ? '/phenotype?q=' + encodeURIComponent(props.elabel || eid) + '&limit=12' : health, [etype, eid, props.elabel]);
      const ped = useApi((etype === 'accession' || etype === 'cultivar') ? '/pedigree?q=' + encodeURIComponent(props.elabel || eid) + '&limit=12' : health, [etype, eid, props.elabel]);
      const tvr = useApi(isTrait ? '/trait_overview?q=' + encodeURIComponent(props.elabel || eid) : health, [etype, eid, props.elabel]);

      if (isKb) return kbReport(props, kb);
      if (ent.loading) return Spinner();
      if (ent.error) return ErrBox({ error: ent.error });
      const d = ent.data || {};
      if (d.status === 'UNRESOLVED') {
        return h('div', { className: 'obv2-note' }, '未解析到该实体。', (d.warnings || []).join(' '), '（不猜测、不生成占位内容）');
      }
      const nodes = d.nodes || [];
      const edges = d.edges || [];
      const centerNode = nodes.find((n) => n.id === d.center) || nodes[0] || {};
      const attrs = centerNode.attributes || {};
      const nodeTypeOf = (id) => { const n = nodes.find((x) => x.id === id); return n ? dataNodeType(n.type) : null; };
      const labelOf = (id) => { const n = nodes.find((x) => x.id === id); return n ? (n.label || n.id) : id; };
      const openTarget = (id) => { const t = nodeTypeOf(id); if (t && props.onOpenEntity) props.onOpenEntity({ type: t, id: id, label: labelOf(id) }); };
      const edgesBy = (pred) => edges.filter((e) => e.predicate === pred);

      // 导出当前实体记录（TSV，含来源）
      function exportTsv() {
        const lines = ['# OntBreeding v2 entity export', '# type\t' + etype + '\tid\t' + eid, 'section\tkey\tvalue'];
        Object.keys(attrs).forEach((k) => lines.push('attribute\t' + k + '\t' + String(attrs[k]).replace(/\t/g, ' ')));
        edges.forEach((e) => lines.push(['relation', e.predicate, (e.subject_id === d.center ? '→ ' : '← ') + (e.subject_id === d.center ? e.object_id : e.subject_id), e.provenance || '', e.source_version || '', e.semantic_status || ''].join('\t')));
        (d.absent_relations || []).forEach((a) => lines.push('absent\t' + a.relation + '\t' + a.reason));
        const blob = new Blob(['﻿' + lines.join('\n')], { type: 'text/tab-separated-values' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob); a.download = 'ontbreed-' + etype + '-' + eid.replace(/[^\w.-]+/g, '_') + '.tsv';
        a.click(); URL.revokeObjectURL(a.href);
      }

      const ACTIONS = {
        gene: [
          ['W03 功能证据研究', '请对基因 ' + eid + ' 做功能证据研究：区分实验验证、结构域/GO/通路注释与文献共现线索，明确哪些结论可靠、哪些只是候选，并给出证据来源。'],
          ['W02 区间背景', '基因 ' + eid + ' 位于 ' + (attrs.chr || '?') + ':' + (attrs.start || '?') + '-' + (attrs.end || '?') + '。请调查该区间附近的 QTL/GWAS 记录及其性状，判断该基因是否有位置上的遗传关联线索。'],
          ['W06 跨物种迁移', '基因 ' + eid + ' 已有 Ensembl Compara 同源记录（桃/拟南芥，经坐标桥映射）。请基于同源关系讨论哪些跨物种功能推断是可接受的（如通路保守性），哪些仍须实验验证；注意同源 ≠ 相同功能。'],
        ],
        qtl: [
          ['W02 区间候选基因探索', '请围绕 ' + eid + '（性状：' + (attrs['Trait Name'] || '?') + '）做区间候选基因探索：核实其基因组坐标/连锁群位置，提取区间内基因并汇总功能注释，最后说明位置候选的局限。'],
          ['W01 性状遗传基础', '请调查性状「' + (attrs['Trait Name'] || '?') + '」的已报道遗传位点（QTL/GWAS），整理研究群体、统计量与原始文献，并区分强关联与弱关联。'],
        ],
        marker: [['W02 标记位置与关联', '请调查标记 ' + eid + ' 的基因组位置、所在图谱及其相关研究，说明它能支持哪些分析。']],
        accession: [['W04 种质资源调查', '请调查种质 ' + eid + '（' + (props.elabel || labelOf(eid)) + '）的护照信息、保存机构、来源与公开研究，指出缺失的表型/系谱数据。']],
        cultivar: [['W04 种质资源调查', '请调查品种/种质 ' + eid + ' 的公开信息与已有研究，指出数据缺口。']],
        trait: [['W01 性状遗传基础研究', '请调查性状「' + eid + '」已报道的 QTL/GWAS 位点：研究群体、统计量、原始文献，并区分关联强度；这是性状「' + eid + '」的遗传基础研究。']],
        trait_term: [['W01 性状遗传基础研究', '请基于 CO 标准性状「' + (props.elabel || eid) + '」调查已报道的 QTL/GWAS 位点及其原始研究，注意该 CO 术语目前为 candidate 状态。']],
        domain: [['W03 结构域调研', '请调查 InterPro 结构域 ' + eid + ' 的功能含义、其在苹果基因中的分布以及有哪些基因值得优先研究。']],
        pathway: [['机制研究', '请调查通路 ' + eid + ' 在果实品质/育种中的已知作用，基于本地基因成员数据指出值得关注的候选基因。']],
      };

      let overview;
      if (etype === 'gene') {
        const annRows = (ann.data && ann.data.rows) || [];
        const byPred = {};
        annRows.forEach((r) => { (byPred[r.predicate] = byPred[r.predicate] || []).push(r); });
        const litRows = (lit.data && lit.data.rows) || [];
        const qtlEdges = edgesBy('overlaps_qtl_interval');
        overview = h('div', null,
          Section({ title: '身份与坐标' }, KVTable({ rows: [['基因 ID', eid], ['染色体', attrs.chr], ['起止', attrs.start != null ? attrs.start + ' – ' + attrs.end : ''], ['链', attrs.strand], ['注释版本', (edgesBy('has_transcript')[0] || {}).source_version || 'GDDH13 v1.1']] })),
          Section({ title: '转录本与序列' }, edgesBy('has_transcript').length || edgesBy('has_sequence').length
            ? h('div', { className: 'obv2-chips' }, edgesBy('has_transcript').map((e, i) => h(Chip, { key: 't' + i }, evBadge('has_transcript'), ' ' + e.object_id)), edgesBy('has_sequence').map((e, i) => h(Chip, { key: 's' + i }, evBadge('has_sequence'), ' ' + e.object_id)))
            : h('div', { className: 'obv2-muted obv2-sm' }, '无转录本/序列记录')),
          Section({ title: '功能注释（按证据类型区分；注释 ≠ 实验验证）', extra: h('span', { className: 'obv2-muted obv2-xs' }, 'GO/InterPro/KEGG 可能共享来源，不重复计为独立证据') },
            ['has_domain', 'annotated_by_go', 'has_ko', 'member_of_pathway'].map((p) => {
              const rows = byPred[p] || [];
              return h('div', { key: p, className: 'obv2-sec' },
                h('div', { className: 'obv2-row obv2-gap' }, evBadge(p), h('b', { className: 'obv2-sm' }, { has_domain: '结构域', annotated_by_go: 'GO 注释', has_ko: 'KO 注释', member_of_pathway: 'KEGG 通路' }[p]), h('span', { className: 'obv2-muted obv2-xs' }, rows.length + ' 条')),
                rows.length ? h('div', { className: 'obv2-chips' }, rows.slice(0, 30).map((r, i) => h(Chip, { key: i, title: (r.source_version || '') + ' · ' + (r.semantic_status || '') }, r.object_id))) : h('div', { className: 'obv2-muted obv2-xs' }, '无'));
            }),
            (ann.data && ann.data.absent_relations || []).map((a, i) => h('div', { key: 'ab' + i, className: 'obv2-muted obv2-xs' }, '缺口：' + a.relation + ' — ' + a.reason))),
          Section({ title: '遗传关联（区间重叠 = 位置候选）' },
            qtlEdges.length ? h('div', null, qtlEdges.map((e, i) => h('div', { key: i, className: 'obv2-relrow' },
              evBadge('overlaps_qtl_interval'), ' ',
              h('button', { className: 'obv2-linkbtn', onClick: () => openTarget(e.object_id) }, labelOf(e.object_id)),
              h('span', { className: 'obv2-muted obv2-xs' }, ' ' + (e.note || ''))))) : h('div', { className: 'obv2-muted obv2-sm' }, '无区间重叠的 QTL 记录')),
          Section({ title: '文献共现（弱证据，仅线索）' },
            litRows.length ? h('div', null, litRows.map((r, i) => h('div', { key: i, className: 'obv2-sm', style: { marginBottom: 6 } },
              evBadge('cooccurs_with'), ' ', h('i', null, r.sentence), h('div', { className: 'obv2-muted obv2-xs' }, 'PMID ' + r.pmid + ' · ' + r.method + ' · score ' + r.score)))) : h('div', { className: 'obv2-muted obv2-sm' }, '该基因符号在本地文献线索库中无共现记录（摘要级共现覆盖有限，不等于无研究）')),
          Section({ title: '同源关系（Ensembl Compara；同源 ≠ 相同功能）' },
            edgesBy('has_ortholog').length ? h('div', { className: 'obv2-table' }, edgesBy('has_ortholog').map((e, i) => h('div', { key: i, className: 'obv2-trow' },
              h('span', null, evBadge('has_ortholog'), ' ', h('code', null, labelOf(e.object_id))),
              h('span', { className: 'obv2-muted obv2-xs' }, (e.note || '').replace(/^.*?;\s*/, ''))))) : h('div', { className: 'obv2-muted obv2-sm' }, '该基因无 Ensembl Compara 同源记录（未过坐标桥或无同源），如实显示为空')),
          Section({ title: '蛋白互作（STRING 经拟南芥同源转移；非苹果实验证据）' },
            edgesBy('interacts_with').length ? h('div', null,
              h('div', { className: 'obv2-chips' }, edgesBy('interacts_with').slice(0, 24).map((e, i) => h(Chip, { key: i, title: e.note || '' }, evBadge('interacts_with'), ' ' + labelOf(e.object_id)))),
              h('div', { className: 'obv2-muted obv2-xs' }, '共 ' + edgesBy('interacts_with').length + ' 条（限显 24）；combined/textmining/experimental 渠道分值悬停查看；转移互作证据强度低于直接实验')) : h('div', { className: 'obv2-muted obv2-sm' }, '该基因暂无 PPI 记录（转移层仅覆盖部分基因），如实显示为空')),
        );
      } else if (etype === 'qtl') {
        const hasCoord = attrs.Location || (attrs.Genome && attrs['Linkage Group']);
        overview = h('div', null,
          Section({ title: '目标性状与研究', }, KVTable({ rows: [['性状', attrs['Trait Name']], ['性状类别', attrs['Trait Category']], ['类型', attrs.Type], ['研究群体', attrs['Population/GWAS panel']], ['母本', attrs['Maternal Parent']], ['父本', attrs['Paternal Parent']], ['数据集', attrs.Dataset], ['发表符号', attrs['Published Symbol']]] })),
          Section({ title: '遗传区间与统计量' }, KVTable({ rows: [['基因组', attrs.Genome], ['图谱', attrs.Map], ['连锁群', attrs['Linkage Group']], ['区间 (cM)', attrs['Start (cM)'] || attrs['Stop (cM)'] ? (attrs['Start (cM)'] || '?') + ' – ' + (attrs['Stop (cM)'] || '?') : ''], ['QTL 峰', attrs['QTL Peak']], ['P 值', attrs['P value']], ['LOD', attrs.LOD], ['R²', attrs.R2]] }),
            h('div', { className: 'obv2-note obv2-xs', style: { marginTop: 6 } }, 'LOD/P/R² 为原始记录值，不同研究的统计口径未必可比；关联 ≠ 因果。'),
            !hasCoord ? h('div', { className: 'obv2-muted obv2-xs', style: { marginTop: 6 } }, '该记录无物理基因组坐标，无法直接做区间候选基因提取（多数 QTL 仅连锁群/cM 定位）。') : null),
          Section({ title: '原始文献' }, edgesBy('cites').length ? h('div', { className: 'obv2-sm' }, edgesBy('cites').map((e, i) => h('div', { key: i }, '• ', labelOf(e.object_id)))) : h('div', { className: 'obv2-muted obv2-sm' }, '无引用信息（源数据缺失）')),
        );
      } else if (etype === 'marker') {
        overview = h('div', null,
          Section({ title: '身份与位置' }, KVTable({ rows: [['标记名', eid], ['类型', attrs['Marker Type']], ['物种', attrs.Organism], ['坐标', attrs.Landmark ? attrs.Landmark + ':' + (attrs['Genome Position (Start)'] || '?') + '–' + (attrs['Genome Position (Stop)'] || '?') : ''], ['基因组版本', attrs.Genome], ['图谱', attrs.Map], ['连锁群', attrs['Linkage Group']], ['SNP 芯片', attrs['SNP Array']]] })),
          Section({ title: '相关研究' }, edgesBy('cites').length ? h('div', { className: 'obv2-sm' }, edgesBy('cites').map((e, i) => h('div', { key: i }, '• ', labelOf(e.object_id)))) : h('div', { className: 'obv2-muted obv2-sm' }, '无关联文献记录')));
      } else if (etype === 'accession' || etype === 'cultivar') {
        const phenoRows = (pheno.data && pheno.data.rows) || [];
        const pedRows = (ped.data && ped.data.rows) || [];
        const phenoBody = pheno.loading ? Spinner()
          : phenoRows.length ? h('div', null,
              h('div', { className: 'obv2-sm' }, phenoRows.slice(0, 10).map((r, i) => h('div', { key: i, className: 'obv2-trow' },
                h('span', null, r.trait + (r.year ? '（Y' + r.year + '）' : '')),
                h('span', null, String(r.value) + (r.unit ? ' ' + r.unit : '') + ' · ' + (r.treatment || '-'))))),
              h('div', { className: 'obv2-muted obv2-xs' }, '共 ' + phenoRows.length + ' 条匹配（限显 10）；观测值非遗传估计'))
          : h('div', { className: 'obv2-muted obv2-sm' }, '本地 phenotype 表无该材料匹配记录；Genesys 护照仅为基础身份信息');
        const pedBody = ped.loading ? Spinner()
          : pedRows.length ? h('div', { className: 'obv2-table' }, pedRows.slice(0, 10).map((r, i) => h('div', { key: i, className: 'obv2-trow' },
              h('span', null, r.accession),
              h('span', { className: 'obv2-sm' }, '♀ ' + (r.maternal_parent || '未知') + ' × ♂ ' + (r.paternal_parent || '未知')))))
          : h('div', { className: 'obv2-muted obv2-sm' }, '本地 pedigree 表无该材料匹配记录（Howard 2021 系谱集覆盖 502 份苹果育种材料）');
        overview = h('div', null,
          Section({ title: '护照信息' }, KVTable({ rows: [['材料名', attrs.ACCENAME || props.elabel], ['登录号', attrs.ACCENUMB], ['保存机构', attrs.INSTCODE], ['属', attrs.GENUS], ['种', attrs.SPECIES], ['作物名', attrs.CROPNAME], ['来源国', attrs.ORIGCTY]] })),
          Section({ title: '系谱（Howard 2021 育种材料集）' }, pedBody),
          Section({ title: '表型观测（GDR 出版物数据集）' }, phenoBody));
      } else if (isTrait) {
        const t = tvr.data || {};
        const studies = t.studies || [];
        overview = h('div', null,
          tvr.loading ? Spinner() : (tvr.error ? ErrBox({ error: tvr.error }) : h('div', null,
            t.concept ? Section({
              title: '概念展开（语义映射层）',
              extra: h('span', { className: 'obv2-muted obv2-xs' }, '映射多处于 pending 审核；结果为候选整合，REJECTED 术语始终排除'),
            },
              [h('div', { className: 'obv2-chips' }, (t.terms_included || []).map((ti, i) => h(Chip, { key: i, title: (ti.restrictions || []).join('; ') || ti.mapping_type },
                h(Badge, { tone: ti.mapping_type === 'EXACT' ? 'ok' : (ti.mapping_type === 'CANDIDATE' ? 'idle' : 'warn') }, ti.mapping_type),
                ' ' + ti.term + (t.by_term && t.by_term[ti.term] ? '（' + t.by_term[ti.term] + '）' : '')))
                .concat((t.terms_excluded || []).map((te, i) => h(Chip, { key: 'x' + i, title: '已排除：' + te.reason }, h('s', { className: 'obv2-muted' }, te.term))))),
              (t.terms_excluded || []).length ? h('div', { className: 'obv2-muted obv2-xs', style: { marginTop: 4 } }, '排除：' + t.terms_excluded.map((te) => te.term + '（' + te.reason + '）').join('、')) : null]) : null,
            Section({ title: '已报道遗传位点（QTL/GWAS）', extra: h('span', { className: 'obv2-muted obv2-xs' }, '共 ' + (t.n_studies_total || 0) + ' 条记录' + (t.matched_like ? '（文本包含匹配）' : '')) },
              studies.length ? h('div', { className: 'obv2-table' }, studies.slice(0, 20).map((s, i) => h('div', { key: i, className: 'obv2-trow' },
                evBadge('associates_trait'), ' ',
                h('button', { className: 'obv2-linkbtn', onClick: () => props.onOpenEntity && props.onOpenEntity({ type: 'qtl', id: s.id, label: s.id }) }, s.id),
                h('span', { className: 'obv2-muted obv2-xs' }, ' ' + (s.Organism || '') + ' · LOD ' + (s.lod || s.LOD || '—') + (s.pop ? ' · ' + s.pop : ''))))) : h('div', { className: 'obv2-muted obv2-sm' }, 'GDR 中无该性状的 QTL/GWAS 记录（可换用词重试；缺口如实显示）')),
            Section({ title: '标准化观测变量（CO_370 候选）' },
              (t.co_terms || []).length ? h('div', { className: 'obv2-chips' }, t.co_terms.map((c, i) => h(Chip, { key: i, title: 'candidate：须人工审核' },
                h('button', { className: 'obv2-linkbtn', onClick: () => props.onOpenEntity && props.onOpenEntity({ type: 'trait_term', id: c.co_id, label: c.term }) }, c.co_id), ' ' + c.term + (c.unit ? '（' + c.unit + '）' : '')))) : h('div', { className: 'obv2-muted obv2-sm' }, '无 CO_370 候选变量映射（53 个候选仍待人工审核）')),
            Section({ title: '判读纪律' }, h('div', { className: 'obv2-note obv2-xs' }, (t.warnings || []).join(''))))),
          etype === 'trait_term' ? Section({ title: '变量定义' }, KVTable({ rows: [['CO ID', eid], ['术语', props.elabel], ['变量名', attrs.variable], ['单位', attrs.unit], ['本体', attrs.ontology], ['状态', (attrs.status || 'candidate') + '（须人工审核后方可用于精确检索）']] })) : null);
      } else if (etype === 'domain' || etype === 'pathway') {
        overview = h('div', null,
          Section({ title: etype === 'domain' ? '结构域' : '通路' }, KVTable({ rows: [['ID', eid], ['名称', props.elabel], ['关联基因数', attrs.n_genes || attrs.gene_count || '']] })),
          h('div', { className: 'obv2-note obv2-xs' }, '注释类信息：结构域/通路归属非功能实验验证。'));
      } else {
        overview = h('div', null, Section({ title: '属性' }, KVTable({ rows: Object.keys(attrs).map((k) => [k, attrs[k]]) })));
      }

      // 关系页签：分组 + 证据类型 + 来源
      const relTab = h('div', null,
        etype === 'gene' && net.data && net.data.nodes && net.data.nodes.length ? Section({ title: '证据链网络（合并子图；非因果断言）', extra: h('span', { className: 'obv2-muted obv2-xs' }, (net.data.stats || {}).n_nodes + ' 节点 / ' + (net.data.stats || {}).n_edges + ' 边') },
          h(GraphSvg, {
            nodes: net.data.nodes.map((n) => ({ id: n.id, k: String(n.type || 'node').toLowerCase(), l: n.label || n.id })),
            edges: net.data.edges.map((e) => ({ s: e.subject_id, p: e.predicate, o: e.object_id })),
            kindColors: {}, selectedId: null,
            onSelect: (id) => { const n = net.data.nodes.find((x) => x.id === id); const t = n && dataNodeType(n.type); if (t && props.onOpenEntity) props.onOpenEntity({ type: t, id: id, label: (n && n.label) || id }); },
            onEdge: (e) => props.openDrawer('关系 · ' + e.p, relExplain(e, { labelOf: labelOf })),
          })) : null,
        Section({ title: '类型化关系（' + edges.length + '）' },
          edges.length ? h('div', null, edges.map((e, i) => {
            const isOut = e.subject_id === d.center;
            const tid = isOut ? e.object_id : e.subject_id;
            const tt = nodeTypeOf(tid);
            return h('div', { key: i, className: 'obv2-relrow' },
              evBadge(e.predicate), ' ',
              h('code', { className: 'obv2-xs' }, e.predicate), ' ',
              tt && props.onOpenEntity ? h('button', { className: 'obv2-linkbtn', onClick: () => openTarget(tid) }, labelOf(tid)) : h('span', null, labelOf(tid)),
              h('span', { className: 'obv2-muted obv2-xs' }, ' · ' + (e.provenance || '') + ' · ' + (e.source_version || '') + (e.semantic_status ? ' · ' + e.semantic_status : '')));
          })) : h('div', { className: 'obv2-muted obv2-sm' }, '暂无可显示关系（如实显示，不造边）')),
        (d.absent_relations || []).length ? Section({ title: '已声明的数据缺口' }, h('div', null, d.absent_relations.map((a, i) => h('div', { key: i, className: 'obv2-muted obv2-xs' }, '— ' + a.relation + '：' + a.reason)))) : null);

      const actTab = h('div', null,
        h('div', { className: 'obv2-sm obv2-muted', style: { marginBottom: 8 } }, '科研工作流由宿主 Agent 执行：提交后会切到「科学研究」，由你的 Agent 用同一套真实数据与文献完成分析。'),
        (ACTIONS[etype] || []).map((a, i) => h('button', { key: i, className: 'obv2-btn obv2-sec', style: { display: 'block', marginBottom: 6, textAlign: 'left' }, onClick: () => props.askAgent(a[1], { entity: etype, id: eid }) }, a[0])),
        h('button', { className: 'obv2-btn', onClick: exportTsv }, '导出当前记录（TSV，含来源与缺口）'));

      return h('div', null,
        h('div', { className: 'obv2-row obv2-spread obv2-wrap' },
          h('div', null,
            h('div', { className: 'obv2-h2' }, centerNode.label || props.elabel || eid, ' ', h(Badge, { tone: 'info' }, ETYPE_ZH[etype] || etype)),
            h('div', { className: 'obv2-muted obv2-sm' }, h('code', null, eid), (edges[0] && edges[0].source_version) ? ' · 来源：' + edges[0].source_version : '')),
          h('div', { className: 'obv2-segrow' },
            h('button', { className: 'obv2-seg' + (tab === 'overview' ? ' active' : ''), onClick: () => setTab('overview') }, '概览'),
            h('button', { className: 'obv2-seg' + (tab === 'relations' ? ' active' : ''), onClick: () => setTab('relations') }, '关系'),
            h('button', { className: 'obv2-seg' + (tab === 'actions' ? ' active' : ''), onClick: () => setTab('actions') }, '科研应用'))),
        h('div', { className: 'obv2-sec' }, tab === 'overview' ? overview : tab === 'relations' ? relTab : actTab));
    }

    function relExplain(e, helpers) {
      const m = predMeta(e.p);
      return h('div', null,
        h('div', { className: 'obv2-dt-title' }, m.zh),
        h('div', { className: 'obv2-muted obv2-sm' }, h('code', null, e.p), ' · 关系类别：', m.kind),
        h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-relrow' }, '对象  ', h('b', null, helpers.labelOf(e.o)), ' ', h('code', { className: 'obv2-xs' }, e.o))),
        h('div', { className: 'obv2-sm obv2-sec' }, '证据类型：', (EVIDENCE_BADGE[e.p] || ['关系'])[0]),
        e.semantic_status ? h('div', { className: 'obv2-sm obv2-sec' }, '语义限定：', h(Badge, { tone: 'warn' }, e.semantic_status)) : null,
        h('div', { className: 'obv2-sm obv2-sec' }, '来源：' + (e.provenance || '—') + ' · ' + (e.source_version || '—')),
        e.note ? h('div', { className: 'obv2-sm obv2-sec' }, String(e.note)) : null,
        h('div', { className: 'obv2-muted obv2-xs obv2-sec' }, '结构边/注释/关联不等于科学证实；同源不等于同一。'));
    }

    // 育种方法等知识对象：kb 记录 + 关系
    function kbReport(props, kb) {
      if (kb.loading) return Spinner();
      if (kb.error) return ErrBox({ error: kb.error });
      const d = kb.data || {};
      const n = d.node || {};
      const rec = d.kbRecord || {};
      const edges = d.edges || [];
      const neigh = {};
      (d.neighbors || []).forEach((x) => { neigh[x.id] = x; });
      const etype = props.etype;
      const actions = [
        ['W05 育种策略科学分析', '请基于本体的育种规则与证据，分析「' + (n.l || props.eid) + '」这一方法/途径的适用条件、亲本角色、过程步骤、实际限制，以及在果树育种中的真实应用案例；区分已验证知识与经验规则。'],
      ];
      const groups = {};
      edges.forEach((e) => { const p = e.p; (groups[p] = groups[p] || []).push(e); });
      const P_LABEL = { subMethodOf: '上位方法', combinesWith: '可结合技术', combineWith: '可结合技术', optionalCombine: '可选结合', requiresRole: '所需角色', produces: '产出', producedBy: '来自过程', hasStep: '包含步骤', hasDecision: '决策点', prefer: '规则推荐', requires: '前提要求', dependsOn: '依赖', evidencedBy: '证据来源', instanceOf: '实例类型', partOf: '组成部分', hasPart: '包含部分', locatedOn: '位于', candidateFor: '候选用于', scopedTo: '适用范围', producesGeneration: '产生世代', hasSubMethod: '子方法', hasSubClass: '子类', subClassOf: '上位类' };
      return h('div', null,
        h('div', { className: 'obv2-row obv2-spread obv2-wrap' },
          h('div', null,
            h('div', { className: 'obv2-h2' }, n.l || props.elabel || props.eid, ' ', h(Badge, { tone: 'info' }, ETYPE_ZH[etype] || '知识对象')),
            n.le ? h('div', { className: 'obv2-muted obv2-sm' }, 'EN: ' + n.le) : null),
          h('div', { className: 'obv2-segrow' })),
        h('div', { className: 'obv2-sec' },
          Section({ title: '是什么 / 解决什么问题' }, n.def ? h('div', { className: 'obv2-sm' }, n.def) : h('div', { className: 'obv2-muted obv2-sm' }, '本体包暂无定义')),
          (rec.preconditions || []).length ? Section({ title: '适用条件（前提）' }, h('ul', { className: 'obv2-list' }, rec.preconditions.map((x, i) => h('li', { key: i }, x)))) : null,
          (rec.key_terms || []).length ? Section({ title: '关键术语' }, h('div', { className: 'obv2-chips' }, rec.key_terms.map((x, i) => h(Chip, { key: i }, x)))) : null,
          Section({ title: '知识关系（' + edges.length + '）' },
            Object.keys(groups).length ? h('div', null, Object.keys(groups).map((p) => h('div', { key: p, className: 'obv2-sec' },
              h('div', { className: 'obv2-sm' }, h('b', null, P_LABEL[p] || p), h('span', { className: 'obv2-muted obv2-xs' }, '（' + p + ' · ' + groups[p].length + '）')),
              groups[p].slice(0, 8).map((e, i) => {
                const other = e.s === n.id ? e.o : e.s;
                const on = neigh[other];
                return h('div', { key: i, className: 'obv2-relrow' }, '· ', on ? (on.l || other) : other, h('span', { className: 'obv2-muted obv2-xs' }, ' ' + (e.note || e.condition || '')));
              })))) : h('div', { className: 'obv2-muted obv2-sm' }, '暂无已登记关系')),
          h('div', { className: 'obv2-note obv2-xs obv2-sec' }, '规则边来自 rules.yaml 的 when→then.prefer，属经验规则而非科学定律；evidencedBy 来源有证据等级登记。'),
          Section({ title: '科研工作流' },
            actions.map((a, i) => h('button', { key: i, className: 'obv2-btn', style: { display: 'block', marginBottom: 6, textAlign: 'left' }, onClick: () => props.askAgent(a[1], { entity: etype, id: props.eid }) }, a[0])))));
    }

    // 关系说明抽屉（data 实体边）
    function relExplainDrawer(e, labelOf) {
      return relExplain({ p: e.predicate, o: e.object_id, semantic_status: e.semantic_status, provenance: e.provenance, source_version: e.source_version, note: e.note }, { labelOf: labelOf });
    }

    function KnowledgeView(props) {
      // R1C：统一搜索 → 科研对象列表 → 实体详情（六类模板）→ 关系网络 → 科研任务
      const [q, setQ] = useState('');
      const [hits, setHits] = useState(null);       // 数据实体（/resolve）
      const [kbhits, setKbhits] = useState(null);   // 知识对象（/search pack：育种方法/技术/途径）
      const [busy, setBusy] = useState(false);
      const [cur, setCur] = useState(null);         // {type,id,label}
      const [hist, setHist] = useState([]);
      const [sec, setSec] = useState(null);         // 'K01' | 'K02' 次级浏览

      // 从科研数据等模块跳入时直接进入同一实体详情（共享同一组件与接口）
      useEffect(() => {
        const se = props.wsContext && props.wsContext.selected_entities && props.wsContext.selected_entities[0];
        if (se && se.id) { setCur({ type: se.type, id: se.id }); setSec(null); }
      }, [props.wsContext]);

      function search() {
        const qq = q.trim();
        if (!qq) return;
        setBusy(true); setHits(null); setKbhits(null);
        Promise.all([
          fetch(API + '/resolve?q=' + encodeURIComponent(qq) + '&limit=12').then((r) => r.json()).catch(() => ({ rows: [] })),
          fetch(API + '/search?q=' + encodeURIComponent(qq) + '&scope=pack&limit=8').then((r) => r.json()).catch(() => ({ pack: [] })),
        ]).then(([d, s]) => {
          setHits(d.rows || []);
          const kb = (s.pack || []).filter((n) => ['method', 'technique', 'procedure', 'step'].indexOf(n.k) >= 0)
            .map((n) => ({ type: n.k, id: n.id, label: n.l, detail: (n.def || '').slice(0, 60) }));
          setKbhits(kb);
          setBusy(false);
          // 唯一命中直接进入详情
          const all = (d.rows || []).filter((c) => ETYPE_ZH[c.type]);
          if (all.length === 1 && !kb.length) openHit(all[0]);
        });
      }
      function openHit(c) {
        setHist((hs) => hs.concat([cur]).slice(-20));
        setCur({ type: c.type, id: c.id, label: c.label });
        setSec(null);
      }
      function goBack() {
        setCur(hist.length ? hist[hist.length - 1] : null);
        setHist((hs) => hs.slice(0, -1));
      }
      const typeIcon = { gene: '🧬', qtl: '📍', marker: '🔖', accession: '🌱', cultivar: '🍎', trait: '📊', trait_term: '📏', domain: '🧩', pathway: '⚗️', method: '🌾', technique: '🔧', procedure: '📋', step: '▶️' };
      const groupHits = (rows) => {
        const g = {};
        (rows || []).forEach((c) => { (g[c.type] = g[c.type] || []).push(c); });
        return g;
      };
      const renderHits = (rows, kbmode) => {
        const g = groupHits(rows);
        return Object.keys(g).map((t) => h('div', { key: (kbmode ? 'kb' : 'd') + t, className: 'obv2-sec' },
          h('div', { className: 'obv2-sm obv2-muted' }, (typeIcon[t] || '•') + ' ' + (ETYPE_ZH[t] || t) + '（' + g[t].length + '）'),
          h('div', { className: 'obv2-chips' }, g[t].map((c, i) => h('button', {
            key: i, className: 'obv2-chip', title: c.id,
            onClick: () => kbmode ? openHit({ type: c.type === 'step' ? 'step' : c.type, id: c.id, label: c.label }) : openHit(c),
          }, c.label || c.id, c.detail ? h('span', { className: 'obv2-muted obv2-xs' }, ' · ' + c.detail) : null)))));
      };
      const hasHits = (hits && hits.length) || (kbhits && kbhits.length);
      return h('div', null,
        h('div', { className: 'obv2-card' },
          h('div', { className: 'obv2-row obv2-spread obv2-wrap' },
            h('div', null,
              h('div', { className: 'obv2-h2' }, '知识探索'),
              h('div', { className: 'obv2-sm obv2-muted' }, '搜索科学对象，理解知识，开展研究。输入基因 / QTL / 标记 / 种质 / 性状词 / 育种方法；点击命中进入专业详情，再沿关系网络推进。')),
            h('div', { className: 'obv2-row obv2-gap' },
              sec ? h('button', { className: 'obv2-btn obv2-mini', onClick: () => setSec(null) }, '← 返回搜索') : null,
              h('button', { className: 'obv2-btn obv2-mini' + (sec === 'K01' ? ' primary' : ''), onClick: () => setSec(sec === 'K01' ? null : 'K01') }, '知识体系'),
              h('button', { className: 'obv2-btn obv2-mini' + (sec === 'K02' ? ' primary' : ''), onClick: () => setSec(sec === 'K02' ? null : 'K02') }, '科学机制'))),
          h('div', { className: 'obv2-row', style: { marginTop: 8, gap: 8 } },
            h('input', { className: 'obv2-input', value: q, placeholder: '如 MD16G1045200 / qPHI.TB-ch15(TEL).1 / AX-105190956 / PI 588795 / fruit acidity / 回交育种', onChange: (e) => setQ(e.target.value), onKeyDown: (e) => { if (e.key === 'Enter') search(); } }),
            h('button', { className: 'obv2-btn primary', onClick: search }, '搜索')),
          busy ? Spinner() : null,
          !busy && !sec && !cur && hits && !hits.length && !kbhits.length ? h('div', { className: 'obv2-note obv2-sm obv2-sec' }, '没有命中。可尝试：基因 ID（MD16G…）、QTL 标签、标记名、种质登录号（如 PI 588795）、GDR 性状词（如 fruit acidity）、育种方法（如 回交育种）。缺口如实显示，不猜测。') : null,
          !busy && !sec && hits && hits.length ? h('div', { className: 'obv2-sec' }, renderHits(hits, false)) : null,
          !busy && !sec && kbhits && kbhits.length ? h('div', { className: 'obv2-sec' }, h('div', { className: 'obv2-sm obv2-muted' }, '知识对象（本体包）'), renderHits(kbhits, true)) : null),
        !sec && cur ? h('div', { className: 'obv2-card', style: { marginTop: 10 } },
          h('div', { className: 'obv2-row', style: { marginBottom: 6 } },
            h('button', { className: 'obv2-btn obv2-mini', disabled: !hist.length, onClick: goBack }, '← 后退'),
            h('button', { className: 'obv2-btn obv2-mini', onClick: () => { setCur(null); setHist([]); } }, '关闭详情')),
          h(EntityReport, { etype: cur.type, eid: cur.id, elabel: cur.label, askAgent: props.askAgent, openDrawer: props.openDrawer, onOpenEntity: openHit })) : null,
        sec === 'K01' ? h('div', { className: 'obv2-card', style: { marginTop: 10 } }, h(K01, { openDrawer: props.openDrawer })) : null,
        sec === 'K02' ? h('div', { className: 'obv2-card', style: { marginTop: 10 } }, h(K02, { askAgent: props.askAgent, openDrawer: props.openDrawer })) : null);
    }

    // 内部调试：全图 / 规则登记 / 映射登记（非科研入口，由设置页进入）
    // 性状映射人工审核（R1D）：审核结果写回 mappings.json，概念展开即时生效
    function MapReview() {
      const [nonce, setNonce] = useState(0);
      const st = useApi('/mappings?_=' + nonce, [nonce]);
      const [busyId, setBusyId] = useState(null);
      const [msg, setMsg] = useState(null);
      const [concept, setConcept] = useState('fruit_acidity');
      if (st.loading) return Spinner();
      if (st.error) return ErrBox({ error: st.error });
      const rows = ((st.data && st.data.rows) || []).filter((m) => m.concept === concept);
      const concepts = [];
      ((st.data && st.data.rows) || []).forEach((m) => { if (concepts.indexOf(m.concept) < 0) concepts.push(m.concept); });
      function review(m, decision) {
        setBusyId(m.mapping_id); setMsg(null);
        fetch(API + '/mapping_review', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mapping_id: m.mapping_id, decision: decision }) })
          .then((r) => r.json()).then((d) => {
            setBusyId(null);
            if (!d.ok) setMsg('写入失败：' + d.error);
            else { setMsg('已记录：' + d.raw_term + ' → ' + d.review_status); setNonce(nonce + 1); }
          }).catch((e) => { setBusyId(null); setMsg('写入失败：' + String(e)); });
      }
      const toneOf = (t) => (t === 'EXACT' ? 'ok' : t === 'REJECTED' ? 'err' : t === 'CANDIDATE' ? 'idle' : 'warn');
      return h('div', { className: 'obv2-card' },
        h('div', { className: 'obv2-h3' }, '性状映射审核'),
        h('div', { className: 'obv2-sm obv2-muted' }, '审核是语义决策：批准的术语进入概念展开（如 fruit_acidity → titratable acidity）；REJECTED 始终排除。写回 mappings.json，全接口即时生效。版本 ' + ((st.data && st.data.version) || '') + '。'),
        h('div', { className: 'obv2-chips obv2-sec' }, concepts.map((c) => h('button', { key: c, className: 'obv2-btn' + (concept === c ? ' primary' : ''), onClick: () => setConcept(c) }, c))),
        msg ? h('div', { className: 'obv2-note obv2-sm' }, msg) : null,
        h('div', { className: 'obv2-table obv2-sec' }, rows.map((m) => h('div', { key: m.mapping_id, className: 'obv2-trow', style: { alignItems: 'center' } },
          h('span', null, h(Badge, { tone: toneOf(m.mapping_type) }, m.mapping_type), ' ', m.raw_term,
            (m.restrictions || []).length ? h('span', { className: 'obv2-muted obv2-xs' }, ' · 限制: ' + (m.restrictions || []).join('; ')) : null,
            m.review_note ? h('span', { className: 'obv2-muted obv2-xs' }, ' · 备注: ' + m.review_note) : null),
          h('span', { className: 'obv2-row obv2-gap' },
            h(Badge, { tone: m.review_status === 'approved' ? 'ok' : m.review_status === 'rejected' ? 'err' : 'idle' }, m.review_status || 'pending'),
            m.mapping_type !== 'REJECTED' ? h('button', { className: 'obv2-btn obv2-mini', disabled: busyId === m.mapping_id, onClick: () => review(m, 'approved') }, '通过') : null,
            h('button', { className: 'obv2-btn obv2-mini', disabled: busyId === m.mapping_id, onClick: () => review(m, m.review_status === 'rejected' ? 'pending' : 'rejected') }, m.review_status === 'rejected' ? '撤销拒绝' : '拒绝'))))));
    }

    function DebugView(props) {
      const [mode, setMode] = useState('graph');
      return h('div', null,
        h('div', { className: 'obv2-card' },
          h('div', { className: 'obv2-row obv2-spread' },
            h('div', { className: 'obv2-h2' }, '开发者调试'),
            h('button', { className: 'obv2-btn obv2-mini', onClick: props.onExit }, '返回设置')),
          h('div', { className: 'obv2-sm obv2-muted' }, '内部结构与登记核验工具，不属于科研工作区。映射审核是例外：它是让 W01 概念扩展可靠落地的 curation 工作。'),
          h('div', { className: 'obv2-segrow obv2-sec' },
            h('button', { className: 'obv2-seg' + (mode === 'graph' ? ' active' : ''), onClick: () => setMode('graph') }, '本体全图'),
            h('button', { className: 'obv2-seg' + (mode === 'mapreview' ? ' active' : ''), onClick: () => setMode('mapreview') }, '映射审核'),
            h('button', { className: 'obv2-seg' + (mode === 'rules' ? ' active' : ''), onClick: () => setMode('rules') }, '规则登记'),
            h('button', { className: 'obv2-seg' + (mode === 'maps' ? ' active' : ''), onClick: () => setMode('maps') }, '映射登记'))),
        h('div', { style: { marginTop: 10 } },
          mode === 'graph' ? h(GraphView, { meta: props.meta, openDrawer: props.openDrawer })
            : mode === 'mapreview' ? h(MapReview, null)
            : mode === 'rules' ? h(K04, { askAgent: props.askAgent, openDrawer: props.openDrawer })
            : h(K05, null)));
    }

    function GraphView(props) {
      const st = useApi('/graph', []);
      const [mode, setMode] = useState('all');       // node-kind lens
      const [relLens, setRelLens] = useState('all');  // edge-relation lens
      const [query, setQuery] = useState('');
      const [selectedId, setSelectedId] = useState(null);
      const [focusId, setFocusId] = useState(null);

      const allNodes = (st.data && st.data.nodes) || [];
      const allEdges = (st.data && st.data.edges) || [];
      const nodeById = useMemo(() => { const m = new Map(); allNodes.forEach((n) => m.set(n.id, n)); return m; }, [allNodes]);

      if (st.loading) return Spinner();
      if (st.error) return ErrBox({ error: st.error });
      const d = st.data || { nodes: [], edges: [], kindColors: {} };

      function neighbors(start, depth) {
        const adj = new Map();
        allEdges.forEach((e) => { if (!adj.has(e.s)) adj.set(e.s, []); adj.get(e.s).push(e.o); if (!adj.has(e.o)) adj.set(e.o, []); adj.get(e.o).push(e.s); });
        const seen = new Set([start]); let frontier = [start];
        for (let k = 0; k < depth; k++) { const nxt = []; frontier.forEach((id) => (adj.get(id) || []).forEach((to) => { if (!seen.has(to)) { seen.add(to); nxt.push(to); } })); frontier = nxt; }
        return seen;
      }

      const nodeLens = mode === 'tbox' ? TBOX : mode === 'abox' ? ABOX : mode === 'mapping' ? MAP : null;
      const q = query.trim().toLowerCase();
      const focusSet = focusId ? neighbors(focusId, 2) : null;
      const visNodes = allNodes.filter((n) => {
        if (nodeLens && !nodeLens.includes(n.k)) return false;
        if (focusSet && !focusSet.has(n.id)) return false;
        if (q) return (n.id && n.id.toLowerCase().includes(q)) || (n.l && String(n.l).toLowerCase().includes(q)) || (n.le && String(n.le).toLowerCase().includes(q)) || (n.def && String(n.def).toLowerCase().includes(q));
        return true;
      });
      const visId = new Set(visNodes.map((n) => n.id));
      // drop inverse-duplicate pairs (hasSubClass/hasPart/producedBy/hasSubMethod
      // mirror subClassOf/partOf/produces/subMethodOf and would draw the same
      // link twice); keep one representative per unordered pair per family.
      const INV_FAMILY = { subClassOf: 'sub', hasSubClass: 'sub', partOf: 'part', hasPart: 'part', produces: 'prod', producedBy: 'prod', subMethodOf: 'meth', hasSubMethod: 'meth' };
      const pairKeep = new Map();
      allEdges.forEach((e, i) => {
        const fam = INV_FAMILY[e.p];
        if (!fam) return;
        const key = fam + '|' + (e.s < e.o ? e.s + '¦' + e.o : e.o + '¦' + e.s);
        if (!pairKeep.has(key)) pairKeep.set(key, i);
      });
      const visEdges = allEdges.filter((e, i) => {
        if (!visId.has(e.s) || !visId.has(e.o)) return false;
        if (relLens !== 'all' && edgeKind(e) !== relLens) return false;
        const fam = INV_FAMILY[e.p];
        if (!fam) return true;
        const key = fam + '|' + (e.s < e.o ? e.s + '¦' + e.o : e.o + '¦' + e.s);
        return pairKeep.get(key) === i;
      });

      const kindCounts = {};
      allNodes.forEach((n) => { kindCounts[n.k] = (kindCounts[n.k] || 0) + 1; });
      const kinds = Object.keys(kindCounts).sort((a, b) => kindCounts[b] - kindCounts[a]);
      const kindColorOf = (k) => (d.kindColors && d.kindColors[k]) || (k === 'rule' ? PKIND_COLOR.rule : '#78909c');
      const ekindCount = {};
      allEdges.forEach((e) => { const k = edgeKind(e); ekindCount[k] = (ekindCount[k] || 0) + 1; });

      function onSelect(id) {
        setSelectedId(id);
        const n = nodeById.get(id);
        props.openDrawer('节点 · ' + ((n && n.l) || id), h(NodeDetail, { id }));
      }
      function onEdge(e) {
        const m = predMeta(e.p);
        const s = nodeById.get(e.s), o = nodeById.get(e.o);
        const body = h('div', null,
          h('div', { className: 'obv2-dt-title' }, m.zh),
          h('div', { className: 'obv2-muted obv2-sm' }, h('code', null, e.p), ' · 关系类别：', m.kind),
          h('div', { className: 'obv2-sec' },
            h('div', { className: 'obv2-relrow' }, '起点  ', h('b', null, s ? s.l : e.s), ' ', h('code', null, e.s)),
            h('div', { className: 'obv2-relrow' }, '终点  ', h('b', null, o ? o.l : e.o), ' ', h('code', null, e.o))),
          e.status ? h('div', { className: 'obv2-sm obv2-sec' }, '状态：', h(Badge, { tone: toneForStatus(e.status) }, e.status)) : null,
          (e.scope && e.scope.length) ? h('div', { className: 'obv2-sm obv2-sec' }, '适用任务：', (Array.isArray(e.scope) ? e.scope : [e.scope]).join(' · ')) : null,
          e.condition ? h('div', { className: 'obv2-sm obv2-sec' }, '条件：' + e.condition) : null,
          e.note ? h('div', { className: 'obv2-sm obv2-sec' }, String(e.note)) : null,
          h('div', { className: 'obv2-muted obv2-xs obv2-sec' }, '边含义由谓词与来源共同确定；结构边≠科学证实。规则边来自 rules.yaml 的 when→then.prefer。'));
        props.openDrawer('关系 · ' + m.zh, body);
      }

      const seg = (cur, val, label, count, setter) => h('button', { className: 'obv2-seg' + (cur === val ? ' active' : ''), onClick: () => setter(val) }, label + (count !== undefined ? ' ' + count : ''));

      return h('div', null,
        h('div', { className: 'obv2-row obv2-spread obv2-wrap' },
          h('div', null,
            h('div', { className: 'obv2-h2' }, '本体图谱'),
            h('div', { className: 'obv2-muted obv2-sm' }, 'TBox 分类 / ABox 实例 / 过程·因果 / 规则因果 / Mapping 跨源 多层关系；共 ' + allNodes.length + ' 节点 · ' + visEdges.length + ' 边（已合并反向重复）。分层布局：类层级为骨架，实例挂于锚点类；滚轮缩放、拖拽平移。')),
          h('div', { className: 'obv2-segrow' },
            seg(mode, 'all', '全部节点', undefined, setMode), seg(mode, 'tbox', 'TBox', undefined, setMode),
            seg(mode, 'abox', 'ABox', undefined, setMode), seg(mode, 'mapping', '数据映射', undefined, setMode))),
        h('div', { className: 'obv2-row obv2-spread obv2-wrap obv2-sec' },
          h('div', { className: 'obv2-segrow' }, REL_LENS.map(([v, l]) => seg(relLens, v, l, ekindCount[v] || 0, setRelLens))),
          h('div', { className: 'obv2-row obv2-gap' },
            h('button', { className: 'obv2-btn obv2-mini', disabled: !selectedId, onClick: () => setFocusId(selectedId) }, '聚焦所选（2 跳）'),
            focusId ? h('button', { className: 'obv2-btn obv2-mini', onClick: () => setFocusId(null) }, '取消聚焦') : null)),
        h('div', { className: 'obv2-row obv2-gap obv2-sec' },
          h('input', { className: 'obv2-input', placeholder: '按 id / 中英文标签 / 定义过滤…', value: query, onChange: (e) => setQuery(e.target.value) }),
        ),
        h('div', { className: 'obv2-legend obv2-sec' },
          [['struct', '结构/归属'], ['causal', '因果/过程'], ['rule', '规则因果'], ['mapping', '映射'], ['evidence', '证据']].map(([k, l]) =>
            h('span', { key: k }, h('i', { style: { borderTopColor: PKIND_COLOR[k] } }), l + '（' + (ekindCount[k] || 0) + '）'))),
        h('div', { className: 'obv2-chips obv2-sec' }, kinds.slice(0, 24).map((k) =>
          h(Chip, { key: k }, h('span', { className: 'obv2-dot', style: { background: kindColorOf(k) } }), kindLabel(k), ' ' + kindCounts[k]))),
        h('div', { className: 'obv2-graphrow' },
          h(GraphSvg, { nodes: visNodes, edges: visEdges, kindColors: d.kindColors || {}, selectedId, onSelect, onEdge }),
          h('div', { className: 'obv2-graphlist' },
            h('div', { className: 'obv2-h3' }, '匹配节点 ' + visNodes.length + ' / ' + allNodes.length),
            h('div', { className: 'obv2-scroll' },
              visNodes.length ? visNodes.slice(0, 300).map((n) => h('button', { key: n.id, className: 'obv2-nodeitem' + (selectedId === n.id ? ' active' : ''), onClick: () => onSelect(n.id) },
                h('span', { className: 'obv2-dot', style: { background: kindColorOf(n.k) } }),
                h('span', { className: 'obv2-ellipsis' }, n.l || n.id),
                h('span', { className: 'obv2-muted obv2-xs' }, kindLabel(n.k)))) : h(Empty, null)))));
    }

    // ===================== v3.0 关系网络组件（WP1 主题投影 + WP4 动态关系网络） =====================
    // 设计依据：v3.0_spec.yaml graph_frontend / ontology_migration.public_projection / scientific_networks。
    // 铁律：所有节点与边来自真实查询（/relations 关系契约）；无固定示例图；空=明示缺口，不伪造。
    const PRED_ZH = {
      located_on: '定位于', has_transcript: '拥有转录本', has_domain: '拥有结构域',
      annotated_to: 'GO 注释', participates_in: '参与通路', ortholog_of: '直系同源',
      functionally_associated_with: '功能关联', associated_with: '统计关联', overlaps_interval: '区间重叠',
      held_by: '保存于', has_parent: '亲本', has_observation: '表型观测', mentioned_in: '文献提及',
      experimentally_supported_by: '实验支持', applicable_under: '适用条件', encodes: '编码',
      has_sequence: '拥有序列', has_homology_annotation: '同源注释', has_ko: 'KEGG 直系同源',
      member_of_pathway: '通路归属', cooccurs_with: '文献共现', interacts_with: '蛋白互作',
      has_ortholog: '直系同源', overlaps_qtl_interval: '区间重叠', overlaps_marker_interval: '区间重叠',
      associates_trait: '关联性状', cites: '引用', has_transcript_structure: '转录本结构',
      has_source_term: '展开源术语', excludes_term: '排除术语', has_statistical_association: '统计关联（聚合）',
      distinct_from: '概念边界', has_observation_variable: '观测变量', narrower_concept_of: '下位概念',
      submethod_of: '子方法', requires_input: '需要输入', produces: '产生输出',
      applicable_when: '适用条件', has_scope_note: '范围说明'
    };
    const CONF_ZH = { high: '高置信', medium: '中置信', low: '低置信', unresolved: '未解析', lead_only: '线索级' };
    function relStyle(e) {
      const s = e.semantic_status || '';
      if (s === 'asserted') return { color: '#6aa87f', dash: null };
      if (s.indexOf('annotation') >= 0 || s.indexOf('pathway_membership') >= 0) return { color: '#c9a45c', dash: '5,4' };
      if (s.indexOf('not_causal') >= 0 || s.indexOf('association') >= 0) return { color: '#c97f5c', dash: '2,4' };
      if (s.indexOf('transferred') >= 0 || s.indexOf('orthology') >= 0) return { color: '#8a93a6', dash: '6,3' };
      if (s.indexOf('cooccurrence') >= 0) return { color: '#a67fb0', dash: '3,3' };
      return { color: '#6aa87f', dash: null };
    }
    function objExpandable(e) {
      // 仅数据实体可再展开： Gene（不含 ortholog: 前缀）/QTL/Accession/Marker
      const oid = e.object_id || '';
      if (e.object_type === 'Gene' && oid.indexOf('ortholog:') !== 0) return { type: 'gene', id: oid };
      if (e.object_type === 'QTL') return { type: 'qtl', id: oid };
      if (e.predicate === 'has_parent') return { type: 'accession', id: oid.replace(/^parent:/, '') };
      if (e.object_type === 'Accession') return { type: 'accession', id: oid };
      if (e.object_type === 'Marker') return { type: 'marker', id: oid };
      return null;
    }
    const OBJ_COLOR = { Gene: '#4f8f6b', GeneProduct: '#4f8f6b', Transcript: '#7a9e8e', Domain: '#b08d57', GOTerm: '#c9a45c', Pathway: '#c9a45c', KO: '#c9a45c', QTL: '#5c7fc9', Trait: '#b05c7f', Accession: '#6b8f4f', Institute: '#78909c', Marker: '#8f6bb0', Publication: '#8a93a6', PhenotypicObservation: '#5ca8a0', GenomicRegion: '#607d8b' };

    function ContractDrawer(props) {
      const e = props.edge;
      const rows = [
        ['谓词 predicate', String(e.predicate || '')],
        ['主语 → 宾语', (e.subject_id || '') + '（' + (e.subject_type || '') + '） → ' + (e.object_id || '') + '（' + (e.object_type || '') + '）'],
        ['来源 source', e.source], ['来源版本', e.source_version],
        ['证据类型 evidence_type', e.evidence_type],
        ['生成方法 generation_method', String(e.generation_method || '')],
        ['语义状态 semantic_status', (e.semantic_status || '') + (/not_|transferred|cooccurrence/.test(e.semantic_status || '') ? '（推断类，非事实断言）' : '')],
        ['置信度', e.confidence_profile
          ? ('身份映射：' + (e.confidence_profile.identity_mapping && e.confidence_profile.identity_mapping.status || '—') +
             (e.confidence_profile.identity_mapping && e.confidence_profile.identity_mapping.overlap_bp != null ? '（overlap ' + e.confidence_profile.identity_mapping.overlap_bp + 'bp）' : '') +
             '；同源推断：' + (e.confidence_profile.orthology_inference && e.confidence_profile.orthology_inference.provider || '—') +
             ' 原始置信 ' + (e.confidence_profile.orthology_inference && e.confidence_profile.orthology_inference.provider_confidence != null ? e.confidence_profile.orthology_inference.provider_confidence : '—') +
             '；功能迁移：' + (e.confidence_profile.functional_transfer && e.confidence_profile.functional_transfer.status || '—'))
          : (e.confidence ? (CONF_ZH[e.confidence] || e.confidence) + '（' + (e.confidence_basis || '') + '）' : '—')],
        ['物种 / 组装', ((e.taxon || '—') + ' / ' + (e.assembly || '—'))],
        ['文献 publication_id', e.publication_id ? ('PMID ' + e.publication_id + ' · europepmc.org/article/MED/' + e.publication_id) : '—'],
        ['score', e.score != null ? String(e.score) : '—'],
        ['限定 qualifiers', e.qualifiers ? JSON.stringify(e.qualifiers) : '—'],
      ];
      return h('div', null,
        h('div', { className: 'obv2-dt-title' }, (PRED_ZH[e.predicate] || e.predicate)),
        h(KVTable, { rows: rows }),
        h('div', { className: 'obv2-muted obv2-xs obv2-sec' }, '关系契约 v3.0：semantic_status 显式声明推断边界；overlap≠因果、同源≠同功能、共现≠断言、STRING=功能关联非物理互作。'));
    }

    function MethodReport(props) {
      const st = useApi('/node?id=' + encodeURIComponent(props.id), [props.id]);
      const proc = useApi('/subgraph?id=' + encodeURIComponent(props.id) + '&depth=1&budget=40', [props.id]);
      if (st.loading) return Spinner();
      if (st.error) return ErrBox({ error: st.error });
      const r = (st.data && st.data.kbRecord) || {};
      const node = (st.data && st.data.node) || {};
      const sec = (title, arr, icon) => (arr && arr.length) ? h('div', { className: 'obv2-sec' },
        h('div', { className: 'obv2-h3' }, (icon || '▸') + ' ' + title),
        h('ul', { className: 'obv2-ul' }, arr.map((x, i) => h('li', { key: i, className: 'obv2-sm' }, String(x))))) : null;
      const steps = ((proc.data && proc.data.nodes) || []).filter((n) => n.k === 'step').sort((a, b) => (a.id < b.id ? -1 : 1));
      return h('div', null,
        h('div', { className: 'obv2-dt-title' }, r.label_zh || node.l || props.id),
        r.label_en ? h('div', { className: 'obv2-muted obv2-sm' }, r.label_en) : null,
        h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '▸ 科学原理'),
          h('div', { className: 'obv2-sm', style: { lineHeight: 1.7 } }, r.definition || node.def || '（本地知识包无定义）')),
        sec('适用条件（前置条件）', r.preconditions),
        sec('输入', r.inputs), sec('产出', r.outputs),
        steps.length ? h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '▸ 过程关系（' + steps.length + ' 步）'),
          h('ol', { className: 'obv2-ul' }, steps.map((s) => h('li', { key: s.id, className: 'obv2-sm' }, s.l || s.id)))) : null,
        sec('关键术语', r.key_terms), sec('风险与限制', r.failure_modes),
        sec('可结合技术', r.combines_with),
        h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '▸ 果树育种中的限制'),
          h('div', { className: 'obv2-sm', style: { lineHeight: 1.7 } }, '果树高度杂合、童期长、世代周期长：理论背景回复率不能直接等同于轮回亲本全部优良性状的恢复；具体代数依目标性状与背景回复要求确定，无固定回交代数适用于所有目标。'),
          h('button', { className: 'obv2-btn obv2-sec', onClick: () => props.askAgent && props.askAgent('请基于本地知识包与真实数据，解释「' + (r.label_zh || props.id) + '」在果树育种中的适用场景、风险与替代方案；并给出本地数据中可验证的相关种质/性状/QTL 线索。', { entity: 'method', focus: props.id }) }, '交给 Agent 深入研究')));
    }

    function EvidenceMatrix(props) {
      // 裁决 6.3：多维证据对照（禁止未验证加权评分）。行=区间基因，列=证据维度，全部实际查询。
      const genes = props.genes || [];
      const [rows, setRows] = useState(null);
      const [busy, setBusy] = useState(false);
      function build() {
        setBusy(true);
        Promise.all(genes.map((g) => fetch(API + '/relations?type=gene&id=' + encodeURIComponent(g) + '&limit=200').then((r) => r.json()).catch(() => ({ edges: [] })))).then((ds) => {
          const out = ds.map((d, i) => {
            const es = d.edges || [];
            const has = (p) => es.filter((e) => e.predicate === p);
            const ppi = has('functionally_associated_with');
            const lit = has('mentioned_in');
            return {
              gene: genes[i],
              interval: has('overlaps_interval').length > 0 || d.ok,
              domain: has('has_domain').length,
              go: has('annotated_to').length,
              pathway: has('participates_in').length,
              ortholog: has('ortholog_of').map((e) => (e.qualifiers && e.qualifiers.ortholog_species) || '').filter(Boolean).join('/'),
              ppi_max: ppi.length ? Math.max.apply(null, ppi.map((e) => e.score || 0)) : null,
              ppi_conf: ppi.length ? (ppi.filter((e) => e.confidence === 'high').length ? 'high' : ppi[0].confidence) : null,
              lit_n: lit.length,
            };
          });
          setRows(out); setBusy(false);
        });
      }
      const cell = (v, yesno) => v == null || v === '' ? h('span', { className: 'obv2-muted' }, '缺失') : (yesno ? '✓' : v);
      return h('div', { className: 'obv2-sec' },
        h('div', { className: 'obv2-h3' }, '候选基因多维证据对照（' + genes.length + ' 个区间基因）'),
        h('div', { className: 'obv2-muted obv2-sm' }, '仅并列实际证据维度，不做加权评分（未验证评分被禁止）；「缺失」如实显示。'),
        rows ? h('div', { style: { overflowX: 'auto' } },
          h('table', { className: 'obv2-table' },
            h('thead', null, h('tr', null, ['基因', '结构域', 'GO', '通路', '同源', 'STRING最高', 'STRING置信', '文献'].map((t) => h('th', { key: t }, t)))),
            h('tbody', null, rows.map((r) => h('tr', { key: r.gene },
              h('td', null, h('code', null, r.gene)), h('td', null, cell(r.domain)), h('td', null, cell(r.go)),
              h('td', null, cell(r.pathway)), h('td', null, cell(r.ortholog)),
              h('td', null, r.ppi_max != null ? r.ppi_max : h('span', { className: 'obv2-muted' }, '缺失')),
              h('td', null, r.ppi_conf ? (CONF_ZH[r.ppi_conf] || r.ppi_conf) : h('span', { className: 'obv2-muted' }, '缺失')),
              h('td', null, cell(r.lit_n))))))) : null,
        h('button', { className: 'obv2-btn primary', style: { marginTop: 8 }, disabled: busy, onClick: build }, busy ? '查询中…' : rows ? '重新对照' : '生成对照表（实际查询 ' + genes.length + ' 个基因）'));
    }

    function RelationGraph(props) {
      // 以真实关系契约为边的中心放射图：初始预算 25 节点，按需展开第二环。
      const center = props.center;
      const [relSt, setRelSt] = useState({ loading: false, data: null, error: null });
      const [rings, setRings] = useState({});        // nodeKey -> {loading, edges, error}
      const [predFilter, setPredFilter] = useState('all');
      const [selEdge, setSelEdge] = useState(null);
      const BUDGET = 25;

      useEffect(() => {
        if (!center) { setRelSt({ loading: false, data: null, error: null }); setRings({}); setSelEdge(null); return; }
        let alive = true;
        setRelSt({ loading: true, data: null, error: null }); setRings({}); setSelEdge(null);
        fetch(API + '/relations?type=' + center.type + '&id=' + encodeURIComponent(center.id) + '&limit=80')
          .then((r) => r.json()).then((d) => { if (alive) setRelSt({ loading: false, data: d, error: d.ok === false ? d.error : null }); })
          .catch((e) => { if (alive) setRelSt({ loading: false, data: null, error: String((e && e.message) || e) }); });
        return () => { alive = false; };
      }, [center && center.type, center && center.id]);

      function expand(key, type, id) {
        if (rings[key] && !rings[key].error) return;
        setRings((o) => Object.assign({}, o, { [key]: { loading: true, edges: [], error: null } }));
        fetch(API + '/relations?type=' + type + '&id=' + encodeURIComponent(id) + '&limit=50')
          .then((r) => r.json()).then((d) => setRings((o) => Object.assign({}, o, { [key]: { loading: false, edges: (d.ok && d.edges) || [], error: d.ok === false ? d.error : null } })))
          .catch((e) => setRings((o) => Object.assign({}, o, { [key]: { loading: false, edges: [], error: String((e && e.message) || e) } })));
      }

      if (!center) return h('div', { className: 'obv2-muted obv2-sm' }, '搜索或点击主题中的一个科研对象，这里将以其为中心生成真实关系网络。');
      if (relSt.loading) return Spinner();
      if (relSt.error) return ErrBox({ error: relSt.error });
      const data = relSt.data || { edges: [] };
      let edges = data.edges || [];
      const preds = data.predicates_present || [];
      if (predFilter !== 'all') edges = edges.filter((e) => e.predicate === predFilter);
      const truncated = edges.length > BUDGET;
      const ring1 = edges.slice(0, BUDGET);
      const ring1ids = ring1.map((e) => e.object_id);

      // 已展开节点的第二环
      const ring2 = [];
      ring1.forEach((e) => {
        const ex = objExpandable(e);
        if (!ex) return;
        const r = rings[ex.type + ':' + ex.id];
        if (r && r.edges) r.edges.slice(0, 6).forEach((e2) => { if (e2.object_id !== center.id && ring1ids.indexOf(e2.object_id) < 0) ring2.push({ parent: ex.id, edge: e2 }); });
      });

      // 布局
      const W = 980, H = 640, cx = W / 2, cy = H / 2;
      const pos = new Map();
      pos.set(center.id, { x: cx, y: cy });
      const R1 = 165;
      ring1.forEach((e, i) => { const a = (2 * Math.PI * i) / Math.max(1, ring1.length) - Math.PI / 2; pos.set(e.object_id, { x: cx + R1 * Math.cos(a), y: cy + R1 * Math.sin(a), a: a }); });
      // 第二环按父节点扇区排布
      const byParent = {};
      ring2.forEach((r2) => { (byParent[r2.parent] = byParent[r2.parent] || []).push(r2); });
      Object.keys(byParent).forEach((p) => {
        const pa = pos.get(p); if (!pa) return;
        const list = byParent[p];
        list.forEach((r2, i) => {
          const a = pa.a + (i - (list.length - 1) / 2) * 0.42;
          pos.set(r2.edge.object_id, { x: cx + 300 * Math.cos(a), y: cy + 300 * Math.sin(a), a: a });
        });
      });
      const fmt = (s, n) => { s = String(s == null ? '' : s); return s.length > (n || 18) ? s.slice(0, n || 18) + '…' : s; };
      const drawn = new Set();
      const edgeEls = [];
      ring1.forEach((e, i) => {
        const a = pos.get(center.id), b = pos.get(e.object_id); if (!b) return;
        const stl = relStyle(e);
        drawn.add(e.relationship_id);
        edgeEls.push(h('g', { key: 'e1' + i, style: { cursor: 'pointer' }, onClick: () => setSelEdge(e) },
          h('line', { x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: stl.color, strokeWidth: selEdge === e ? 2.6 : 1.4, strokeDasharray: stl.dash || undefined }),
          h('text', { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 - 3, fill: stl.color, fontSize: 9.5, textAnchor: 'middle' }, fmt(PRED_ZH[e.predicate] || e.predicate, 10))));
      });
      ring2.forEach((r2, i) => {
        if (drawn.has(r2.edge.relationship_id)) return;
        const a = pos.get(r2.parent), b = pos.get(r2.edge.object_id); if (!a || !b) return;
        const stl = relStyle(r2.edge);
        edgeEls.push(h('g', { key: 'e2' + i, style: { cursor: 'pointer' }, onClick: () => setSelEdge(r2.edge) },
          h('line', { x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: stl.color, strokeWidth: 1.1, strokeDasharray: stl.dash || '2,3' })));
      });
      const nodeEls = [];
      const nodeAt = (id, label, type, opts) => {
        const p = pos.get(id); if (!p) return null;
        opts = opts || {};
        return h('g', { key: 'n' + id + (opts.ring || ''), style: { cursor: 'pointer' }, onClick: opts.onClick || (() => {}) },
          h('circle', { cx: p.x, cy: p.y, r: opts.r || 8, fill: opts.fill || (OBJ_COLOR[type] || '#78909c'), stroke: opts.stroke || '#dfe7e2', strokeWidth: opts.center ? 2.4 : 1 }),
          h('text', { x: p.x, y: p.y + (opts.r || 8) + 12, fill: '#dfe7e2', fontSize: opts.center ? 12 : 9.5, textAnchor: 'middle' }, fmt(label, opts.center ? 22 : 16)));
      };
      nodeEls.push(nodeAt(center.id, center.label || center.id, data.subject && data.subject.type, { center: true, r: 16, fill: '#28684C', onClick: () => {} }));
      ring1.forEach((e) => {
        const ex = objExpandable(e);
        const label = (e.object_id || '').replace(/^(ortholog:|trait:|pathway:|ipr:|ko:|chr:|pub:|parent:|institute:|obs:|sequence:)/, '');
        nodeEls.push(nodeAt(e.object_id, label, e.object_type, { onClick: () => ex ? props.onRecenter(ex.type, ex.id, label) : setSelEdge(e) }));
      });
      ring2.forEach((r2) => {
        const label = (r2.edge.object_id || '').replace(/^(ortholog:|trait:|pathway:|ipr:|ko:|chr:|pub:|parent:|institute:|obs:|sequence:)/, '');
        nodeEls.push(nodeAt(r2.edge.object_id, label, r2.edge.object_type, { r: 6, onClick: () => setSelEdge(r2.edge) }));
      });
      // 展开按钮（第一环可展开节点右下小 +）
      const plusEls = ring1.map((e, i) => {
        const ex = objExpandable(e); if (!ex) return null;
        const key = ex.type + ':' + ex.id; const r = rings[key];
        const p = pos.get(e.object_id); if (!p) return null;
        if (r && !r.loading && !r.error && r.edges.length) return null; // 已展开
        return h('g', { key: 'plus' + i, style: { cursor: 'pointer' }, onClick: (ev) => { ev.stopPropagation(); expand(key, ex.type, ex.id); } },
          h('circle', { cx: p.x + 11, cy: p.y - 11, r: 6.5, fill: '#1d2b25', stroke: '#6aa87f', strokeWidth: 1 }),
          h('text', { x: p.x + 11, y: p.y - 7.5, fill: '#9fd4b8', fontSize: 9, textAnchor: 'middle' }, r && r.loading ? '…' : '+'));
      });
      const expandCount = Object.keys(rings).length;
      const intervalGenes = edges.filter((e) => e.predicate === 'overlaps_interval' && e.object_type === 'Gene').map((e) => e.object_id).slice(0, 8);
      return h('div', null,
        h('div', { className: 'obv2-row obv2-wrap obv2-gap' },
          h('span', { className: 'obv2-chip' }, '中心：' + fmt(center.label || center.id, 24)),
          h('span', { className: 'obv2-chip obv2-muted' }, '契约边 ' + (data.total || 0) + (truncated ? '（显示前 ' + BUDGET + '）' : '')),
          h('span', { className: 'obv2-chip obv2-muted' }, '已展开 ' + expandCount),
          h('button', { className: 'obv2-btn obv2-mini', onClick: () => props.onRecenter(null) }, '清除中心')),
        h('div', { className: 'obv2-chips obv2-sec' },
          [['all', '全部谓词']].concat(preds.map((p) => [p, PRED_ZH[p] || p])).map((pair) =>
            h('button', { key: pair[0], className: 'obv2-seg' + (predFilter === pair[0] ? ' active' : ''), onClick: () => setPredFilter(pair[0]) }, pair[1]))),
        h('div', { className: 'obv2-graphrow' },
          h('svg', { viewBox: '0 0 ' + W + ' ' + H, style: { width: '100%', height: H, background: 'var(--dsw-alias-bg-layer-1,#171b20)', borderRadius: 10, flex: '1 1 auto' } },
            h('defs', null, h('marker', { id: 'obv2-arr', viewBox: '0 0 8 8', refX: 7, refY: 4, markerWidth: 6, markerHeight: 6, orient: 'auto' }, h('path', { d: 'M0,0 L8,4 L0,8 z', fill: '#6aa87f' }))),
            edgeEls, nodeEls, plusEls),
          h('div', { className: 'obv2-graphlist', style: { minWidth: 260 } },
            h('div', { className: 'obv2-h3' }, '关系清单'),
            h('div', { className: 'obv2-scroll' },
              ring1.map((e, i) => h('button', { key: i, className: 'obv2-nodeitem' + (selEdge === e ? ' active' : ''), onClick: () => setSelEdge(e) },
                h('span', { className: 'obv2-dot', style: { background: relStyle(e).color } }),
                h('span', { className: 'obv2-ellipsis' }, (PRED_ZH[e.predicate] || e.predicate) + ' → ' + fmt((e.object_id || '').replace(/^\w+:/, ''), 20)),
                e.confidence ? h('span', { className: 'obv2-muted obv2-xs' }, ' ' + (CONF_ZH[e.confidence] || e.confidence)) : null))))),
        selEdge ? h('div', { className: 'obv2-sec', style: { borderTop: '1px solid var(--dsw-alias-border-l1,#2a2f36)', paddingTop: 10 } }, h(ContractDrawer, { edge: selEdge })) : null,
        center.type === 'qtl' && intervalGenes.length ? h(EvidenceMatrix, { genes: intervalGenes }) : null,
        h('div', { className: 'obv2-muted obv2-xs obv2-sec' }, '节点/边全部来自 /relations 实时查询；虚线=注释/推断类关系，非事实断言；点「+」展开该实体的真实邻居（第二环）。'));
    }

    function TopicNav(props) {
      // WP1 科学主题投影：按科研人员理解知识的方式组织（育种目标/种质/遗传基础/方法/分子育种/评价）。
      // 每个主题只发起真实查询；无数据即明示缺口。
      const [topic, setTopic] = useState('T01');
      const [accQ, setAccQ] = useState('Alkmene');
      const [geneQ, setGeneQ] = useState('MD16G1049000');
      const [hits, setHits] = useState(null);
      const [studies, setStudies] = useState(null);
      const [busy, setBusy] = useState(false);
      const totals = useApi('/q?op=qtl&limit=1', []);
      const markers = useApi('/q?op=marker&limit=1', []);
      const pheno = useApi('/q?op=phenotype&limit=1', []);
      const methods = useApi('/search?q=%E8%82%B2%E7%A7%8D&scope=pack&limit=40', []);
      const concepts = useApi('/q?op=trait_overview&q=fruit_acidity', []);

      function searchAcc() {
        const q = accQ.trim(); if (!q) return; setBusy(true); setHits(null);
        fetch(API + '/resolve?q=' + encodeURIComponent(q) + '&limit=10').then((r) => r.json()).then((d) => { setHits(d.rows || []); setBusy(false); }).catch(() => setBusy(false));
      }
      function openStudies(concept) {
        setBusy(true); setStudies(null);
        fetch(API + '/q?op=trait_overview&q=' + encodeURIComponent(concept)).then((r) => r.json()).then((d) => { setStudies({ concept: concept, data: d }); setBusy(false); }).catch(() => setBusy(false));
      }
      const TTOTAL = (totals.data && totals.data.total) || '—';
      const MTOTAL = (markers.data && markers.data.total) || '—';
      const PTOTAL = (pheno.data && pheno.data.total) || '—';
      const ACID_N = (concepts.data && concepts.data.n_studies_total) || '—';
      const methodList = ((methods.data && methods.data.pack) || []).filter((n) => n.k === 'method');

      const card = (id, icon, zh, desc) => h('button', { key: id, className: 'obv2-btn' + (topic === id ? ' primary' : ''), style: { textAlign: 'left', minWidth: 200, flex: '1 1 200px' }, onClick: () => setTopic(id) },
        h('div', null, icon + ' ' + zh), h('div', { className: 'obv2-xs obv2-muted' }, desc));

      let body = null;
      if (topic === 'T01') body = h('div', null,
        h('div', { className: 'obv2-muted obv2-sm' }, '验证性状语义 → 测量口径 → QTL/GWAS 记录的链条。当前真实覆盖：'),
        h('div', { className: 'obv2-chips obv2-sec' },
          [['fruit_acidity', '果实酸度'], ['fruit_size', '果个'], ['fruit_firmness', '硬度'], ['fruit_skin_color', '果皮色']].map(([k, zh]) =>
            h('button', { key: k, className: 'obv2-chip', onClick: () => openStudies(k) }, zh + '（概念 ' + k + '）'))),
        ACID_N !== '—' ? h('div', { className: 'obv2-sm' }, '果实酸度概念实时展开：' + ACID_N + ' 条 QTL/GWAS 记录（口径：记录数，含审核状态过滤）。') : null,
        studies ? h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '「' + studies.concept + '」真实位点（LOD 降序前 15）'),
          (studies.data.studies || []).slice(0, 15).map((s, i) => h('div', { key: i, className: 'obv2-sm' }, '• ' + (s.id || '') + ' · ' + (s.trait || '') + ' · LOD ' + (s.lod || '—') + ' · ' + (s.Dataset || '').slice(0, 40)))) : null,
        h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, '缺口：苹果果实糖度（SSC/糖组成）尚无概念映射与位点清单——WP7 针对性补充。'));
      else if (topic === 'T02') body = h('div', null,
        h('div', { className: 'obv2-muted obv2-sm' }, '种质身份（Genesys 护照 45,086 份苹果材料）→ 系谱 → 表型观测。输入品种名或材料号：'),
        h('div', { className: 'obv2-row obv2-gap', style: { marginTop: 8 } },
          h('input', { className: 'obv2-input', value: accQ, onChange: (e) => setAccQ(e.target.value), onKeyDown: (e) => { if (e.key === 'Enter') searchAcc(); } }),
          h('button', { className: 'obv2-btn primary', onClick: searchAcc }, '检索')),
        hits ? (hits.length ? h('div', { className: 'obv2-chips obv2-sec' }, hits.map((c, i) => h('button', { key: i, className: 'obv2-chip', title: c.id, onClick: () => props.openInNetwork(c.type === 'cultivar' ? 'accession' : c.type, c.id, c.label) }, (c.label || c.id) + ' · ' + (c.detail || '')))) : h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, '无命中：该名称不在护照/索引中（如实为空）。')) : null);
      else if (topic === 'T03') body = h('div', null,
        h('div', { className: 'obv2-muted obv2-sm' }, '遗传变异 → 定位 → 功能证据。实时规模：QTL/GWAS ' + TTOTAL + ' 条 · 标记 ' + MTOTAL + ' 条 · 苹果基因 52,741（GDDH13 v1.1）。'),
        h('div', { className: 'obv2-row obv2-gap', style: { marginTop: 8 } },
          h('input', { className: 'obv2-input', value: geneQ, onChange: (e) => setGeneQ(e.target.value), placeholder: '基因 ID，如 MD16G1049000' }),
          h('button', { className: 'obv2-btn primary', onClick: () => props.openInNetwork('gene', geneQ.trim(), geneQ.trim()) }, '以该基因为中心建图')),
        h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, '或先到「关系图谱」页搜索任意基因 / QTL / 种质 / 标记。'));
      else if (topic === 'T04') body = h('div', null,
        h('div', { className: 'obv2-muted obv2-sm' }, '育种方法作为专业知识对象呈现（原理/条件/过程/限制），内部本体类默认隐藏。本地知识包方法节点 ' + methodList.length + ' 个：'),
        h('div', { className: 'obv2-chips obv2-sec' }, methodList.map((m) => h('button', { key: m.id, className: 'obv2-chip', title: m.id, onClick: () => props.openDrawer('育种方法 · ' + m.l, h(MethodReport, { id: m.id, askAgent: props.askAgent })) }, m.l))),
        methodList.length ? null : h('div', { className: 'obv2-muted obv2-sm' }, '未命中方法节点（如实为空）。'));
      else if (topic === 'T05') body = h('div', null,
        h('div', { className: 'obv2-muted obv2-sm' }, '分子育种工具链：结构域 / GO / KEGG 通路 / 直系同源（苹果↔桃↔拟南芥）/ STRING 功能关联 / 文献线索。输入基因 ID 在关系图谱中一次性展开全部证据维度：'),
        h('div', { className: 'obv2-row obv2-gap', style: { marginTop: 8 } },
          h('input', { className: 'obv2-input', value: geneQ, onChange: (e) => setGeneQ(e.target.value) }),
          h('button', { className: 'obv2-btn primary', onClick: () => props.openInNetwork('gene', geneQ.trim(), geneQ.trim()) }, '展开证据')),
        h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, '同源经坐标桥（GDDH13 v1.1 ↔ ASM211411v1）三级置信标注；STRING 为功能关联非物理互作；文献共现为 L0 线索非功能验证。'));
      else body = h('div', null,
        h('div', { className: 'obv2-muted obv2-sm' }, '表型鉴定与材料评价。本地真实观测 ' + PTOTAL + ' 条（苹果树体结构 23.6k + 甜樱桃 1.5k）；系谱 502 行（Howard 2021，其中 182 行已连接 Genesys 护照）。'),
        h('div', { className: 'obv2-row obv2-gap', style: { marginTop: 8 } },
          h('input', { className: 'obv2-input', value: accQ, onChange: (e) => setAccQ(e.target.value) }),
          h('button', { className: 'obv2-btn primary', onClick: () => props.openInNetwork('accession', accQ.trim(), accQ.trim()) }, '查材料评价')),
        h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, '缺口：苹果果实品质（糖/酸/硬度）大群体评价数据未入库——WP7 优先级最高；树体结构数据可做结构育种评价。'));

      return h('div', null,
        h('div', { className: 'obv2-row obv2-wrap obv2-gap' },
          card('T01', '🎯', '育种目标', '品质/抗性/农艺性状'), card('T02', '🌱', '种质资源', '身份/系谱/表型'),
          card('T03', '🧬', '遗传基础', '变异/定位/QTL'), card('T04', '🌾', '育种方法', '原理/条件/过程'),
          card('T05', '🔬', '分子育种', '基因功能证据链'), card('T06', '⚖️', '育种评价', '表型/后代/品种')),
        h('div', { className: 'obv2-sec' }, body));
    }

    function OverviewGraph(props) {
      // v3.0 全景总览：宏观数据地图。所有数字来自 /graph_overview 实时聚合；
      // 节点=实体类别（面积∝log₁₀计数），边=类别间真实关系（粗细∝计数）。
      const st = useApi('/graph_overview', []);
      const [sel, setSel] = useState(null);
      if (st.loading) return Spinner();
      if (st.error) return ErrBox({ error: st.error });
      const d = st.data || { nodes: [], edges: [] };
      const nodes = d.nodes || [], edges = d.edges || [];
      const byId = {}; nodes.forEach((n) => { byId[n.id] = n; });
      const W = 1080, H = 760, cx = W / 2, cy = H / 2;
      const R = 265;
      const pos = new Map();
      nodes.forEach((n, i) => {
        const a = (2 * Math.PI * i) / Math.max(1, nodes.length) - Math.PI / 2;
        pos.set(n.id, { x: cx + R * Math.cos(a), y: cy + R * Math.sin(a), a: a });
      });
      const fmtN = (n) => n >= 10000 ? (n / 10000).toFixed(1) + '万' : String(n);
      const nodeR = (n) => 13 + Math.min(14, Math.log10(Math.max(10, n)) * 3.2);
      const relZh = { has_domain: '拥有结构域', annotated_to: 'GO 注释', participates_in: '参与通路', ortholog_of: '直系同源', functionally_associated_with: '功能关联', associated_with: '统计关联', held_by: '保存于', has_parent: '亲本记录', has_observation: '表型观测', mentioned_in: '文献提及', overlaps_interval: '区间重叠' };
      const edgeEls = edges.map((e, i) => {
        const a = pos.get(e.s), b = pos.get(e.o);
        if (!a || !b) return null;
        const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
        const dx = mx - cx, dy = my - cy;
        const len = Math.sqrt(dx * dx + dy * dy) || 1;
        const lx = mx + (dx / len) * 34, ly = my + (dy / len) * 34;
        return h('g', { key: 'oe' + i, style: { cursor: 'pointer' }, onClick: () => setSel({ kind: 'edge', e: e }) },
          h('line', { x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: '#3f5a4c', strokeWidth: 1 + Math.min(5, Math.log10(Math.max(10, e.count))), strokeDasharray: /not_|orthology|cooccurrence|functional/.test(e.semantic_status) ? '6,4' : undefined }),
          h('text', { x: lx, y: ly, fill: '#8fb7a5', fontSize: 9.5, textAnchor: 'middle' }, (relZh[e.predicate] || e.predicate) + ' ' + fmtN(e.count)));
      });
      const nodeEls = nodes.map((n) => {
        const p = pos.get(n.id);
        const r = nodeR(n.count);
        return h('g', { key: 'on' + n.id, style: { cursor: 'pointer' }, onClick: () => setSel({ kind: 'node', n: n }) },
          h('circle', { cx: p.x, cy: p.y, r: r, fill: (OBJ_COLOR[n.type] || '#78909c'), stroke: sel && sel.n === n ? '#ffffff' : '#dfe7e2', strokeWidth: sel && sel.n === n ? 2.2 : 1, opacity: 0.92 }),
          h('text', { x: p.x, y: p.y - r - 5, fill: '#dfe7e2', fontSize: 10.5, textAnchor: 'middle' }, n.label),
          h('text', { x: p.x, y: p.y + 3.5, fill: '#0f1512', fontSize: 9, textAnchor: 'middle', fontWeight: 700 }, fmtN(n.count)));
      });
      const legend = [['annotation_not_function', '注释类（≠功能验证）'], ['association_not_causation', '统计关联（≠因果）'], ['orthology_not_identity', '同源（≠同功能）'], ['functional_association_not_physical_interaction', 'STRING 功能关联'], ['candidate_interval_overlap_not_causal', '区间重叠候选'], ['asserted', '登记事实']];
      return h('div', null,
        h('div', { className: 'obv2-row obv2-wrap obv2-gap' },
          h('span', { className: 'obv2-chip' }, '实体类别 ' + nodes.length),
          h('span', { className: 'obv2-chip' }, '关系类型 ' + edges.length),
          h('span', { className: 'obv2-chip obv2-muted' }, '生成 ' + (d.gen_ms || 0) + ' ms · 实时聚合'),
          h('button', { className: 'obv2-btn obv2-mini', onClick: () => st.reload && st.reload() }, '刷新计数')),
        h('div', { className: 'obv2-muted obv2-xs obv2-sec' }, d.note || ''),
        h('div', { className: 'obv2-legend obv2-sec' }, legend.map(([k, l]) => h('span', { key: k }, h('i', { style: { borderTopColor: '#3f5a4c', borderTopStyle: /not_/.test(k) ? 'dashed' : 'solid' } }), l))),
        h('svg', { viewBox: '0 0 ' + W + ' ' + H, style: { width: '100%', height: H, background: 'var(--dsw-alias-bg-layer-1,#171b20)', borderRadius: 10 } },
          edgeEls,
          h('g', null, h('circle', { cx: cx, cy: cy, r: 30, fill: '#28684C', stroke: '#dfe7e2', strokeWidth: 1.5 }),
            h('text', { x: cx, y: cy - 2, fill: '#eaf5ee', fontSize: 11, textAnchor: 'middle', fontWeight: 700 }, 'OntBreeding'),
            h('text', { x: cx, y: cy + 11, fill: '#bcd9c6', fontSize: 9, textAnchor: 'middle' }, '科学数据网络')),
          nodeEls),
        sel ? h('div', { className: 'obv2-sec', style: { borderTop: '1px solid var(--dsw-alias-border-l1,#2a2f36)', paddingTop: 10 } },
          sel.kind === 'node' ? h('div', null,
            h('div', { className: 'obv2-dt-title' }, sel.n.label + ' · ' + fmtN(sel.n.count) + ' 条'),
            h('div', { className: 'obv2-sm obv2-muted' }, sel.n.note || ''),
            (sel.n.samples || []).length ? h('div', { className: 'obv2-chips obv2-sec' },
              sel.n.samples.map((s, i) => h('button', { key: i, className: 'obv2-chip', title: s.id, onClick: () => props.openInNetwork(sel.n.sample_type, s.id, s.label) }, s.label || s.id)),
              h('span', { className: 'obv2-xs obv2-muted' }, '（点击样本进入单实体关系图谱）')) : null,
            h('div', { className: 'obv2-muted obv2-xs' }, '下钻后看到的是该类别中单实体的真实关系契约。')) :
            h('div', null,
              h('div', { className: 'obv2-dt-title' }, (byId[sel.e.s] || {}).label + ' —' + (relZh[sel.e.predicate] || sel.e.predicate) + '→ ' + (byId[sel.e.o] || {}).label),
              h('div', { className: 'obv2-sm' }, '聚合计数 ' + fmtN(sel.e.count) + ' · 语义状态 ' + sel.e.semantic_status),
              h('div', { className: 'obv2-muted obv2-xs' }, '宏观计数仅用于规模感知；单条结论需回到关系契约核查。'))) : null,
        h('div', { className: 'obv2-muted obv2-xs obv2-sec' }, '回答「图谱是否过少」：单实体图谱按科研问题动态生成（关系图谱页）；本页是全数据版图——13 类实体、11 类真实关系，计数实时计算，无占位节点。'));
    }

    function KGExplorer(props) {
      // 可下钻的真实关系总图：种子 → /kg_subgraph（真实边 BFS）→ 按 BFS 深度分层布局。
      // 只画服务端返回的真实关系；候选/非断言边用虚线区分；点节点换种子下钻，点边看证据。
      const [type, setType] = useState('trait');
      const [idInput, setIdInput] = useState('fruit_acidity');
      const [seed, setSeed] = useState({ type: 'trait', id: 'fruit_acidity' });
      const [depth, setDepth] = useState(2);
      const [budget, setBudget] = useState(120);
      const [st, setSt] = useState({ loading: true, data: null, error: null });
      const [selEdge, setSelEdge] = useState(null);

      useEffect(() => {
        let alive = true; setSt({ loading: true, data: null, error: null });
        fetch(API + '/kg_subgraph?type=' + encodeURIComponent(seed.type) + '&id=' + encodeURIComponent(seed.id) + '&depth=' + depth + '&budget=' + budget, { cache: 'no-store' })
          .then((r) => (r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status))))
          .then((d) => { if (alive) setSt({ loading: false, data: d, error: d && d.ok === false ? (d.error || 'unresolved') : null }); })
          .catch((e) => { if (alive) setSt({ loading: false, data: null, error: String((e && e.message) || e) }); });
        return () => { alive = false; };
      }, [seed.type, seed.id, depth, budget]);

      function colorOf(t) {
        var s = String(t || '').toLowerCase();
        if (s.indexOf('gene') >= 0) return '#e4572e';
        if (s.indexOf('qtl') >= 0 || s.indexOf('gwas') >= 0) return '#2e6fe4';
        if (s.indexOf('trait') >= 0) return '#8e44ad';
        if (s.indexOf('access') >= 0 || s.indexOf('cultivar') >= 0 || s.indexOf('germplasm') >= 0) return '#27ae60';
        if (s.indexOf('method') >= 0 || s.indexOf('technique') >= 0) return '#e67e22';
        if (s.indexOf('marker') >= 0) return '#16a085';
        if (s.indexOf('pathway') >= 0) return '#8d6e63';
        return '#7f8c8d';
      }
      function reSeed(n) {
        var s = String(n.type || '').toLowerCase();
        var tt = s.indexOf('gene') >= 0 ? 'gene'
          : (s.indexOf('qtl') >= 0 || s.indexOf('gwas') >= 0) ? 'qtl'
          : s.indexOf('trait') >= 0 ? 'trait'
          : (s.indexOf('access') >= 0 || s.indexOf('cultivar') >= 0) ? 'accession'
          : (s.indexOf('method') >= 0 || s.indexOf('technique') >= 0) ? 'breeding_method'
          : s.indexOf('marker') >= 0 ? 'marker' : '';
        if (!tt) return;
        setType(tt); setIdInput(n.id); setSeed({ type: tt, id: n.id }); setSelEdge(null);
      }

      var W = 980, H = 660;
      var data = st.data;
      var nodes = (data && data.nodes) || [];
      var edges = (data && data.edges) || [];
      var layout = useMemo(function () {
        var pos = {};
        if (!nodes.length) return { pos: pos };
        var byD = {}; nodes.forEach(function (n) { var k = n.depth || 0; (byD[k] = byD[k] || []).push(n); });
        var keys = Object.keys(byD).map(Number); var maxD = keys.length ? Math.max.apply(null, keys) : 0;
        var cx = W / 2, cy = H / 2;
        (byD[0] || []).forEach(function (n) { pos[n.type + '|' + n.id] = { x: cx, y: cy }; });
        for (var dep = 1; dep <= maxD; dep++) {
          var arr = byD[dep] || []; var R = Math.min(120 * dep, Math.min(W, H) / 2 - 48); var cnt = arr.length || 1;
          arr.forEach(function (n, i) { var ang = (2 * Math.PI * i / cnt) - Math.PI / 2; pos[n.type + '|' + n.id] = { x: cx + R * Math.cos(ang), y: cy + R * Math.sin(ang) }; });
        }
        return { pos: pos };
      }, [data && data.nodes]);

      if (st.loading) return h('div', { className: 'obv2-sec' }, h('span', { className: 'obv2-muted' }, '正在展开真实关系网络…'));
      if (st.error) return h('div', { className: 'obv2-sec' }, h(ErrBox, { error: st.error }),
        h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, '若种子是中间对象（转录本/结构域/区间等）可能不可解析；请改用 基因 / QTL / 性状 / 种质 / 育种方法 作为种子。'));

      var pos = layout.pos;
      var subj = data && data.seed;
      var stat = (data && data.stats) || {};
      var byPred = stat.by_predicate || {};

      var seedBar = h('div', { className: 'obv2-row obv2-gap obv2-wrap', style: { marginBottom: 8 } },
        h('select', { className: 'obv2-input', style: { maxWidth: 150 }, value: type, onChange: function (e) { setType(e.target.value); } },
          [['trait', '性状'], ['method', '育种方法'], ['gene', '基因'], ['qtl', 'QTL'], ['accession', '种质'], ['marker', '标记']].map(function (o) { return h('option', { key: o[0], value: o[0] }, o[1]); })),
        h('input', { className: 'obv2-input', style: { flex: '1 1 220px' }, value: idInput, placeholder: 'id，如 fruit_acidity / MD16G1049000 / technique:grafting-propagation / Alkmene', onChange: function (e) { setIdInput(e.target.value); }, onKeyDown: function (e) { if (e.key === 'Enter') setSeed({ type: type, id: idInput.trim() }); } }),
        h('button', { className: 'obv2-btn primary', onClick: function () { setSeed({ type: type, id: idInput.trim() }); } }, '载入种子'),
        h('span', { className: 'obv2-xs obv2-muted' }, '深度'),
        h('select', { className: 'obv2-input', style: { maxWidth: 80 }, value: depth, onChange: function (e) { setDepth(Number(e.target.value)); } },
          [1, 2, 3].map(function (v) { return h('option', { key: v, value: v }, v); })),
        h('span', { className: 'obv2-xs obv2-muted' }, '节点上限'),
        h('select', { className: 'obv2-input', style: { maxWidth: 90 }, value: budget, onChange: function (e) { setBudget(Number(e.target.value)); } },
          [60, 120, 200, 300].map(function (v) { return h('option', { key: v, value: v }, v); })));

      var legend = h('div', { className: 'obv2-chips', style: { marginBottom: 6 } },
        [['性状', '#8e44ad'], ['基因', '#e4572e'], ['QTL/GWAS', '#2e6fe4'], ['种质', '#27ae60'], ['育种方法', '#e67e22'], ['标记', '#16a085'], ['其他', '#7f8c8d']].map(function (l) {
          return h('span', { key: l[0], className: 'obv2-chip', style: { cursor: 'default' } },
            h('span', { style: { display: 'inline-block', width: 10, height: 10, borderRadius: 5, background: l[1], marginRight: 6 } }), l[0]);
        }),
        h('span', { className: 'obv2-xs obv2-muted', style: { marginLeft: 8 } }, '实线=已断言；虚线=候选/非因果（见 semantic_status）'));

      var summary = h('div', { className: 'obv2-muted obv2-sm', style: { marginBottom: 6 } },
        '种子 ' + (subj ? subj.type + ':' + subj.id : '') + ' · 节点 ' + nodes.length + ' · 边 ' + edges.length +
        (data && data.truncated ? '（已按上限裁剪）' : '') + ' · 谓词: ' + Object.keys(byPred).map(function (k) { return k + '=' + byPred[k]; }).join(', ') + ' ',
        h('button', { className: 'obv2-btn obv2-mini', onClick: function () {
          try { var blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }); var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'kg_' + (subj ? subj.type + '_' + subj.id : 'graph') + '.json'; a.click(); } catch (e) {}
        } }, '导出 JSON'));

      var svg = h('svg', { viewBox: '0 0 ' + W + ' ' + H, width: '100%', style: { background: '#fbfcfe', border: '1px solid #e3e8ef', borderRadius: 8, display: 'block' } },
        h('defs', null,
          h('marker', { id: 'kgArrow', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: 'auto-start-reverse' },
            h('path', { d: 'M0,0 L10,5 L0,10 z', fill: '#9aa7b4' }))),
        edges.map(function (e) {
          var a = pos[e.st + '|' + e.s], b = pos[e.ot + '|' + e.o];
          if (!a || !b) return null;
          var gen = e.semantic_status === 'asserted';
          return h('line', { key: 'e' + e.id, x1: a.x, y1: a.y, x2: b.x, y2: b.y,
            stroke: gen ? '#7fb4a3' : '#e0a86b', strokeWidth: gen ? 1.4 : 1.1, strokeDasharray: gen ? null : '4 3',
            markerEnd: 'url(#kgArrow)', style: { cursor: 'pointer' }, onClick: function () { setSelEdge(e); } },
            h('title', null, e.predicate + '  [' + e.semantic_status + ']  ' + (e.source || '') + (e.source_record_ids ? '  #' + (e.source_record_ids[0] || '') : '')));
        }),
        nodes.map(function (n) {
          var p = pos[n.type + '|' + n.id]; if (!p) return null;
          var r = (n.depth || 0) === 0 ? 13 : 8;
          return h('g', { key: 'n' + n.type + '|' + n.id, style: { cursor: 'pointer' }, onClick: function () { reSeed(n); } },
            h('circle', { cx: p.x, cy: p.y, r: r, fill: colorOf(n.type), stroke: (n.depth || 0) === 0 ? '#1f2d3d' : '#fff', strokeWidth: (n.depth || 0) === 0 ? 2.5 : 1.5, opacity: 0.92 },
              h('title', null, (n.label || n.id) + '  (' + n.type + ')  depth ' + (n.depth || 0))),
            h('text', { x: p.x, y: p.y - r - 3, textAnchor: 'middle', fontSize: (n.depth || 0) === 0 ? 11 : 8.5, fill: '#2a3644', style: { pointerEvents: 'none', fontWeight: (n.depth || 0) === 0 ? 600 : 400 } },
              String(n.label || n.id).slice(0, 18)));
        }));

      var edgeDrawer = selEdge ? h('div', { className: 'obv2-card obv2-sec' },
        h('div', { className: 'obv2-row obv2-spread' },
          h('div', { className: 'obv2-h3' }, '关系证据 · ' + selEdge.predicate),
          h('button', { className: 'obv2-btn obv2-mini', onClick: function () { setSelEdge(null); } }, '✕')),
        h('div', { className: 'obv2-sm' }, h('strong', null, selEdge.s), '  —' + selEdge.predicate + '→  ', h('strong', null, selEdge.o)),
        h('div', { className: 'obv2-xs obv2-muted' }, '语义状态: ' + selEdge.semantic_status + ' · 来源: ' + (selEdge.source || '—') + ' · 版本: ' + (selEdge.source_version || '—') + ' · 证据类型: ' + (selEdge.evidence_type || '—') + ' · 生成: ' + (selEdge.generation_method || '—')),
        selEdge.source_record_ids ? h('div', { className: 'obv2-xs' }, '源记录: ' + selEdge.source_record_ids.join(', ')) : null,
        h('div', { className: 'obv2-muted obv2-xs obv2-sec' }, '边为真实数据关系，semantic_status 明示边界（候选/候选区间重叠/注释非功能 等），不表示因果结论。'),
        h('pre', { className: 'obv2-xs', style: { maxHeight: 220, overflow: 'auto', background: '#f6f8fa', padding: 8, borderRadius: 6 } }, JSON.stringify(selEdge.raw || selEdge, null, 2))) : null;

      return h('div', null, seedBar, legend, summary, svg, edgeDrawer);
    }

    function CenterSearch(props) {
      const [q, setQ] = useState('');
      const [opts, setOpts] = useState(null);
      function find() {
        const qq = q.trim(); if (!qq) return;
        fetch(API + '/resolve?q=' + encodeURIComponent(qq) + '&limit=10').then((r) => r.json()).then((d) => setOpts(d.rows || [])).catch(() => setOpts([]));
      }
      const MAP = { gene: 'gene', qtl: 'qtl', marker: 'marker', accession: 'accession', cultivar: 'accession' };
      return h('div', { style: { flex: '1 1 320px' } },
        h('div', { className: 'obv2-row obv2-gap' },
          h('input', { className: 'obv2-input', value: q, placeholder: '输入基因 / QTL / 标记 / 种质名，回车检索…', onChange: (e) => setQ(e.target.value), onKeyDown: (e) => { if (e.key === 'Enter') find(); } }),
          h('button', { className: 'obv2-btn primary', onClick: find }, '检索')),
        opts ? (opts.length ? h('div', { className: 'obv2-chips', style: { marginTop: 8 } },
          opts.filter((o) => MAP[o.type]).map((o, i) => h('button', { key: i, className: 'obv2-chip', onClick: () => { props.onPick(MAP[o.type], o.id, o.label); setOpts(null); setQ(''); } }, (o.label || o.id) + ' · ' + (ETYPE_ZH[o.type] || o.type)))) : h('div', { className: 'obv2-muted obv2-sm', style: { marginTop: 8 } }, '无实体命中（可解析对象：基因/QTL/标记/种质）。')) : null);
    }

    function DataView(props) {
      const ds = useApi('/datasets', []);
      const as = useApi('/assets', []);
      const meta = props.meta || {};
      const sources = meta.dataSources || [];

      return h('div', null,
        h('div', { className: 'obv2-h2' }, '种质与数据'),
        h('div', { className: 'obv2-muted obv2-sm' }, '统一登记数据源与本地资产；字段标准化但保留原始值与来源。无源数据时如实显示「未接入」，不造示例品种。'),

        h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '数据源接入状态'),
          h('div', { className: 'obv2-cards' }, sources.map((s) => h('div', { key: s.id, className: 'obv2-card obv2-src' },
            h('div', { className: 'obv2-row obv2-spread' },
              h('div', null, h('strong', null, s.name || s.id), ' ', h('span', { className: 'obv2-muted obv2-xs' }, s.priority)),
              h(Badge, { tone: toneForStatus(s.status) }, s.status)),
            h('div', { className: 'obv2-sm obv2-muted obv2-sec' }, s.detail),
            s.present ? h('div', { className: 'obv2-chips' },
              Object.keys(s.present).map((k) => h(Chip, { key: k }, k + ': ' + (s.present[k] ? '✓' : '—')))) : null,
            s.files && s.files.length ? h('div', { className: 'obv2-muted obv2-xs obv2-sec' }, s.files.slice(0, 4).map((f) => f.name + ' (' + fmtB(f.bytes) + ')').join(' · ') + (s.files.length > 4 ? ' …共 ' + s.files.length + ' 文件' : '')) : null,
          )))),

        as.loading ? Spinner() : as.error ? ErrBox({ error: as.error }) : h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '本地原始资产（raw/ · ' + (as.data.rawTree || []).length + ' 组）'),
          h('div', { className: 'obv2-cards' }, (as.data.rawTree || []).map((g) => h('div', { key: g.group, className: 'obv2-card' },
            h('div', { className: 'obv2-row obv2-spread' }, h('strong', null, g.group), h('span', { className: 'obv2-muted obv2-sm' }, fmtB(g.bytes) + ' · ' + g.files.length + ' 文件')),
            h('div', { className: 'obv2-table' }, g.files.slice(0, 10).map((f) => h('div', { key: f.name, className: 'obv2-trow' },
              h('span', { className: 'obv2-ellipsis' }, f.name), h('span', { className: 'obv2-muted' }, fmtB(f.bytes))))),
            g.files.length > 10 ? h('div', { className: 'obv2-muted obv2-xs' }, '…共 ' + g.files.length + ' 文件') : null,
          ))),
          h('div', { className: 'obv2-note obv2-sm' }, 'GDR：GDDH13 注释 + 480K SNP + marker 全表 + QTL/GWAS + 种质表；Genesys：各属 passport 表。均为本地只读快照，含来源/版本/许可登记（MANIFEST）。'),

          h('div', { className: 'obv2-h3 obv2-sec' }, '本体资产（mapping / index）'),
          h('div', { className: 'obv2-sm obv2-muted' },
            'mapping: ' + (as.data.mapping || []).length + ' 文件（PO/TO 全量 + 5 套 CO + PECO）· index: ' + (as.data.index || []).length + ' 文件（ontology_index.json ' + fmtB(((as.data.index || []).find((f) => /ontology_index/.test(f.name)) || {}).bytes || 0) + '）'),
          h('div', { className: 'obv2-chips' }, (as.data.mapping || []).slice(0, 12).map((f) => h(Chip, { key: f.name }, f.name + ' · ' + fmtB(f.bytes))))),

        ds.loading ? Spinner() : ds.error ? ErrBox({ error: ds.error }) : h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '知识包数据集（datasets.yaml）'),
          h('div', { className: 'obv2-cards' }, (ds.data.items || []).map((d) => h('button', { key: d.id, className: 'obv2-card obv2-dcard', onClick: () => props.openDrawer('数据集 · ' + (d.title || d.id), h(DatasetDetail, { dataset: d })) },
            h('div', { className: 'obv2-row obv2-spread' },
              h('strong', { className: 'obv2-ellipsis' }, d.title || d.id),
              d.action_level ? h(Badge, { tone: toneForStatus(d.action_level) }, d.action_level) : null),
            h('div', { className: 'obv2-muted obv2-xs' }, h('code', null, d.id), d.kind ? ' · ' + d.kind : '', d.access ? ' · ' + d.access : '')))),
          ((ds.data.gaps || []).length ? h('div', { className: 'obv2-sec' },
            h('div', { className: 'obv2-h3' }, '已知数据缺口（data/gaps）'),
            h('div', { className: 'obv2-sm' }, (ds.data.gaps || []).slice(0, 8).map((g, i) => h('div', { key: i, className: 'obv2-gaprow' }, h('code', null, g.id), ' — ', g.reason)))) : null)),
      );
    }

    function EvidenceView(props) {
      const [q, setQ] = useState('');
      const [query, setQuery] = useState('');
      const ev = useApi('/evidence' + (query ? '?q=' + encodeURIComponent(query) : ''), [query]);
      const papers = useApi('/papers', []);

      return h('div', null,
        h('div', { className: 'obv2-h2' }, '文献与证据'),
        h('div', { className: 'obv2-muted obv2-sm' }, '发现 ≠ 证据；正文获取经宿主 ont_read_paper（locator + quote + sha256），本面板只做浏览与定位入口，不直接抓取，保证同源与许可边界。'),

        h('div', { className: 'obv2-row obv2-gap obv2-sec' },
          h('input', { className: 'obv2-input', placeholder: '按来源 id / 标题过滤证据登记…', value: q, onChange: (e) => setQ(e.target.value), onKeyDown: (e) => { if (e.key === 'Enter') setQuery(q.trim()); } }),
          h('button', { className: 'obv2-btn', onClick: () => setQuery(q.trim()) }, '过滤')),

        h('div', { className: 'obv2-chips obv2-sec' },
          h(Chip, null, h(Badge, { tone: 'ok' }, 'A'), ' 教材/专著（版本+章节+页码）'),
          h(Chip, null, h(Badge, { tone: 'ok' }, 'B'), ' 数据库/同行评议'),
          h(Chip, null, h(Badge, { tone: 'warn' }, 'C'), ' 课程录课/讲义'),
          h(Chip, null, h(Badge, { tone: 'idle' }, 'P'), ' 项目冻结契约'),
          h(Chip, null, h(Badge, { tone: 'err' }, 'D'), ' 占位/推断（不可发布）')),

        ev.loading ? Spinner() : ev.error ? ErrBox({ error: ev.error }) : h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '证据来源登记（evidence/sources）· ' + (ev.data.total || 0) + ' 条' + (query ? '（过滤后 ' + ev.data.filtered + '）' : '')),
          h('div', { className: 'obv2-cards' }, (ev.data.items || []).map((s) => h('button', { key: s.id, className: 'obv2-card obv2-dcard', onClick: () => props.openDrawer('来源 · ' + (s.title_zh || s.id), h(SourceDetail, { source: s })) },
            h('div', { className: 'obv2-row obv2-spread' },
              h('strong', { className: 'obv2-ellipsis' }, s.title_zh || s.id),
              h('span', null, h(Badge, { tone: toneForStatus(s.grade) }, s.grade || '?'), ' ', h(Badge, { tone: toneForStatus(s.status) }, s.status || '?'))),
            h('div', { className: 'obv2-muted obv2-xs' }, h('code', null, s.id), s.type ? ' · ' + s.type : '', s.year ? ' · ' + s.year : '')))),
        ),

        papers.loading ? Spinner() : papers.error ? ErrBox({ error: papers.error }) : h('div', { className: 'obv2-sec' },
          h('div', { className: 'obv2-h3' }, '用户授权文献（papers/user-materials）'),
          h('div', { className: 'obv2-sm obv2-muted' }, papers.data.note),
          h('div', { className: 'obv2-cards' }, (papers.data.groups || []).map((g) => h('div', { key: g.kind, className: 'obv2-card' },
            h('div', { className: 'obv2-row obv2-spread' }, h('strong', null, g.kind), h('span', { className: 'obv2-muted' }, (g.files || []).length + ' 文件')),
            h('div', { className: 'obv2-scroll obv2-maxh' }, (g.files || []).slice(0, 40).map((f) => h('div', { key: f.name, className: 'obv2-row obv2-spread obv2-xs' }, h('span', { className: 'obv2-ellipsis' }, f.name), h('span', { className: 'obv2-muted' }, fmtB(f.bytes))))))))),

        h('div', { className: 'obv2-note obv2-sm obv2-sec' },
          'P0 文献管线：Europe PMC + NCBI + Crossref + 本地授权文献；获取状态机 DISCOVERED→…→CLAIM_ASSESSED。',
          'HTTP 200 / 字符串命中 / 搜索结果都不等于正文；登录页/验证码/错误消息一律拒绝为正文。实时检索与取正文请在主对话让宿主智能体调用 ont_search_papers / ont_read_paper。'),
      );
    }

    // ---------------------------------------------------------------------
    // shell
    // ---------------------------------------------------------------------
    // Batch 4C1 isolated client candidate. No private evidence, DB, export, or Agent bridge.
    const P7B4C = Object.freeze({"actions":[{"conditions":[{"id":"assembly_compatibility","state":"UNKNOWN"},{"id":"marker_utility","state":"UNKNOWN"},{"id":"material_identity","state":"UNKNOWN"},{"id":"phenotype_comparability","state":"UNKNOWN"},{"id":"target_population","state":"UNKNOWN"}],"id":"assess_backcross_applicability","judgment":"UNKNOWN","unresolved":5},{"conditions":[{"id":"genetic_evidence","state":"UNKNOWN"},{"id":"material_identity","state":"UNKNOWN"},{"id":"phenotype_comparability","state":"UNKNOWN"},{"id":"trait_definition","state":"UNKNOWN"}],"id":"assess_breeding_evidence","judgment":"UNKNOWN","unresolved":4},{"conditions":[{"id":"material_identity","state":"UNKNOWN"},{"id":"phenotype_comparability","state":"UNKNOWN"},{"id":"target_population","state":"UNKNOWN"}],"id":"assess_material_suitability","judgment":"UNKNOWN","unresolved":3},{"conditions":[{"id":"research_lead_gate","state":"UNKNOWN"}],"id":"assess_research_lead","judgment":"UNKNOWN","unresolved":1},{"conditions":[{"id":"phenotype_comparability","state":"UNKNOWN"}],"id":"compare_measurements","judgment":"UNKNOWN","unresolved":1},{"conditions":[{"id":"estimator_semantics","state":"UNKNOWN"},{"id":"phenotype_comparability","state":"UNKNOWN"},{"id":"study_scope","state":"UNKNOWN"},{"id":"trait_definition","state":"UNKNOWN"},{"id":"unit_status","state":"UNKNOWN"}],"id":"compare_study_materials","judgment":"UNKNOWN","unresolved":5},{"conditions":[{"id":"marker_utility","state":"UNKNOWN"},{"id":"target_population","state":"UNKNOWN"}],"id":"evaluate_marker_utility","judgment":"UNKNOWN","unresolved":2},{"conditions":[{"id":"material_identity","state":"UNKNOWN"},{"id":"pedigree_scope","state":"UNKNOWN"}],"id":"inspect_material_pedigree","judgment":"UNKNOWN","unresolved":2},{"conditions":[{"id":"material_identity","state":"UNKNOWN"}],"id":"investigate_identity","judgment":"UNKNOWN","unresolved":1},{"conditions":[{"id":"assembly_compatibility","state":"UNKNOWN"}],"id":"locate_candidates","judgment":"UNKNOWN","unresolved":1},{"conditions":[{"id":"identity_scope","state":"SUPPORTED"},{"id":"study_scope","state":"SUPPORTED"}],"id":"resolve_study_material","judgment":"SUPPORTED","unresolved":0},{"conditions":[{"id":"source_scope","state":"UNKNOWN"},{"id":"target_population","state":"UNKNOWN"},{"id":"trait_definition","state":"UNKNOWN"}],"id":"retrieve_trait_estimates","judgment":"UNKNOWN","unresolved":3},{"conditions":[{"id":"phenotype_comparability","state":"UNKNOWN"},{"id":"target_population","state":"UNKNOWN"}],"id":"retrieve_trait_records","judgment":"UNKNOWN","unresolved":2},{"conditions":[{"id":"estimator_semantics","state":"UNKNOWN"},{"id":"target_population","state":"UNKNOWN"},{"id":"trait_definition","state":"UNKNOWN"},{"id":"unit_status","state":"UNKNOWN"}],"id":"summarize_trait_distribution","judgment":"UNKNOWN","unresolved":4}],"external_model_transfer":"BLOCKED","graph_sha256":"1d6689da3947e10ee474b34e6ba8eb184c6a5acfb6d9118a572ebe4a5edd9d14","live_execution":false,"private_overlay_mounted":false,"procedures":[{"id":"proc:hybridization","states":{"EXCLUDED":1,"REVIEW_FRONTIER":1,"UNRESOLVED":2,"WAITING_ON_DEPENDENCIES":5},"steps":9},{"id":"proc:hybridization-backcross","states":{"EXCLUDED":1,"REVIEW_FRONTIER":1,"UNRESOLVED":1,"WAITING_ON_DEPENDENCIES":5},"steps":8},{"id":"proc:seedling-selection","states":{"EXCLUDED":1,"REVIEW_FRONTIER":1,"UNRESOLVED":2,"WAITING_ON_DEPENDENCIES":2},"steps":6}],"public_release":"BLOCKED","routes":[{"annotation_children_occurrences":6,"bounded_source_requirements":0,"checks":3,"context_review_required":19,"id":"acid","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":2,"requirements":9,"supported":25,"title":"\u82f9\u679c\u9178\u5ea6\uff1a\u9057\u4f20\u57fa\u7840\u4e0eMa1\u526a\u63a5","unknown":19},{"annotation_children_occurrences":13,"bounded_source_requirements":0,"checks":3,"context_review_required":34,"id":"firm","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":2,"requirements":7,"supported":47,"title":"\u82f9\u679c\u786c\u5ea6\uff1aPG1\u4e0e\u679c\u5b9e\u8f6f\u5316","unknown":34},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":10,"id":"sugar","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":6,"supported":10,"title":"\u82f9\u679c\u7cd6\uff1a\u5c71\u68a8\u9187\u8fd0\u8f93\u4e0e\u4ee3\u8c22","unknown":10},{"annotation_children_occurrences":13,"bounded_source_requirements":0,"checks":3,"context_review_required":16,"id":"color","judgment":"UNKNOWN","nonunique_annotations":1,"passport_supported":0,"position_supported":1,"requirements":9,"supported":29,"title":"\u679c\u76ae\u7740\u8272\uff1a\u82f9\u679c\u4e0e\u674e\u72ec\u7acb\u8bc1\u636e","unknown":17},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":1,"id":"nutrition","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":7,"supported":1,"title":"\u82f9\u679c\u8425\u517b\u5904\u7406\u4e0e\u54c1\u8d28","unknown":1},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":10,"id":"aroma","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":5,"supported":10,"title":"\u6843\u9999\u6c14\uff1aPpAAT1\u4e0e\u03b3-\u7678\u5185\u916f","unknown":10},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":0,"id":"pear","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":7,"supported":0,"title":"\u68a8\u77f3\u7ec6\u80de\uff1a\u6728\u8d28\u5316\u8c03\u63a7","unknown":0},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":0,"id":"scab","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":8,"supported":0,"title":"\u82f9\u679c\u9ed1\u661f\u75c5\uff1a\u6297\u6027\u6765\u6e90\u4e0e\u529f\u80fd","unknown":0},{"annotation_children_occurrences":9,"bounded_source_requirements":0,"checks":3,"context_review_required":17,"id":"fire","judgment":"UNKNOWN","nonunique_annotations":1,"passport_supported":0,"position_supported":1,"requirements":8,"supported":26,"title":"\u82f9\u679c\u706b\u75ab\u75c5\uff1a\u6297\u6027\u57fa\u56e0\u4e0e\u6750\u6599","unknown":18},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":5,"id":"cold","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":7,"supported":5,"title":"\u82f9\u679c\u4f4e\u6e29\u4e0e\u5e72\u65f1\uff1a\u751f\u7406\u54cd\u5e94","unknown":5},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":15,"id":"dormancy","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":7,"supported":15,"title":"\u6843\u9700\u51b7\u91cf\uff1aPpDAM6\u539f\u751f\u4e0e\u5f02\u6e90\u5b9e\u9a8c","unknown":15},{"annotation_children_occurrences":12,"bounded_source_requirements":0,"checks":3,"context_review_required":11,"id":"root","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":2,"requirements":8,"supported":23,"title":"\u82f9\u679c\u7827\u6728\u77ee\u5316\uff1a\u7fa4\u4f53\u4e0e\u5206\u5b50\u7814\u7a76","unknown":11},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":10,"id":"crack","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":7,"supported":10,"title":"\u88c2\u679c\uff1a\u6c34\u5206\u8fc7\u7a0b\u4e0e\u5904\u7406","unknown":10},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":21,"id":"fertility","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":7,"supported":21,"title":"\u81ea\u4ea4\u4e0d\u4eb2\u548c\uff1a\u82b1\u7c89\u4e0e\u5206\u5b50\u7814\u7a76","unknown":21},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":0,"id":"seedless","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":0,"requirements":6,"supported":0,"title":"\u8461\u8404\u65e0\u7c7d\u6027\u9057\u4f20\u7814\u7a76","unknown":0},{"annotation_children_occurrences":7,"bounded_source_requirements":0,"checks":3,"context_review_required":18,"id":"size","judgment":"UNKNOWN","nonunique_annotations":6,"passport_supported":0,"position_supported":2,"requirements":7,"supported":25,"title":"\u82f9\u679c\u679c\u5f62\uff1aREFPOP\u9057\u4f20\u5b9a\u4f4d","unknown":24},{"annotation_children_occurrences":0,"bounded_source_requirements":1,"checks":3,"context_review_required":10,"id":"chandler","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":2,"position_supported":0,"requirements":4,"supported":11,"title":"\u8349\u8393Chandler\uff1a\u6742\u4ea4\u80b2\u6210\u4e0e\u5b9e\u6d4b\u6027\u72b6","unknown":10},{"annotation_children_occurrences":0,"bounded_source_requirements":0,"checks":3,"context_review_required":0,"id":"peachdata","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":2,"position_supported":0,"requirements":7,"supported":1,"title":"\u6843Red Haven\uff1a\u79cd\u8d28\u4e0e\u54c1\u8d28\u89c2\u6d4b","unknown":0},{"annotation_children_occurrences":1,"bounded_source_requirements":0,"checks":3,"context_review_required":13,"id":"mab","judgment":"UNKNOWN","nonunique_annotations":0,"passport_supported":0,"position_supported":1,"requirements":7,"supported":14,"title":"\u771f\u5b9e\u80b2\u79cd\u5e94\u7528\uff1a\u82f9\u679c\u4e0e\u6843\u6807\u8bb0\u8f85\u52a9\u80b2\u79cd\u8bd5\u70b9","unknown":13}],"schema":"p7b4c-aggregate-preview-v1","scientific_acceptance":0,"summary_sha256":"c6dcd20f2510271682ffb361cc99c84bb831306ad67a2eee7f36c7af8b8694c2","totals":{"bounded_source_requirements":1,"checks":57,"context_review_required":210,"nonunique_annotations":8,"position_supported":11,"requirements":133,"supported":273,"unknown":218}});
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
      return h('div',{id:'p7b4c-preview'},h('h2',null,'历史科研审计 · Batch 4C1 固定报告'),h('div',{className:'obv2-note'},'已验收 Batch 4B 固定快照，不是实时查询。科学接受度 0；未挂载私有叠加图；禁止模型传输与发布。摘要 SHA256：'+P7B4C.summary_sha256),
        h('div',{style:{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(110px,1fr))',gap:8}},metric('关系复验',t.supported+t.unknown),metric('限定支持',t.supported),metric('语境待审',t.context_review_required),metric('非唯一注释',t.nonunique_annotations),metric('位置任务',t.position_supported)),
        h('div',{className:'obv2-segrow',style:{margin:'12px 0',flexWrap:'wrap'}},btn('路径证据',()=>setTab('route'),tab==='route'),btn('Action 状态',()=>setTab('actions'),tab==='actions'),btn('Procedure 前沿',()=>setTab('procs'),tab==='procs')),
        block(tab==='route'?'限定证据与实际缺口':tab==='actions'?'Action 独立执行记录':'Procedure 审核计划',tab==='route'?routeBody:tab==='actions'?actions:procs),
        h('div',{className:'obv2-card',style:{padding:8,marginTop:12}},h('div',{style:{display:'flex',gap:8,flexWrap:'wrap',marginBottom:8}},btn('原育种机制知识网络',()=>changeKind('graph'),kind==='graph'),btn('原知识分类树',()=>changeKind('tree'),kind==='tree')),
          h('iframe',{key:kind+':'+frameKey,ref:iframe,onLoad:ready,src:API+(kind==='graph'?'/breeding_ui':'/network_ui'),title:'原7R历史知识视图',sandbox:'allow-scripts allow-same-origin',style:{width:'100%',height:'76vh',border:0,background:'#fff',display:'block'}})));
    }

    function RefpopObjectGraph({graph}) {
      const [focus,setFocus]=useState(null);
      if(!graph)return null;
      const mid=graph.nodes.find(x=>x.type==='StudyMaterialSourceLabel');
      const scopes=graph.nodes.filter(x=>x.type==='ObservationScope');
      const other=graph.nodes.filter(x=>x.type!=='ObservationScope'&&x!==mid);
      const pos={};if(mid)pos[mid.id]=[310,55];const nodes=[...other,...scopes];nodes.forEach((n,i)=>pos[n.id]=[100+205*(i%3),150+85*Math.floor(i/3)]);
      const height=Math.max(235,205+85*Math.floor((nodes.length-1)/3));
      return h('div',{className:'obv2-sec'},h('h3',null,'实时科研对象关系网络'),h('p',{className:'obv2-sm'},'按实际材料、观测范围、FAM 及所选 BIM/BED 记录投影。选择节点查看证据；不是历史事实图的替换。'),
        h('svg',{viewBox:'0 0 620 '+height,role:'img',style:{width:'100%',maxHeight:720}},
          ...graph.links.map((e,i)=>pos[e.source]&&pos[e.target]?h('line',{key:'l'+i,x1:pos[e.source][0],y1:pos[e.source][1],x2:pos[e.target][0],y2:pos[e.target][1],stroke:'currentColor',opacity:0.35}):null),
          ...graph.nodes.map(n=>{const xy=pos[n.id];return xy?h('g',{key:n.id,onClick:()=>setFocus(n.id),style:{cursor:'pointer'}},h('rect',{x:xy[0]-92,y:xy[1]-19,width:184,height:38,rx:7,fill:focus===n.id?'#307968':'#374151',stroke:'#8899a8'}),h('text',{x:xy[0],y:xy[1]+4,fill:'#fff',textAnchor:'middle',fontSize:11},n.label.slice(0,30))):null;})),
        h('div',{className:'obv2-sm'},graph.nodes.length+' 个实际对象 / '+graph.links.length+' 条有来源的关系'),
        h('div',{className:'obv2-row',style:{flexWrap:'wrap'}},graph.nodes.map(n=>h('button',{key:n.id,className:'obv2-btn',onClick:()=>setFocus(n.id)},n.label))),
        focus?h('pre',{className:'obv2-pre',style:{whiteSpace:'pre-wrap'}},JSON.stringify({node:graph.nodes.find(n=>n.id===focus),relations:graph.links.filter(e=>e.source===focus||e.target===focus)},null,2)):null,
        h('details',null,h('summary',null,'全部关系及证据定位'),h('pre',{className:'obv2-pre',style:{whiteSpace:'pre-wrap'}},JSON.stringify(graph.links,null,2))));
    }
    function DataCompleteView(props) {
      const [info,setInfo]=useState(null),[sel,setSel]=useState('0'),[threshold,setThreshold]=useState(''),[direction,setDirection]=useState('at_least'),[minTrees,setMinTrees]=useState('2');
      const [result,setResult]=useState(null),[used,setUsed]=useState(null),[selected,setSelected]=useState(null),[err,setErr]=useState(null),[busy,setBusy]=useState(false);
      const [markerId,setMarkerId]=useState(''),[markerResult,setMarkerResult]=useState(null),[history,setHistory]=useState(null);
      const serial=useRef(0);
      async function request(body){const n=++serial.current;setBusy(true);setErr(null);try{const r=await fetch(API+'/data_complete',{method:'POST',headers:{'Content-Type':'application/json','X-OntBreeding-Local-Task':'v1','X-OntBreeding-Data-Complete':'v1'},body:JSON.stringify(body),cache:'no-store'});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'HTTP '+r.status);return n===serial.current?d:null;}catch(e){if(n===serial.current)setErr(String(e.message||e));return null;}finally{if(n===serial.current)setBusy(false);}}
      async function refresh(){setResult(null);setSelected(null);setUsed(null);setMarkerResult(null);setHistory(null);const d=await request({op:'status'});setInfo(d);setSel('0');}
      useEffect(()=>{refresh();return()=>{serial.current++;};},[]);
      useEffect(()=>{if(!info||!props.plan)return;const p=props.plan;const i=info.scopes.findIndex(x=>x.year===p.year&&x.country===p.country&&x.management===p.management);if(i<0){setErr('模型拟议范围没有可执行 SSC 数据，须人工选择真实范围。');}else{setSel(String(i));setDirection(p.direction);setThreshold(String(p.threshold));setMinTrees(String(p.min_trees));setMarkerId(p.marker_id||'');}props.onPlanConsumed?.();},[info,props.plan]);
      async function execute(offset=0,prior=null){const scope=info?.scopes?.[Number(sel)];if(!prior&&(!scope||threshold.trim()===''||!Number.isFinite(Number(threshold))||!Number.isInteger(Number(minTrees)))){setErr('请选择真实范围，并输入有限阈值及整数最少观测树数。');return;}
        const input=prior||{op:'screen',year:scope.year,country:scope.country,management:scope.management,direction,threshold:Number(threshold),min_trees:Number(minTrees)};
        setSelected(null);setResult(null);setMarkerResult(null);setHistory(null);const d=await request({...input,offset,limit:25});if(d){setResult(d);setUsed(input);}}
      async function runMarker(offset=0,prior=null){if(!used){setErr('先执行实际 SSC 筛选。');return;}const id=prior||markerId.trim();if(!/^AX-[0-9]{1,30}$/.test(id)){setErr('请输入精确 AX 标记标识。');return;}setMarkerResult(null);setHistory(null);const d=await request({...used,op:'marker',marker_id:id,offset,limit:25});if(d)setMarkerResult(d);}
      async function runMaterial(label){const id=markerId.trim();if(id&&!/^AX-[0-9]{1,30}$/.test(id)){setErr('请输入精确 AX 标记或留空。');return;}setHistory(null);const d=await request({op:'material',source_label:label,marker_id:id||null});if(d)setHistory(d);}
      const btn=(label,fn,disabled=false)=>h('button',{className:'obv2-btn',onClick:fn,disabled},label);
      const lbl=(label,child)=>h('label',{style:{display:'block',margin:'8px 0'}},h('div',{className:'obv2-sm'},label),child);
      return h('div',null,h('section',{className:'obv2-card'},h('h2',{className:'obv2-h2'},'默认真实科研 · 苹果 REFPOP 科学对象与操作'),h('p',{className:'obv2-note'},'公开真实树年观测、气象、土壤与插补基因型。与原科研引擎共享规则状态；源标识仅在同一数据集连接，不推断亲本适宜性或遗传效应。结果仅本地显示。'),btn('重新检查已安装数据',refresh,busy),busy?Spinner():null,err?h('div',{className:'obv2-err'},err):null,
      !info?h('p',null,'若数据未初始化，请重新执行安装器的默认模式（不使用 -SkipData）。失败不会生成模拟数据。'):h('div',null,
       h('p',null,'数据状态：'+info.status+' · '+info.rows+' 条实际树年记录 · '+info.pack_version),h('a',{href:'https://doi.org/'+info.doi,target:'_blank',rel:'noopener noreferrer'},info.source),h('p',{className:'obv2-xs'},'许可：'+info.license+' · 原始SHA256：'+info.source_sha256),
       info.genotype?h('p',null,'实际基因型：'+info.genotype.samples+' 样本 / '+info.genotype.markers+' 标记；表型源标识精确匹配 '+info.genotype.source_identity.exact_source_label_matches+' / '+info.source_genotypes):null,
       lbl('选择研究范围（实际数据）',h('select',{className:'obv2-input',value:sel,onChange:e=>{setSel(e.target.value);setResult(null);setSelected(null);setMarkerResult(null);setHistory(null);setUsed(null);}},info.scopes.map((x,i)=>h('option',{key:i,value:String(i)},x.country+' · '+x.year+' · '+x.management+' · SSC观测树 '+x.ssc_observed)))),
       lbl('筛选方向',h('select',{className:'obv2-input',value:direction,onChange:e=>setDirection(e.target.value)},h('option',{value:'at_least'},'平均SSC ≥ 阈值'),h('option',{value:'at_most'},'平均SSC ≤ 阈值'))),
       lbl('用户设定阈值（°Brix，非推荐育种标准）',h('input',{className:'obv2-input',type:'number',step:'any',min:0,max:100,value:threshold,onChange:e=>setThreshold(e.target.value)})),
       lbl('最少有效观测树数/源基因型',h('input',{className:'obv2-input',type:'number',min:1,max:20,step:1,value:minTrees,onChange:e=>setMinTrees(e.target.value)})),btn('执行真实筛选与酸度描述',()=>execute(),busy))),
      result?h('section',{className:'obv2-card obv2-sec'},h('h3',null,'实际计算结果 · '+result.total_candidates+' 个源标识候选'),h('p',null,JSON.stringify(result.scope)+' · 阈值 '+result.direction+' '+result.threshold_brix+' °Brix；合格源标识 '+result.eligible_genotypes+' / '+result.source_genotypes),h('p',null,'排除：有效观测树不足 '+result.excluded.insufficient_observed_trees+'；阈值不符 '+result.excluded.threshold_not_met),h('p',{className:'obv2-sm'},result.method),result.trait_concepts?h('details',null,h('summary',null,'原本体性状与来源映射'),h('pre',{className:'obv2-pre'},JSON.stringify(result.trait_concepts,null,2))):null,h('p',{className:'obv2-note'},'本次候选源标识与 FAM 精确匹配 '+(result.genotype_coverage?.exact_source_label_matches??'未知')+'；跨来源材料身份、亲本适宜性、标记效用和遗传因果均 UNKNOWN。'),
        h('table',{style:{width:'100%',textAlign:'left'}},h('thead',null,h('tr',null,...['源基因型标识','SSC均值 °Brix','有效树数','配对酸度 g/L','配对硬度（原始单位待核）','FAM 连接','证据'].map(t=>h('th',{key:t},t)))),h('tbody',null,result.candidates.map(c=>h('tr',{key:c.genotype_source_id},h('td',null,c.genotype_source_id),h('td',null,c.ssc_mean_brix.toFixed(3)),h('td',null,c.n_ssc_trees+' / '+c.n_scope_trees),h('td',null,c.acidity_mean_g_l_paired===null?'缺失':c.acidity_mean_g_l_paired.toFixed(3)+' (n='+c.n_paired_acidity+')'),h('td',null,c.firmness_mean_source_units_paired==null?'缺失':c.firmness_mean_source_units_paired.toFixed(3)+' (n='+c.n_paired_firmness+')'),h('td',null,c.genotype_link?.status||'UNKNOWN'),h('td',null,btn('查看真实观测',()=>setSelected(c)),btn('科研对象关系',()=>runMaterial(c.genotype_source_id),busy)))))),
        btn('上一页',()=>execute(Math.max(0,result.offset-25),used),busy||result.offset===0),btn('下一页',()=>execute(result.offset+25,used),busy||result.offset+25>=result.total_candidates),
        selected?h('div',{className:'obv2-card obv2-sec'},h('h3',null,'源标识 '+selected.genotype_source_id+' → 实际树年观测 → SSC / 酸度'),h('p',null,'证据关系：同一来源记录标识对应的实际观测，非 sameAs、非基因因果。'),selected.observations.map(o=>h('p',{key:o.source_row,className:'obv2-sm'},'源表行 '+o.source_row+' · 树位 '+o.orchard_row+'/'+o.position+' · SSC '+o.ssc_brix+' °Brix · 酸度 '+(o.acidity_g_l??'缺失')))):null,
        h('div',{className:'obv2-card obv2-sec'},h('h3',null,'调查真实候选材料的遗传标记'),h('p',{className:'obv2-sm'},'按刚执行的范围和阈值读取实际插补基因型；组均值仅为选择后的描述，不做关联检验。'),lbl('精确 AX 标记 ID',h('input',{className:'obv2-input',value:markerId,onChange:e=>{setMarkerId(e.target.value);setMarkerResult(null);setHistory(null);}})),info.genotype?.marker_examples?h('select',{className:'obv2-input',value:'',onChange:e=>{setMarkerId(e.target.value);setMarkerResult(null);setHistory(null);}},h('option',{value:''},'从各染色体真实标记示例选择'),...info.genotype.marker_examples.map(m=>h('option',{key:m.marker_id,value:m.marker_id},m.marker_id+' · Chr'+m.chromosome+' '+m.bp))):null,btn('读取候选基因型与分组统计',()=>runMarker(),busy),markerResult?h('div',null,h('p',null,markerResult.marker.marker_id+' · Chr'+markerResult.marker.chromosome+' · '+markerResult.marker.bp+' · BIM A1/A2 '+markerResult.marker.a1+'/'+markerResult.marker.a2+'；参考组装未核定'),h('pre',{className:'obv2-pre'},JSON.stringify(markerResult.genotype_groups,null,2)),h('table',{style:{width:'100%'}},h('thead',null,h('tr',null,...['源材料','实际插补调用','A1拷贝数','来源证据'].map(t=>h('th',{key:t},t)))),h('tbody',null,markerResult.calls.map(c=>h('tr',{key:c.source_label},h('td',null,c.source_label),h('td',null,c.call||c.status),h('td',null,c.a1_copy_count??'缺失'),h('td',null,btn('材料观测与关系',()=>runMaterial(c.source_label),busy)))))),btn('上一页标记结果',()=>runMarker(Math.max(0,markerResult.offset-25),markerResult.marker.marker_id),busy||markerResult.offset===0),btn('下一页标记结果',()=>runMarker(markerResult.offset+25,markerResult.marker.marker_id),busy||markerResult.offset+25>=markerResult.total_candidates),h('details',null,h('summary',null,'标记结果回执'),h('pre',{className:'obv2-pre'},JSON.stringify({source_sha256:markerResult.source_sha256,genotype_source_sha256:markerResult.genotype_source_sha256,result_sha256:markerResult.result_sha256,conditions:markerResult.conditions},null,2)))):null),
        history?h('div',{className:'obv2-card obv2-sec'},h('h3',null,'源材料 '+history.source_label+' · 分层真实观测历史'),h('p',null,history.method),h('table',{style:{width:'100%'}},h('thead',null,h('tr',null,...['地点','年份','管理','有效SSC','均值'].map(t=>h('th',{key:t},t)))),h('tbody',null,history.scopes.map((r,i)=>h('tr',{key:i},h('td',null,r.country),h('td',null,r.year),h('td',null,r.management),h('td',null,r.n_ssc),h('td',null,r.ssc_mean_brix??'缺失'))))),history.marker_call?h('pre',{className:'obv2-pre'},JSON.stringify(history.marker_call,null,2)):null,h(RefpopObjectGraph,{key:history.result_sha256,graph:history.object_graph}),h('details',null,h('summary',null,'材料原始观测及复现回执'),h('pre',{className:'obv2-pre'},JSON.stringify({observations:history.observations,result_sha256:history.result_sha256,genotype_source_sha256:history.genotype_source_sha256},null,2)))):null,
        result.environment_context?h('details',null,h('summary',null,'真实地点环境资料（描述性，非因果）'),h('pre',{style:{whiteSpace:'pre-wrap'}},JSON.stringify(result.environment_context,null,2))):null,h('details',null,h('summary',null,'复现回执与来源'),h('pre',{style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}},JSON.stringify({input:used,source:result.source,source_sha256:result.source_sha256,database_sha256:result.database_sha256,algorithm_version:result.algorithm_version,result_sha256:result.result_sha256,rule_states:result.rule_states},null,2)))):null);
    }

    function PersistentAssetStatus() {
      const [state,setState]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(null);
      async function check(){setBusy(true);setError(null);try{const r=await fetch(API+'/psas_status',{method:'POST',headers:{'Content-Type':'application/json','X-OntBreeding-Local-Task':'v1','X-OntBreeding-PSAS':'v1'},body:JSON.stringify({op:'status'}),cache:'no-store'});const d=await r.json();if(!r.ok||!d.ok)throw Error('无法核验资产，请查看本地诊断。');setState(d.result);}catch(e){setError(String(e.message||e));}finally{setBusy(false);}}
      const names={VERIFIED_INSTALLED_PREVIOUS_TASK_RECEIPT:'已安装并有科研验收记录',VERIFIED_LOCAL_WORKSPACE:'已选择并核验',VERIFIED_LOCAL_GRAPH:'已选择并核验',NOT_RECORDED:'未登记',NOT_SELECTED:'未选择',BLOCKED_RECHECK_REQUIRED:'需要重新核验'};
      return h('div',{className:'obv2-card obv2-sec'},h('h3',null,'科研资源仓库'),h('p',{className:'obv2-sm'},'资源与软件独立保存。选择状态不代表当前宿主已加载。'),h('button',{className:'obv2-btn',onClick:check,disabled:busy},busy?'正在核验…':'核验已保存资源'),error?h('p',{className:'obv2-err'},error):null,state?h('div',null,...[['默认科研数据','default'],['历史数据库','history'],['完整知识图谱','graph']].map(([title,key])=>h('p',{key},title+'：'+(names[state[key]?.status]||'尚未初始化'))),h('details',null,h('summary',null,'资源诊断'),h('pre',{className:'obv2-pre'},JSON.stringify(state,null,2)))):null);
    }

    function FullAssetView() {
      const [info,setInfo]=useState(null),[result,setResult]=useState(null),[err,setErr]=useState(null),[busy,setBusy]=useState(false),[op,setOp]=useState('qtl'),[id,setId]=useState(''),[kind,setKind]=useState('cds'),[start,setStart]=useState(''),[end,setEnd]=useState(''),[query,setQuery]=useState('');
      const serial=useRef(0);
      async function request(body){const n=++serial.current;setBusy(true);setErr(null);try{const r=await fetch(API+'/full_asset',{method:'POST',headers:{'Content-Type':'application/json','X-OntBreeding-Local-Task':'v1','X-OntBreeding-Full-Asset':'v1'},body:JSON.stringify(body),cache:'no-store'});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'HTTP '+r.status);return n===serial.current?d.result:null;}catch(e){if(n===serial.current)setErr(String(e.message||e));return null;}finally{if(n===serial.current)setBusy(false);}}
      async function refresh(){setResult(null);const d=await request({op:'status'});setInfo(d);if(d?.allowed_operations?.length)setOp(d.allowed_operations[0]);}
      useEffect(()=>{refresh();return()=>{serial.current++;};},[]);
      async function run(){setResult(null);let body={op,id:id.trim()};if(op==='sequence')body.kind=kind;if(op==='region')body={op,chr:id.trim(),start:Number(start),end:Number(end)};if(op==='literature')body={op,pmcid:id.trim(),query:query.trim()};const d=await request(body);if(d)setResult(d);}
      const names={qtl:'QTL区间基因',marker:'标记区间基因',sequence:'基因序列',region:'基因组区间',annotations:'基因注释',literature:'文献原文定位'};
      return h('section',{className:'obv2-card'},h('h2',{className:'obv2-h2'},'科研资产与查询'),h(PersistentAssetStatus),h('p',{className:'obv2-note'},'使用已经接入的科研资源进行查询。'),h('button',{className:'obv2-btn',onClick:refresh,disabled:busy},'检查历史资产'),err?h('div',{className:'obv2-err'},err):null,busy?Spinner():null,
        info?h('div',null,h('p',null,'已登记资源 '+Object.keys(info.resources).length+' · 原图谱 '+(info.graphs?'已核验':'未安装')),h('details',null,h('summary',null,'已登记资源及行数'),h('pre',{className:'obv2-pre'},JSON.stringify(info.resources,null,2))),h('details',null,h('summary',null,'缺失资源与151项功能依赖（不是执行通过）'),h('pre',{className:'obv2-pre'},JSON.stringify({missing:info.missing_recipe_resources,features:info.feature_ledger},null,2))),
          info.allowed_operations.length?h('div',null,h('select',{className:'obv2-input',value:op,onChange:e=>{setOp(e.target.value);setResult(null);}},info.allowed_operations.map(x=>h('option',{key:x,value:x},names[x]))),h('input',{className:'obv2-input',placeholder:op==='literature'?'精确 PMCID':op==='region'?'染色体':'真实记录标识',value:id,onChange:e=>setId(e.target.value)}),op==='sequence'?h('select',{className:'obv2-input',value:kind,onChange:e=>setKind(e.target.value)},h('option',{value:'cds'},'CDS'),h('option',{value:'protein'},'蛋白质')):null,op==='region'?h('div',null,h('input',{className:'obv2-input',type:'number',placeholder:'起点',value:start,onChange:e=>setStart(e.target.value)}),h('input',{className:'obv2-input',type:'number',placeholder:'终点',value:end,onChange:e=>setEnd(e.target.value)})):null,op==='literature'?h('input',{className:'obv2-input',placeholder:'文献精确关键词',value:query,onChange:e=>setQuery(e.target.value)}):null,h('button',{className:'obv2-btn',onClick:run,disabled:busy},'执行原科研查询')):h('p',null,'没有被授权的本地查询操作。')):h('p',null,'历史工作空间未配置或授权未通过；默认REFPOP科研入口仍然可用。'),result?h('div',null,h('h3',null,'真实查询结果 · '+(result.status||'UNKNOWN')),h('pre',{className:'obv2-pre',style:{whiteSpace:'pre-wrap'}},JSON.stringify(result,null,2))):null);
    }

    const NAV = [
      { id: 'dc', zh: '默认真实科研', en: 'Default Research', icon: '🍎' },
      { id: 'data', zh: '科研数据', en: 'Scientific Data', icon: '🧬' },
      { id: 'workspace', zh: '列表分析', en: 'Workspace', icon: '📋' },
      { id: 'scigraph', zh: '育种机制知识网络', en: 'Breeding Mechanism Network', icon: '🧬' },
    ];

    function ListLab(props) {
      const [text, setText] = useState('');
      const [res, setRes] = useState(null);
      const [busy, setBusy] = useState(false);
      const [err, setErr] = useState(null);
      function parseGenes() {
        return Array.from(new Set(text.split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean)));
      }
      function run() {
        const genes = parseGenes();
        if (!genes.length) { setErr('请粘贴或上传基因 ID 列表（逗号/空格/换行分隔），例如 MD15G1346300'); return; }
        setBusy(true); setErr(null); setRes(null);
        const qs = new URLSearchParams(); qs.set('genes', genes.join(','));
        fetch(API + '/workspace?' + qs.toString()).then((r) => r.json()).then((d) => {
          if (d.status === 'ERROR') throw new Error(d.error || 'workspace error');
          setRes(d); setBusy(false);
        }).catch((e) => { setErr(String((e && e.message) || e)); setBusy(false); });
      }
      function onFile(e) {
        const f = e.target.files && e.target.files[0];
        if (!f) return;
        const rd = new FileReader();
        rd.onload = () => setText(String(rd.result || ''));
        rd.readAsText(f);
      }
      function exportTsv() {
        if (!res || !res.export_rows) return;
        const head = ['gene_id', 'n_samples', 'max_tpm', 'mean_tpm'];
        const lines = [head.join('\t')];
        res.export_rows.forEach((r) => lines.push([r.gene_id, r.n_samples, r.max_tpm == null ? '' : r.max_tpm, r.mean_tpm == null ? '' : r.mean_tpm].join('\t')));
        const blob = new Blob([lines.join('\n')], { type: 'text/tab-separated-values' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob); a.download = 'workspace_gene_list.tsv'; a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 2000);
      }
      const enr = res && res.enrichment;
      const goN = enr && Array.isArray(enr.go) ? enr.go.length : 0;
      const keggN = enr && Array.isArray(enr.kegg) ? enr.kegg.length : 0;
      return h('div', null,
        h('div', { className: 'obv2-card obv2-intro' },
          h('div', { className: 'obv2-h2' }, '列表分析 · 用户工作区'),
          h('div', { className: 'obv2-sm obv2-muted' },
            '粘贴或上传自有基因 ID 列表（GDDH13 基因 ID，逗号/空格/换行分隔）。一次返回：表达汇总(TPM) + GO/KEGG 富集 + 可导出表。',
            'enrichment_not_cause（统计富集非因果验证）；expression=TPM 观测；组合结果供人工研判，非结论；列表为用户自有输入。')),
        h('div', { className: 'obv2-row' },
          h('input', { type: 'file', accept: '.txt,.csv,.tsv', onChange: onFile }),
          h('button', { className: 'obv2-btn primary', onClick: run, disabled: busy }, busy ? '分析中…' : '分析')),
        h('textarea', { className: 'obv2-input', style: { width: '100%', minHeight: 96, fontFamily: 'monospace', marginTop: 8 },
          value: text, onChange: (e) => setText(e.target.value), placeholder: 'MD15G1346300\nMD09G1079600\n...' }),
        err ? ErrBox({ error: err }) : null,
        res ? h('div', null,
          h('div', { className: 'obv2-row', style: { justifyContent: 'space-between', marginTop: 8 } },
            h('b', null, '基因数 ' + (res.n_genes == null ? '' : res.n_genes) + ' · 有表达 ' + (res.n_with_expression == null ? '' : res.n_with_expression)),
            h('button', { className: 'obv2-btn', onClick: exportTsv }, '导出 TSV'), h('button', { className: 'obv2-btn', onClick: () => props.askAgent('分析此基因列表的已有观测和注释。核查样本、背景集、统计检验和缺失数据；不得把富集或表达当作因果。', {selected_entities: parseGenes().slice(0,100).map(id=>({type:'gene',id})),selected_records:(res.export_rows||[]).slice(0,100),filters:{input_gene_count:parseGenes().length,context_limit:100}}) }, '交给 Agent 核查（最多100基因）')),
          h('div', { className: 'obv2-sec' },
            h('div', { className: 'obv2-sm obv2-muted' }, '表达汇总（TPM）'),
            h('table', { className: 'obv2-table' },
              h('thead', null, h('tr', null, ['gene_id', 'n_samples', 'max_tpm', 'mean_tpm'].map((c, i) => h('th', { key: i }, c)))),
              h('tbody', null, (res.export_rows || []).map((r, i) => h('tr', { key: i },
                h('td', null, r.gene_id), h('td', null, String(r.n_samples)),
                h('td', null, r.max_tpm == null ? '' : String(Math.round(r.max_tpm))),
                h('td', null, r.mean_tpm == null ? '' : String(Math.round(r.mean_tpm)))))))),
          h('div', { className: 'obv2-sec obv2-sm obv2-muted' }, '富集：GO ' + goN + ' 项 / KEGG ' + keggN + ' 项（未核验统计背景及多重检验，不作为功能结论）'),
          h('div', { className: 'obv2-sec' }, (res.warnings || []).map((w, i) => h('div', { key: i, className: 'obv2-xs obv2-muted' }, '⚠ ' + w)))
        ) : null);
    }

    // 知识分类树（生产接入试点）：同源内嵌 /network_ui（分类/参考层，非真实知识图谱）。
    function RefGraphEmbed(props) {
      // 分类树页面经 postMessage 提交上下文给宿主 askAgent（需用户显式触发）。
      useEffect(function () {
        function onMsg(ev) {
          var d = ev && ev.data;
          if (!d || d.source !== 'ontbreed-tree' || d.type !== 'submit-context' || !d.context) return;
          try {
            if (props.askAgent) {
              var q = '请基于以下「知识分类树」科研上下文协助分析。严格遵守：分类树是分类/参考层，不是真实知识图谱；navigation 连接不是科学事实；database/reference 为目录/来源；study 边为待审研究关系；未登记内容不视为负事实；不按名合并实体。上下文 JSON：\n' + JSON.stringify(d.context, null, 2);
              props.askAgent(q, { source: 'ontbreed-knowledge-tree', tree_context: d.context });
            }
          } catch (e) {}
        }
        window.addEventListener('message', onMsg);
        return function () { window.removeEventListener('message', onMsg); };
      }, []);
      return h('div', { className: 'obv2-card', style: { padding: 0, overflow: 'hidden' } },
        h('iframe', { src: API + '/network_ui', title: 'OntBreeding 知识分类树', style: { width: '100%', height: '76vh', border: '0', display: 'block', background: '#fff' } }));
    }

    // 育种机制知识网络：内嵌真实主图；页面按钮经 postMessage 提交上下文给宿主 askAgent。
    function BreedingEmbed(props) {
      useEffect(function () {
        function onMsg(ev) {
          var d = ev && ev.data;
          if (!d || d.source !== 'ontbreed-breeding' || d.type !== 'submit-context' || !d.context) return;
          try {
            if (props.askAgent) {
              var q = '请基于以下「育种机制知识网络」真实科研上下文协助分析。严格遵守：研究链是科研探索结构，不是已验证因果链；study 边是限定来源的研究记录；database 边是真实数据库记录；未经审核的生产映射不得当作事实；不按名合并实体；缺口不视为负事实。上下文 JSON：\n' + JSON.stringify(d.context, null, 2);
              var c = (d.context && d.context.context) || null;
              var ents = (c && Array.isArray(c.nodes) ? c.nodes : []).slice(0, 80).map(function (n) { return { type: n.type || 'node', id: n.id, label: n.label }; });
              var srcs = (c && Array.isArray(c.sources) ? c.sources : []).map(function (s) { return s.id; });
              var rids = (c && Array.isArray(c.route_ids)) ? c.route_ids : [];
              props.askAgent(q, { source: 'ontbreed-breeding', route_ids: rids, selected_entities: ents, selected_records: [], filters: { route_ids: rids }, evidence_refs: srcs, breeding_context: d.context });
            }
          } catch (e) {}
        }
        window.addEventListener('message', onMsg);
        return function () { window.removeEventListener('message', onMsg); };
      }, []);
      return h('div', { className: 'obv2-card', style: { padding: 0, overflow: 'hidden' } },
        h('iframe', { src: API + '/breeding_ui', title: 'OntBreeding 育种机制知识网络', style: { width: '100%', height: '76vh', border: '0', display: 'block', background: '#fff' } }));
    }

    function UnifiedExplorer(props) {
      const [q,setQ]=useState(''), [hits,setHits]=useState(null), [cur,setCur]=useState(null);
      const [mode,setMode]=useState('catalog'), [err,setErr]=useState(null), [busy,setBusy]=useState(false);
      const [network,setNetwork]=useState(null), [edge,setEdge]=useState(null), [filter,setFilter]=useState('all');
      const [history,setHistory]=useState([]), [expanded,setExpanded]=useState([]);
      const serial=useRef(0), graphSerial=useRef(0);
      const cat=useApi('/hierarchy',[]);
      const request=async(path)=>{const r=await fetch(API+path); if(!r.ok) throw Error('HTTP '+r.status); const d=await r.json(); if(d.ok===false||d.status==='ERROR'||d.error) throw Error(d.error||d.status); return d;};
      const typeMap={Gene:'gene',QTL:'qtl',Marker:'marker',Accession:'accession',Trait:'trait',BreedingMethod:'method',Cultivar:'cultivar'};
      const publicKinds=new Set(['method','technique','trait','crop','crop_group']);
      const groups=((cat.data||{}).groups||[]).filter(g=>publicKinds.has(g.kind));
      function choose(c,back=false){if(!back&&cur)setHistory(v=>v.concat([cur]));setCur(c);setMode('entity');setFilter('all');setEdge(null);setNetwork(null);setExpanded([]);setErr(null);}
      useEffect(()=>{const x=props.wsContext?.selected_entities?.[0];if(x?.id)choose(x);},[props.wsContext]);
      async function search(){const term=q.trim();if(!term)return;const token=++serial.current;setBusy(true);setErr(null);setHits(null);setMode('search');
        const args=encodeURIComponent(term);const results=await Promise.allSettled([request('/resolve?q='+args+'&limit=30'),request('/search?q='+args+'&scope=pack&limit=40'),request('/trait_terms?q='+args+'&limit=40')]);if(token!==serial.current)return;
        const rows=[];if(results[0].status==='fulfilled') rows.push(...(results[0].value.rows||[]));if(results[1].status==='fulfilled') rows.push(...(results[1].value.pack||[]).filter(n=>publicKinds.has(n.k)).map(n=>({id:n.id,type:n.k,label:n.l,detail:n.def})));
        // Standard terms are displayed as discovery records, not mapped automatically to a trait.
        const terms=results[2].status==='fulfilled'?(results[2].value.rows||[]):[];
        const unique=new Map();rows.forEach(x=>{if(x.id&&x.type)unique.set(x.type+'\0'+x.id,x);});setHits({rows:[...unique.values()],terms,failures:results.filter(x=>x.status==='rejected').map(x=>String(x.reason))});setBusy(false);
      }
      useEffect(()=>{if(!cur||mode!=='network')return;let alive=true;const token=++graphSerial.current;setNetwork(null);setErr(null);setExpanded([]);setEdge(null);const t=cur.type;
        if(!['gene','qtl','marker','accession','trait','method','breeding_method'].includes(t)){setNetwork({edges:[],subject:{id:cur.id,type:t,label:cur.label},unsupported:true});return;}
        request('/relations?type='+encodeURIComponent(t)+'&id='+encodeURIComponent(cur.id)+'&limit=200').then(d=>{if(alive&&token===graphSerial.current)setNetwork(d);}).catch(e=>{if(alive)setErr(String(e));});return()=>{alive=false;graphSerial.current++;};},[cur,mode]);
      const baseEdges=network?.edges||[];
      const allEdges=[...baseEdges,...expanded];
      const key=(t,i)=>String(t)+'\0'+String(i);
      const actual=new Map();allEdges.forEach(e=>{if(e.subject_id&&e.object_id&&e.subject_type&&e.object_type&&e.predicate){const k=e.relationship_id||JSON.stringify([e.subject_type,e.subject_id,e.predicate,e.object_type,e.object_id,e.source,e.semantic_status]);actual.set(k,e);}});
      const edges=[...actual.values()];const predicates=[...new Set(edges.map(e=>e.predicate))];
      const visible=edges.filter(e=>filter==='all'||e.predicate===filter);
      // Round robin by predicate, so abundant annotation edges cannot hide other relation categories.
      const buckets=new Map();visible.forEach(e=>{if(!buckets.has(e.predicate))buckets.set(e.predicate,[]);buckets.get(e.predicate).push(e);});
      const picked=[];while(picked.length<30&&[...buckets.values()].some(a=>a.length)){for(const a of buckets.values())if(a.length&&picked.length<30)picked.push(a.shift());}
      const nodes=new Map();picked.forEach(e=>{nodes.set(key(e.subject_type,e.subject_id),{id:e.subject_id,type:e.subject_type});nodes.set(key(e.object_type,e.object_id),{id:e.object_id,type:e.object_type});});
      const subject=network?.subject;const root=subject?.id&&subject?.type?key(subject.type,subject.id):null;
      if(root)nodes.set(root,{id:subject.id,type:subject.type,label:subject.label||cur?.label});
      const [selected,setSelected]=useState(null);
      useEffect(()=>setSelected(null),[cur,mode]);
      async function expandNode(n){const t=typeMap[n.type];if(!t||String(n.id).startsWith('ortholog:'))return;const token=graphSerial.current;try{const d=await request('/relations?type='+encodeURIComponent(t)+'&id='+encodeURIComponent(n.id)+'&limit=50');if(token===graphSerial.current)setExpanded(v=>v.concat(d.edges||[]));}catch(e){if(token===graphSerial.current)setErr(String(e));}}
      function openNode(n){const t=typeMap[n.type];if(t&&!String(n.id).startsWith('ortholog:'))choose({type:t,id:n.id,label:n.label||n.id});}
      const btn=(label,fn,extra={})=>h('button',{className:'obv2-btn',onClick:fn,...extra},label);
      const title=(s)=>h('div',{className:'obv2-h3'},s);
      const note=(s)=>h('div',{className:'obv2-note obv2-sm',style:{margin:'8px 0'}},s);
      const display=(x)=>x.label||x.l||x.id;
      const normalizeType=t=>t==='breeding_method'?'method':t;
      const catalogType=t=>t==='technique'?'method':(['crop','crop_group'].includes(t)?'knode':normalizeType(t));
      const nav=(x)=>btn(display(x),()=>choose({type:catalogType(x.type||x.k),id:x.id,label:display(x)}),{key:(x.type||x.k)+':'+x.id,title:[x.id,x.detail||x.def,x.match_kind].filter(Boolean).join(' · ')});
      const pos=new Map();const rest=[...nodes.entries()].filter(([k])=>k!==root);const width=1000,height=Math.max(330,Math.ceil(rest.length/4)*85+120);if(root)pos.set(root,{x:500,y:45});rest.forEach(([k],i)=>pos.set(k,{x:125+(i%4)*250,y:145+Math.floor(i/4)*85}));
      const clipped=(x)=>String(x||'').length>25?String(x).slice(0,25)+'…':String(x||'');
      return h('div',null,
        h('div',{className:'obv2-card'},h('div',{className:'obv2-h2'},'知识分类树 · 对象检索'),h('div',{className:'obv2-sm obv2-muted'},'查找科学对象 → 查看专业详情 → 展开实际关系 → 研究或导出。'),
          h('div',{className:'obv2-row obv2-gap obv2-sec'},h('input',{className:'obv2-input',value:q,placeholder:'性状、育种方法、基因、种质、QTL 或标记',onChange:e=>setQ(e.target.value),onKeyDown:e=>{if(e.key==='Enter')search();}}),btn('检索',search,{disabled:busy})),
          h('div',{className:'obv2-row obv2-wrap obv2-gap'},btn('科学主题目录',()=>setMode('catalog')),cur?btn('对象详情',()=>setMode('entity')):null,cur?btn('真实关系网络',()=>setMode('network')):null,history.length?btn('返回上一对象',()=>{choose(history[history.length-1],true);setHistory(v=>v.slice(0,-1));}):null)),
        err?ErrBox({error:err}):null,
        mode==='catalog'?h('div',{className:'obv2-card obv2-sec'},title('已有领域知识'),cat.loading?Spinner():cat.error?ErrBox({error:cat.error}):groups.map(g=>h('section',{key:g.kind,className:'obv2-sec'},title(g.label+'（'+g.nodes.length+'）'),h('div',{className:'obv2-chips'},g.nodes.map(nav)))),note('只展示已有科学对象。更多性状可通过上方标准术语和科研实体检索；缺失概念不自动生成事实。')):null,
        mode==='search'?h('div',{className:'obv2-card obv2-sec'},busy?Spinner():null,hits?h('div',null,title('科研对象 · '+hits.rows.length),h('div',{className:'obv2-chips'},hits.rows.map(nav)),hits.failures.map((s,i)=>h('div',{key:i,className:'obv2-err'},s)),title('标准术语检索线索 · '+hits.terms.length),hits.terms.map((r,i)=>h('div',{key:i,className:'obv2-sm'},[r.co_id,r.term,r.variable,r.unit,r.status].filter(Boolean).join(' · '))),!hits.rows.length?note('没有解析到可建图的对象；术语命中不是实体身份确认。'):null,btn('交给宿主研究缺口',()=>props.askAgent('研究 '+q+'：先核查术语和实体身份，再使用本地数据及必要外部全文；不要编造关系。',{}))):null):null,
        mode==='entity'&&cur?h('div',{className:'obv2-card obv2-sec'},title(display(cur)),btn('查看真实关系网络',()=>setMode('network')),cur.type==='trait'?h(TraitResearch,{key:cur.id,cur,askAgent:props.askAgent,onPick:choose}):h(EntityReport,{key:cur.type+':'+cur.id,etype:cur.type,eid:cur.id,elabel:cur.label,askAgent:props.askAgent,openDrawer:props.openDrawer,onOpenEntity:choose})):null,
        mode==='network'&&cur?h('div',{className:'obv2-card obv2-sec'},title('关系网络 · '+display(cur)),!network&&!err?Spinner():null,network? h('div',null,note('实际返回 '+edges.length+' 条关系；当前绘制 '+picked.length+' 条。关系网络不是因果机制图。'),network.unsupported?note('当前类型没有通用关系接口，请查看对象详情。'):null,
          h('select',{className:'obv2-input',value:filter,onChange:e=>{setFilter(e.target.value);setEdge(null);}},['all',...predicates].map(p=>h('option',{key:p,value:p},p==='all'?'全部关系':PRED_ZH[p]||p))),
          picked.length?h('svg',{viewBox:`0 0 ${width} ${height}`,style:{width:'100%',minHeight:280,color:'inherit'}},h('defs',null,h('marker',{id:'obv-unified-arrow',viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:6,markerHeight:6,orient:'auto'},h('path',{d:'M0 0 L10 5 L0 10Z',fill:'#527c6c'}))),picked.map((e,i)=>{const a=pos.get(key(e.subject_type,e.subject_id)),b=pos.get(key(e.object_type,e.object_id));const dx=b.x-a.x,dy=b.y-a.y;const f=Math.min(.45,1/Math.max(Math.abs(dx)/105,Math.abs(dy)/22,1));return h('g',{key:i,onClick:()=>setEdge(e),style:{cursor:'pointer'}},h('line',{x1:a.x+dx*f,y1:a.y+dy*f,x2:b.x-dx*f,y2:b.y-dy*f,stroke:'#527c6c',strokeWidth:edge===e?4:2,markerEnd:'url(#obv-unified-arrow)',strokeDasharray:/candidate|not_|cooccurrence|pending|rejected/.test(e.semantic_status||'')?'5 4':undefined}),h('title',null,PRED_ZH[e.predicate]||e.predicate));}),[...nodes.entries()].map(([k,n])=>{const p=pos.get(k);return h('g',{key:k,onClick:()=>setSelected(n),style:{cursor:'pointer'}},h('rect',{x:p.x-105,y:p.y-22,width:210,height:44,rx:7,fill:'var(--dsw-alias-bg-layer-1,#ffffff)',stroke:k===root?'#2b7759':'#82998f',strokeWidth:k===root?3:1.5}),h('text',{x:p.x,y:p.y-2,textAnchor:'middle',fontSize:12,fill:'currentColor'},clipped(n.label||n.id)),h('text',{x:p.x,y:p.y+13,textAnchor:'middle',fontSize:10,fill:'currentColor'},n.type));})):note('当前没有可绘制关系。不补造边；可继续查询数据或交给宿主研究。'),
          selected?h('div',{className:'obv2-sec'},title(selected.id),btn('打开对象详情',()=>openNode(selected),{disabled:!typeMap[selected.type]||String(selected.id).startsWith('ortholog:')}),btn('展开实际邻居',()=>expandNode(selected),{disabled:!typeMap[selected.type]||String(selected.id).startsWith('ortholog:')})):null,
          h('div',{className:'obv2-sec'},title('关系及方向'),picked.map((e,i)=>btn(e.subject_id+' — '+(PRED_ZH[e.predicate]||e.predicate)+' → '+e.object_id+' ['+(e.semantic_status||'未标明')+']',()=>setEdge(e),{key:i,style:{display:'block',margin:'4px 0',whiteSpace:'normal',textAlign:'left'}}))),edge?h(ContractDrawer,{edge}):null,
          btn('研究当前对象与关系',()=>props.askAgent('解释当前科研对象的相关证据与可成立的结论；区分注释、关联、因果及尚缺证据。',{selected_entities:[cur],selected_records:picked.slice(0,15)}))):null):null);
    }

    function TraitResearch({cur,askAgent,onPick}) {
      const st=useApi('/trait_overview?q='+encodeURIComponent(cur.id),[cur.id]);
      if(st.loading)return Spinner();if(st.error)return ErrBox({error:st.error});
      const d=st.data||{};if(d.ok===false||d.status==='ERROR')return ErrBox({error:d.error||d.status});
      const list=Array.isArray(d.studies)?d.studies:[];
      return h('div',{className:'obv2-sec'},h('div',{className:'obv2-h3'},'性状相关遗传研究'),
        h('div',{className:'obv2-note obv2-sm'},'源性状名称、标准变量与已批准映射应区分。统计关联不是因果。研究记录不等于独立位点。'),
        (d.warnings||[]).map((w,i)=>h('div',{key:i,className:'obv2-sm'},String(w))),
        h('div',{className:'obv2-sm'},'接口报告的研究记录数：'+(d.n_studies_total??'未提供')+'；当前返回 '+list.length+' 条。'),
        list.length?h('div',{style:{maxHeight:450,overflow:'auto'}},list.map((r,i)=>h('div',{key:i,className:'obv2-card obv2-sec'},h('strong',null,r.id||r['QTL/GWAS Label']||'未提供标签'),h('div',{className:'obv2-sm'},[r.trait||r['Trait Name'],r.Organism||r.organism,r.Dataset||r.dataset,r.Location||r.location].filter(Boolean).join(' · ')),h('button',{className:'obv2-btn',onClick:()=>askAgent('核查这条遗传定位记录的原始研究、物种、坐标版本及统计含义；不能从标签推定唯一位点。',{selected_entities:[cur],selected_records:[r]})},'研究该记录')))):h('div',{className:'obv2-muted'},'暂无可展示研究记录，不能据此认为该性状没有遗传基础。'),
        h('button',{className:'obv2-btn',onClick:()=>askAgent('研究此性状的测量定义、遗传基础和生物学机制。先本地查询，证据不足时定向外部全文检索；明确已验证与候选关系。',{selected_entities:[cur]})},'研究性状机制'));
    }

    function Workbench() {
      const [view, setView] = useState('dc');
      const [drawer, setDrawer] = useState(null);
      const [pending, setPending] = useState(null);
      const [refpopPlan,setRefpopPlan]=useState(null);
      const openRefpop=useCallback(plan=>{setRefpopPlan(plan||null);setView('dc');},[]);
      const [wsContext, setWsContext] = useState(null);
      const metaSt = useApi('/meta', []);
      const health = useApi('/health', []);
      const meta = metaSt.data || {};

      const openDrawer = useCallback((title, content) => setDrawer({ title, content }), []);
      const closeDrawer = useCallback(() => setDrawer(null), []);
      const askAgent = useCallback((question, context) => {
        const ws = Object.assign({ workspace_id: 'ws-' + Date.now().toString(36), created_at: new Date().toISOString(), selected_entities: [], selected_records: [], filters: null, ontology_version: (meta.build && meta.build.ontology_version) || null, dataset_versions: null, evidence_refs: [], host_session_id: null }, context || {});
        setWsContext(ws);
        setPending({ question, context: ws, at: Date.now() });
        setView('research');
      }, [meta]);
      const openKnowledge = useCallback((entity, row) => {
        const id = row && (row.gene_id || row['Marker Name'] || row['QTL/GWAS Label'] || row.Name || row.id || row.ACCENUMB);
        const ws = { workspace_id: 'ws-' + Date.now().toString(36), created_at: new Date().toISOString(), selected_entities: [{ type: entity, id: id || '' }], selected_records: row ? [row] : [], filters: null, ontology_version: (meta.build && meta.build.ontology_version) || null, dataset_versions: null, evidence_refs: [], host_session_id: null };
        setWsContext(ws); setView('graph');
      }, [meta]);

      const pack = meta.pack || {};
      const counts = meta.counts || {};
      const okHealth = health.data && health.data.ok;

      let center;
      if (view === 'fa') center = h(FullAssetView);
      else if (view === 'dc') center = h(DataCompleteView, {plan:refpopPlan,onPlanConsumed:()=>setRefpopPlan(null)});
      else if (view === 'research') center = h(ResearchLive, { meta, openDrawer, openRefpop, prefill: pending, onPrefillConsumed: () => setPending(null), context: wsContext });
      else if (view === 'data') center = h('div', null, h(PersistentAssetStatus), h(DataLive, { meta, openDrawer, askAgent, openKnowledge }));
      else if (view === 'workspace') center = h(ListLab, { meta, askAgent, openKnowledge });
      else if (view === 'p7b4c') center = h(P7B4CPreview, null);
      else if (view === 'scigraph') center = h(BreedingEmbed, { meta, openDrawer, askAgent });
      else if (view === 'settings') center = h(SettingsView, { meta, openDrawer, openDebug: () => setView('debug') });
      else if (view === 'debug') center = h(DebugView, { meta, openDrawer, askAgent, onExit: () => setView('settings') });
      else if (view === 'graph') center = h(RefGraphEmbed, { meta, openDrawer, askAgent });
      else center = h(UnifiedExplorer, { meta, openDrawer, askAgent, wsContext });

      if(['data','graph','scigraph'].includes(view))center=h('div',null,h('div',{className:'obv2-card obv2-sec'},h('button',{className:'obv2-btn',onClick:()=>openRefpop(null)},'已安装 REFPOP 科学对象、遗传记录与实时关系网络'),h('span',{className:'obv2-xs'},' 独立来源命名空间，不替换历史图谱。')),center);
      return h('div', { className: 'obv2-root' },
        h('style', { dangerouslySetInnerHTML: { __html: CSS } }),

        h('div', { className: 'obv2-header' },
          h('div', { className: 'obv2-brand' },
            h('div', { className: 'obv2-title' }, 'OntBreeding · 科研工作台'),
            h('div', { className: 'obv2-sub' }, '果树育种科研工作台 · 宿主 Agent 执行 · 本地真实数据')),
          h('div', { className: 'obv2-chips' },
            pack.version ? h(Chip, null, '知识包 ' + pack.version) : null,
            counts.nodes ? h(Chip, null, '图谱 ' + counts.nodes + ' 节点 / ' + counts.edges + ' 边') : null,
            counts.ontologyTerms ? h(Chip, null, '本体 ' + counts.ontologyTerms + ' 术语') : null,
            h(Chip, { className: 'obv2-modelchip' }, '模型：由 Harness 提供'),
            h(Badge, { tone: okHealth ? 'ok' : metaSt.error ? 'err' : 'idle' }, okHealth ? '数据 API ✓' : metaSt.error ? '数据 API ✗' : '连接中…'))),

        h('div', { className: 'obv2-body' },
          h('div', { className: 'obv2-nav' },
            NAV.map((n) => h('button', { key: n.id, className: 'obv2-navitem' + (view === n.id ? ' active' : ''), onClick: () => setView(n.id) },
              h('span', { className: 'obv2-navicon' }, n.icon),
              h('span', null, h('div', { className: 'obv2-navzh' }, n.zh), h('div', { className: 'obv2-naven' }, n.en)))),
            h('button', { className: 'obv2-navitem' + (view === 'settings' ? ' active' : ''), style: { marginTop: 10 }, onClick: () => setView('settings') }, '⚙  设置'),
            h('div', { className: 'obv2-navfoot obv2-muted obv2-xs' },
              '主控：Harness', h('br'), '插件：只读 + 薄 UI', h('br'), '无第二 Agent 循环')),

          h('div', { className: 'obv2-center' },
            metaSt.loading ? Spinner() : metaSt.error ? h('div', null, ErrBox({ error: metaSt.error }), h('div', { className: 'obv2-muted obv2-sm obv2-sec' }, '若 Host 半未激活，请确认插件已启用且 webServer 服务存在。')) : center),

          drawer ? h('div', { className: 'obv2-drawer' },
            h('div', { className: 'obv2-drawerhead' },
              h('div', { className: 'obv2-drawertitle' }, drawer.title),
              h('button', { className: 'obv2-x', onClick: closeDrawer, title: '关闭' }, '✕')),
            h('div', { className: 'obv2-drawerbody' }, drawer.content)
          ) : null
        )
      );
    }

    function SidebarIcon(props) {
      const size = (props && props.size) || 22;
      const active = props && props.active;
      return h('svg', {
        viewBox: '0 0 48 48', width: size, height: size, 'aria-hidden': true,
        style: { display: 'block', borderRadius: 8, opacity: active ? 1 : 0.82 },
      },
        h('rect', { x: 2, y: 2, width: 44, height: 44, rx: 11, fill: active ? 'var(--dsw-alias-brand-primary, #2f7d32)' : 'rgba(47,125,50,0.85)' }),
        h('path', { d: 'M24 15c-4.6 0-7.6 3.1-7.6 8.2 0 5.6 3.9 10.3 7.6 10.3s7.6-4.7 7.6-10.3c0-5.1-3-8.2-7.6-8.2z', fill: '#ffffff' }),
        h('path', { d: 'M24 15c0-3 1.2-4.8 3.6-6', fill: 'none', stroke: '#ffffff', strokeWidth: 2, strokeLinecap: 'round' }),
        h('path', { d: 'M27.2 10.6c2.6-2.2 5.6-2.1 7.4-1.2-.7 2.3-2.9 4.3-5.6 4.3-1.2 0-1.9-.6-1.8-1.2z', fill: '#a5d6a7' }),
        h('circle', { cx: 20, cy: 23, r: 1.7, fill: '#1b5e20' }),
        h('circle', { cx: 27.6, cy: 21.6, r: 1.4, fill: '#1b5e20' }),
        h('circle', { cx: 24.4, cy: 28.6, r: 1.5, fill: '#1b5e20' }),
        h('path', { d: 'M20 23L27.6 21.6M27.6 21.6L24.4 28.6M24.4 28.6L20 23', stroke: '#1b5e20', strokeWidth: 1, fill: 'none' }),
      );
    }

    // ---------------------------------------------------------------------
    // CSS (theme tokens with fallbacks; artwork-only literal colors)
    // ---------------------------------------------------------------------
    const CSS = [
      '.obv2-root{display:flex;flex-direction:column;height:100%;min-height:0;background:var(--dsw-alias-bg-base,#101418);color:var(--dsw-alias-label-primary,#e8eaed);font:13px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;}',
      '.obv2-header{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:12px 18px;border-bottom:1px solid var(--dsw-alias-border-l1,#2a2f36);background:var(--dsw-alias-bg-layer-1,#171b20);flex-wrap:wrap;}',
      '.obv2-brand{min-width:0;}',
      '.obv2-title{font-size:17px;font-weight:700;letter-spacing:.2px;}',
      '.obv2-sub{font-size:12px;color:var(--dsw-alias-label-secondary,#9aa0a6);}',
      '.obv2-chips{display:flex;flex-wrap:wrap;gap:6px;align-items:center;}',
      '.obv2-chip{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:999px;background:var(--dsw-alias-bg-layer-2,#22272e);border:1px solid var(--dsw-alias-border-l1,#2a2f36);font-size:11px;color:var(--dsw-alias-label-secondary,#b6bcc4);}',
      '.obv2-modelchip{color:var(--dsw-alias-brand-primary,#6cb6ff);border-color:var(--dsw-alias-brand-primary,#3a6ea5);}',
      '.obv2-badge{display:inline-flex;align-items:center;padding:1px 7px;border-radius:6px;font-size:11px;font-weight:600;background:var(--dsw-alias-bg-layer-2,#22272e);color:var(--dsw-alias-label-secondary,#b6bcc4);border:1px solid transparent;}',
      '.obv2-badge.t-ok{background:rgba(46,160,90,.16);color:#4cc38a;border-color:rgba(76,195,138,.4);}',
      '.obv2-badge.t-warn{background:rgba(224,168,0,.16);color:#e0a800;border-color:rgba(224,168,0,.4);}',
      '.obv2-badge.t-err{background:rgba(240,80,80,.16);color:#f06a6a;border-color:rgba(240,80,80,.4);}',
      '.obv2-badge.t-idle{background:var(--dsw-alias-bg-layer-2,#22272e);color:var(--dsw-alias-label-secondary,#9aa0a6);}',
      '.obv2-badge.t-info{background:rgba(74,158,255,.14);color:#4a9eff;border-color:rgba(74,158,255,.4);}',
      '.obv2-linkbtn{border:none;background:transparent;color:var(--dsw-alias-brand-primary,#4a9eff);cursor:pointer;font:inherit;font-size:inherit;padding:0;text-align:left;}',
      '.obv2-linkbtn:hover{text-decoration:underline;}',
      '.obv2-body{display:flex;flex:1;min-height:0;}',
      '.obv2-nav{width:190px;flex:0 0 auto;display:flex;flex-direction:column;gap:4px;padding:12px 10px;border-right:1px solid var(--dsw-alias-border-l1,#2a2f36);background:var(--dsw-specific-sidebar-fill,var(--dsw-alias-bg-layer-1,#14181d));}',
      '.obv2-navitem{display:flex;align-items:center;gap:10px;padding:9px 10px;border-radius:9px;border:1px solid transparent;background:transparent;color:inherit;cursor:pointer;text-align:left;font:inherit;}',
      '.obv2-navitem:hover{background:var(--dsw-alias-bg-layer-2,#22272e);}',
      '.obv2-navitem.active{background:var(--dsw-alias-bg-layer-2,#22272e);border-color:var(--dsw-alias-brand-primary,#3a6ea5);}',
      '.obv2-navicon{font-size:16px;line-height:1;}',
      '.obv2-navzh{font-weight:600;}',
      '.obv2-naven{font-size:11px;color:var(--dsw-alias-label-secondary,#9aa0a6);}',
      '.obv2-navfoot{margin-top:auto;padding:10px 6px;line-height:1.6;}',
      '.obv2-center{flex:1;min-width:0;overflow:auto;padding:16px 18px;}',
      '.obv2-drawer{width:360px;flex:0 0 auto;display:flex;flex-direction:column;border-left:1px solid var(--dsw-alias-border-l1,#2a2f36);background:var(--dsw-alias-bg-layer-1,#171b20);}',
      '.obv2-drawerhead{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:12px 14px;border-bottom:1px solid var(--dsw-alias-border-l1,#2a2f36);}',
      '.obv2-drawertitle{font-weight:600;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.obv2-x{border:none;background:transparent;color:var(--dsw-alias-label-secondary,#9aa0a6);cursor:pointer;font-size:14px;padding:2px 6px;border-radius:6px;}',
      '.obv2-x:hover{background:var(--dsw-alias-bg-layer-2,#22272e);color:inherit;}',
      '.obv2-drawerbody{padding:14px;overflow:auto;}',
      '.obv2-sec{margin-top:14px;}',
      '.obv2-h2{font-size:15px;font-weight:700;margin:0 0 6px;}',
      '.obv2-h3{font-size:12px;font-weight:700;color:var(--dsw-alias-label-secondary,#b6bcc4);text-transform:none;margin:0 0 6px;}',
      '.obv2-muted{color:var(--dsw-alias-label-secondary,#9aa0a6);}',
      '.obv2-sm{font-size:12px;} .obv2-xs{font-size:11px;} .obv2-pad{padding:10px 0;}',
      '.obv2-card{background:var(--dsw-alias-bg-layer-1,#171b20);border:1px solid var(--dsw-alias-border-l1,#2a2f36);border-radius:10px;padding:12px;}',
      '.obv2-intro .obv2-sm{margin-top:6px;}',
      '.obv2-row{display:flex;align-items:flex-start;gap:10px;}',
      '.obv2-spread{justify-content:space-between;align-items:center;}',
      '.obv2-wrap{flex-wrap:wrap;} .obv2-gap{gap:8px;}',
      '.obv2-input{width:100%;box-sizing:border-box;background:var(--dsw-alias-bg-base,#0d1013);border:1px solid var(--dsw-alias-border-l2,#333a42);border-radius:8px;padding:9px 11px;color:inherit;font:inherit;outline:none;}',
      '.obv2-input:focus{border-color:var(--dsw-alias-brand-primary,#3a6ea5);}',
      '.obv2-ta{resize:vertical;min-height:64px;}',
      '.obv2-btn{border:1px solid var(--dsw-alias-border-l2,#333a42);background:var(--dsw-alias-bg-layer-2,#22272e);color:inherit;border-radius:8px;padding:8px 14px;cursor:pointer;font:inherit;white-space:nowrap;}',
      '.obv2-btn:hover{border-color:var(--dsw-alias-brand-primary,#3a6ea5);}',
      '.obv2-btn.primary{background:var(--dsw-alias-brand-primary,#2f7d32);border-color:var(--dsw-alias-brand-primary,#2f7d32);color:#fff;}',
      '.obv2-btn:disabled{opacity:.5;cursor:default;}',
      '.obv2-examples{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;}',
      '.obv2-ex{font-size:11px;padding:4px 9px;border-radius:999px;border:1px dashed var(--dsw-alias-border-l2,#333a42);background:transparent;color:var(--dsw-alias-label-secondary,#b6bcc4);cursor:pointer;}',
      '.obv2-ex:hover{border-style:solid;color:inherit;}',
      '.obv2-slots{display:flex;flex-direction:column;gap:8px;margin-top:8px;}',
      '.obv2-slot{border:1px solid var(--dsw-alias-border-l1,#2a2f36);border-radius:9px;padding:10px 12px;background:var(--dsw-alias-bg-layer-1,#171b20);}',
      '.obv2-slot.core{border-left:3px solid #e0a800;}',
      '.obv2-slot-q{margin-top:6px;font-size:13px;}',
      '.obv2-term{display:inline-flex;align-items:center;gap:6px;padding:3px 9px;border-radius:8px;border:1px solid var(--dsw-alias-border-l1,#2a2f36);background:var(--dsw-alias-bg-layer-2,#22272e);color:inherit;cursor:pointer;font:inherit;font-size:12px;}',
      '.obv2-term:hover{border-color:var(--dsw-alias-brand-primary,#3a6ea5);}',
      '.obv2-term code{font-size:10px;color:var(--dsw-alias-label-secondary,#9aa0a6);}',
      '.obv2-details{margin-top:10px;} .obv2-details summary{cursor:pointer;color:var(--dsw-alias-label-secondary,#9aa0a6);font-size:12px;}',
      '.obv2-pre{margin-top:8px;max-height:320px;overflow:auto;background:var(--dsw-alias-bg-base,#0d1013);border:1px solid var(--dsw-alias-border-l1,#2a2f36);border-radius:8px;padding:10px;font-size:11px;white-space:pre-wrap;word-break:break-word;}',
      '.obv2-note{margin-top:12px;font-size:12px;line-height:1.6;color:var(--dsw-alias-label-secondary,#9aa0a6);border-left:2px solid var(--dsw-alias-border-l2,#333a42);padding:6px 10px;}',
      '.obv2-err{color:#f06a6a;background:rgba(240,80,80,.08);border:1px solid rgba(240,80,80,.35);border-radius:8px;padding:10px;margin:10px 0;font-size:12px;}',
      '.obv2-empty{color:var(--dsw-alias-label-secondary,#9aa0a6);font-size:12px;padding:14px;text-align:center;}',
      '.obv2-segrow{display:flex;gap:4px;background:var(--dsw-alias-bg-layer-2,#22272e);padding:3px;border-radius:9px;}',
      '.obv2-seg{border:none;background:transparent;color:var(--dsw-alias-label-secondary,#b6bcc4);padding:5px 11px;border-radius:7px;cursor:pointer;font:inherit;font-size:12px;}',
      '.obv2-seg.active{background:var(--dsw-alias-bg-layer-1,#171b20);color:inherit;box-shadow:0 1px 2px rgba(0,0,0,.3);}',
      '.obv2-graphrow{display:flex;gap:12px;align-items:stretch;min-height:0;}',
      '.obv2-svgwrap{position:relative;flex:1;min-width:0;border:1px solid var(--dsw-alias-border-l1,#2a2f36);border-radius:10px;background:var(--dsw-alias-bg-layer-1,#0f1317);overflow:hidden;}',
      '.obv2-svg{width:100%;height:560px;display:block;}',
      '.obv2-svgcap{position:absolute;left:10px;bottom:8px;font-size:11px;background:var(--dsw-alias-bg-overlay,rgba(0,0,0,.4));padding:2px 8px;border-radius:6px;}',
      '.obv2-graphlist{width:250px;flex:0 0 auto;display:flex;flex-direction:column;border:1px solid var(--dsw-alias-border-l1,#2a2f36);border-radius:10px;background:var(--dsw-alias-bg-layer-1,#171b20);padding:10px;}',
      '.obv2-scroll{overflow:auto;flex:1;min-height:0;}',
      '.obv2-maxh{max-height:220px;}',
      '.obv2-nodeitem{display:flex;align-items:center;gap:8px;width:100%;text-align:left;border:none;background:transparent;color:inherit;padding:6px 7px;border-radius:7px;cursor:pointer;font:inherit;font-size:12px;}',
      '.obv2-nodeitem:hover{background:var(--dsw-alias-bg-layer-2,#22272e);}',
      '.obv2-nodeitem.active{background:var(--dsw-alias-bg-layer-2,#22272e);outline:1px solid var(--dsw-alias-brand-primary,#3a6ea5);}',
      '.obv2-dot{width:9px;height:9px;border-radius:50%;display:inline-block;flex:0 0 auto;}',
      '.obv2-ellipsis{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;flex:1;}',
      '.obv2-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px;}',
      '.obv2-src{grid-column:1/-1;}',
      '.obv2-dcard{text-align:left;cursor:pointer;color:inherit;font:inherit;}',
      '.obv2-dcard:hover{border-color:var(--dsw-alias-brand-primary,#3a6ea5);}',
      '.obv2-table{display:flex;flex-direction:column;gap:2px;}',
      '.obv2-trow{display:flex;justify-content:space-between;gap:10px;padding:5px 8px;border-radius:6px;font-size:12px;}',
      '.obv2-trow:nth-child(odd){background:var(--dsw-alias-bg-layer-1,#171b20);}',
      '.obv2-gaprow{font-size:12px;padding:3px 0;border-bottom:1px dashed var(--dsw-alias-border-l1,#2a2f36);}',
      '.obv2-list{margin:6px 0 0;padding-left:18px;}',
      '.obv2-dt-title{font-size:15px;font-weight:700;display:flex;align-items:center;gap:8px;}',
      '.obv2-rel{margin-top:4px;display:flex;flex-direction:column;gap:2px;}',
      '.obv2-relrow{font-size:12px;} .obv2-relrow code{color:var(--dsw-alias-brand-primary,#6cb6ff);}',
      '.obv2-graphctl{position:absolute;top:8px;right:8px;display:flex;gap:6px;z-index:2;}',
      '.obv2-mini{padding:2px 9px;font-size:13px;line-height:1.3;}',
      '.obv2-legend{display:flex;flex-wrap:wrap;gap:10px;margin-top:6px;font-size:11px;color:var(--dsw-alias-label-secondary,#9aa0a6);}',
      '.obv2-legend span{display:inline-flex;align-items:center;gap:5px;}',
      '.obv2-legend i{width:14px;height:0;border-top-width:2px;border-top-style:solid;display:inline-block;}',
    ].join('\n');

    // ---------------------------------------------------------------------
    // module registration
    // ---------------------------------------------------------------------
    return {
      inject: ['slots'],
      apply(ctx) {
        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name: 'sidebar.panellist', id: 'ontbreed-v2', order: 51,
          label: () => 'OntBreeding v2',
        }, SidebarIcon));
        ctx.slots.inject('main', () => ctx.slots.register({
          name: 'main', key: 'ontbreed-v2',
        }, Workbench));
      },
    };
  },
});
;
//# sourceMappingURL=??dsh-ontbreed-v2/client.js.map&rev=747325bb974c
