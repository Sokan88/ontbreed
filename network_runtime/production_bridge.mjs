// Local file-based stdio adapter runner.
// Same read-only semantics and output contract as the shipped production_bridge.mjs,
// but captures stdout/stderr through temporary files instead of named pipes, so it
// also works where pipe capture by the host process is unavailable. No model, no
// network, no second controller, no production-DB writes.
import { spawn } from 'node:child_process';
import { openSync, closeSync, readFileSync, unlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomUUID } from 'node:crypto';

const script = fileURLToPath(new URL('./production_adapter.py', import.meta.url));

function runAdapter({ python, snapshot, config, op, params }) {
  return new Promise((resolve) => {
    const id = randomUUID();
    const out = join(tmpdir(), 'ontbreed-net-' + id + '.out');
    const err = join(tmpdir(), 'ontbreed-net-' + id + '.err');
    let fd = -1, fe = -1, child = null, finished = false;
    const finish = (r) => {
      if (finished) return; finished = true;
      try { closeSync(fd); } catch {}
      try { closeSync(fe); } catch {}
      resolve(r);
    };
    try { fd = openSync(out, 'w'); fe = openSync(err, 'w'); }
    catch (e) { return finish({ status: 'BLOCKED', reason: 'temp open failed: ' + e.message }); }
    const timer = setTimeout(() => {
      try { if (child) child.kill(); } catch {}
      let se = ''; try { se = readFileSync(err, 'utf8'); } catch {}
      finish({ status: 'TIMEOUT', reason: 'adapter timed out', stderr: se.slice(-2000) });
    }, 120000); // 2.6GB snapshot SHA-256 on cold start can exceed 30s; allow headroom
    try {
      child = spawn(python, [script, snapshot, config, op, JSON.stringify(params || {})], {
        stdio: ['ignore', fd, fe], env: { ...process.env, PYTHONUTF8: '1' }, windowsHide: true
      });
    } catch (e) { clearTimeout(timer); return finish({ status: 'BLOCKED', reason: 'spawn failed: ' + e.message }); }
    child.on('error', (e) => {
      clearTimeout(timer);
      let se = ''; try { se = readFileSync(err, 'utf8'); } catch {}
      finish({ status: 'BLOCKED', reason: 'spawn error: ' + e.message, stderr: se.slice(-2000) });
    });
    child.on('exit', (code, signal) => {
      clearTimeout(timer);
      let so = ''; try { so = readFileSync(out, 'utf8'); } catch {}
      let se = ''; try { se = readFileSync(err, 'utf8'); } catch {}
      try { unlinkSync(out); } catch {}
      try { unlinkSync(err); } catch {}
      let r;
      try { r = JSON.parse(so); }
      catch { r = { status: 'BLOCKED', reason: 'adapter failed (code ' + code + (signal ? ', signal ' + signal : '') + ')', stdout: so.slice(0, 2000), stderr: se.slice(-2000) }; }
      finish(r);
    });
  });
}

export function createProductionBridge({ python = 'python', snapshot, config }) {
  if (!snapshot || !config) throw Error('snapshot and config must be provided by trusted local configuration');
  return {
    execute(op, params = {}) {
      if (!['inspect', 'validate', 'query', 'neighbors'].includes(op)) return Promise.resolve({ status: 'BLOCKED', reason: 'unknown operation' });
      return runAdapter({ python, snapshot, config, op, params });
    }
  };
}

// Merge only exact stable IDs; conflicts are returned, never silently overwritten.
export function mergeProjection(base, delta) {
  let out = { nodes: [...base.nodes], links: [...base.links], sources: [...base.sources] }, conflicts = [];
  for (let k of ['nodes', 'links', 'sources']) {
    let m = new Map(out[k].map(x => [x.id, x]));
    for (let x of delta[k] || []) {
      if (m.has(x.id) && JSON.stringify(m.get(x.id)) !== JSON.stringify(x)) { conflicts.push({ kind: k, id: x.id }); continue; }
      if (!m.has(x.id)) { m.set(x.id, x); out[k].push(x); }
    }
  }
  let ids = new Set(out.nodes.map(n => n.id));
  out.links = out.links.filter(e => ids.has(e.source) && ids.has(e.target));
  return { ...out, conflicts, automatic_inference: false };
}
