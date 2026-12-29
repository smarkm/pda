// 管理终端。终端挂在桌面外壳上，引擎重启、界面刷新都不影响它们。
const { spawn } = require('child_process');
const fs = require('fs'), path = require('path');
const KEEP = 400_000;        // 每个终端留多少字节的历史，供界面刷新后恢复
const HIGH = 1_000_000;      // 界面来不及显示时先暂停读取，避免卡死

module.exports = function terminals({ ipcMain, allowed, send, python, env }) {
  const all = new Map(); let next = 1;
  const frame = (t, type, body) => { if (!t.proc.stdin.writable) return; const h = Buffer.alloc(5); h.write(type); h.writeUInt32BE(body.length, 1); t.proc.stdin.write(Buffer.concat([h, body])); };
  const size = (c, r) => [Math.min(Math.max(c | 0, 2), 500), Math.min(Math.max(r | 0, 1), 300)];

  function open({ cwd, cols, rows }) {
    if (!path.isAbsolute(cwd || '') || !fs.existsSync(cwd) || !fs.statSync(cwd).isDirectory()) throw new Error($t('文件夹不存在：') + cwd);
    const id = next++, proc = spawn(python, ['-I', path.join(__dirname, 'ptyhost.py'), cwd, ...size(cols, rows).map(String)], { env: env(), stdio: ['pipe', 'pipe', 'pipe', 'pipe'] });
    const t = { id, cwd, proc, chunks: [], kept: 0, waiting: 0, busy: false };
    all.set(id, t);
    const push = d => {
      t.chunks.push(d); t.kept += d.length;
      while (t.kept > KEEP && t.chunks.length > 1) t.kept -= t.chunks.shift().length;
      t.waiting += d.length; if (t.waiting > HIGH) proc.stdout.pause();
      send('term-data', id, d);
    };
    proc.stdin.on('error', () => {});
    proc.stdout.on('data', push); proc.stderr.on('data', push);
    proc.stdio[3].on('data', d => { t.busy = String(d).trim().endsWith('1'); });
    let ended = false;
    const end = () => { if (ended) return; ended = true; all.delete(id); send('term-exit', id); };
    proc.on('error', end); proc.on('close', end);
    return { id, cwd };
  }
  const on = (name, f) => ipcMain.handle('term-' + name, (e, ...a) => { if (!allowed(e)) throw new Error('forbidden'); return f(...a); });
  const get = (id, f) => { const t = all.get(id); if (t) return f(t); };
  on('open', open);
  on('list', () => [...all.values()].map(t => { t.waiting = 0; t.proc.stdout.resume(); return { id: t.id, cwd: t.cwd, history: Buffer.concat(t.chunks) }; }));
  on('write', (id, s) => get(id, t => frame(t, 'd', Buffer.from(String(s)))));
  on('resize', (id, c, r) => get(id, t => frame(t, 'r', Buffer.from(JSON.stringify(size(c, r))))));
  on('ack', (id, n) => get(id, t => { t.waiting = Math.max(0, t.waiting - n); if (t.waiting < HIGH / 2) t.proc.stdout.resume(); }));
  on('busy', id => get(id, t => t.busy) || false);
  on('close', id => get(id, t => { t.proc.stdout.resume(); t.proc.stdin.end(); }));
  return { count: () => all.size, busy: () => [...all.values()].filter(t => t.busy).length, closeAll: () => { for (const t of all.values()) t.proc.stdin.end(); } };
};
