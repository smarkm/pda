const { app, BrowserWindow, Menu, Notification, dialog, globalShortcut, ipcMain, session, shell, systemPreferences } = require('electron');
const { spawn, execFile } = require('child_process');
const crypto = require('crypto'), fs = require('fs'), path = require('path'), readline = require('readline'), vm = require('vm');

// 两种跑法：平时直接跑仓库里的代码；独立安装包（make-dmg.command 打的）自带 Python 和代码，都在 Resources 里，不能改也不用盯着
const own = path.join(process.resourcesPath || '', 'python/bin/python3'), packed = path.join(__dirname, '../..') === process.resourcesPath && fs.existsSync(own);
const root = path.join(__dirname, '..');
const python = process.env.PDA_PYTHON || (packed ? own : path.join(root, '.venv/bin/python'));
const FLAGS = packed ? ['-E', '-s', '-B'] : [];      // 自带的 Python 不受用户环境影响，也不往应用里写文件
const RESTART = 75;                     // 引擎按要求退出、等着被重新拉起时的退出码
let engine = null, win = null, origin = null, port = 0, env = process.env;
const fromUI = e => { try { return !!origin && new URL(e.senderFrame.url).origin === origin; } catch { return false; } };
// 界面语言：设置页写在 ~/.pda/lang，每次用时再读，换了语言不用重开
const home = process.env.PDA_HOME || path.join(app.getPath('home'), '.pda'), makeText = require('../pda/static/i18n.js');
const MAC = process.platform === 'darwin'; let words = { id: 'zh-CN', $t: makeText({}, MAC).$t };
globalThis.$t = (...a) => {
  let id = 'zh-CN'; try { id = fs.readFileSync(path.join(home, 'lang'), 'utf8').trim(); } catch {}
  if (id !== words.id) { let d = {}; try { if (/^[A-Za-z-]{2,10}$/.test(id)) d = JSON.parse(fs.readFileSync(path.join(root, 'pda/static/lang', id + '.json'), 'utf8')); } catch {} words = { id, $t: makeText(d, MAC).$t }; }
  return words.$t(...a);
};
const terms = require('./terminal.js')({ ipcMain, python, allowed: fromUI, env: () => env, send: (...a) => { if (win && !win.isDestroyed()) win.webContents.send(...a); } });
const hash = () => { try { return new URL(win.webContents.getURL()).hash.slice(1); } catch { return ''; } };
const notices = require('./notify.js')({
  Notification, bounce: () => app.dock?.bounce('informational'),
  looking: id => !!win && !win.isDestroyed() && win.isVisible() && !win.isMinimized() && win.isFocused() && hash() === id,
  open: id => { if (win?.isMinimized()) win.restore(); show(); app.focus({ steal: true }); if (id) win?.webContents.send('open-session', id); },
});
let voiceAsked = false;      // 界面还没准备好时按了快捷键，准备好再开
const hotkey = require('./hotkey.js')({ globalShortcut, python: () => python, home, mac: MAC, note: (...a) => note(...a), fire: () => { if (uiReady && win) win.webContents.send('voice-key'); else { voiceAsked = true; show(); } } });
let quitting = false, relaunch = false, log = '';

// ---- 日志：~/.pda/logs/desktop.log，设置里可以看 ----
const logFile = path.join(home, 'logs/desktop.log');
function note(level, text) {
  try {
    fs.mkdirSync(path.dirname(logFile), { recursive: true });
    try { if (fs.statSync(logFile).size > 2e6) fs.renameSync(logFile, logFile + '.1'); } catch {}
    const d = new Date(), t = new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19).replace('T', ' ');
    fs.appendFileSync(logFile, `${t} ${level} ${String(text).replace(/([?&]token=)[^&\s"']+/g, '$1•••')}\n`);
  } catch {}
}
process.on('uncaughtException', e => { note('ERROR', e.stack || e); console.error(e); });
process.on('unhandledRejection', e => { note('ERROR', e?.stack || e); console.error(e); });
let beat = Date.now(); setInterval(() => { const gap = Date.now() - beat - 1000; beat = Date.now(); if (gap > 3000 && gap < 600000) note('WARNING', $t`外壳卡住了 ${Math.round(gap / 1000)} 秒（电脑睡眠也会这样）`); }, 1000).unref?.();

// 重开整个应用。macOS 按应用放行局域网和麦克风，app.relaunch() 拉起来的进程可能不被认成同一个应用，
// 结果连不上局域网里的模型。所以等自己退干净后，用 open 走系统正常的打开流程，和点 Dock 一样
const WAIT_OPEN = 'n=0; while kill -0 "$1" 2>/dev/null && [ $n -lt 100 ]; do sleep 0.1; n=$((n+1)); done; exec "$3" "$2"';
function reopen() {
  // PDA.app 开着的时候可能被挪到别的文件夹，找现在的位置
  const here = path.resolve(process.execPath, '../../..'), bundle = [here, '/Applications/PDA.app', path.join(app.getPath('home'), 'Applications/PDA.app')].find(p => fs.existsSync(p)) || here;
  note('INFO', $t('重开应用：') + bundle);
  if (process.platform === 'darwin' && path.basename(here) === 'PDA.app') spawn('/bin/sh', ['-c', WAIT_OPEN, 'pda', String(process.pid), bundle, '/usr/bin/open'], { detached: true, stdio: 'ignore', cwd: '/' }).unref();
  else app.relaunch();      // 从 start.command 启动的
  app.exit();
}

app.setName('PDA');
// Linux：朗读要显式打开系统语音引擎；默认菜单里的 Ctrl+W、Ctrl+R 会和终端抢键，去掉
if (process.platform === 'linux') { app.commandLine.appendSwitch('enable-speech-dispatcher'); Menu.setApplicationMenu(null); }
// 从访达或文件管理器用 PDA 打开的文件：界面准备好了再交过去
let waiting = [], uiReady = false;
function openFiles(paths) {
  for (const p of paths) { try { waiting.push({ path: fs.realpathSync(p), dir: fs.statSync(p).isDirectory() }); } catch { note('WARNING', $t`打不开文件：${p}`); } }
  if (!waiting.length) return; if (win?.isMinimized()) win.restore(); show(); if (app.isReady()) app.focus({ steal: true }); handOver();
}
function handOver() { if (!uiReady || !win || !waiting.length) return; const all = waiting; waiting = []; for (const f of all.slice(0, 20)) win.webContents.send('open-file', f); }
const given = (argv, cwd) => argv.slice(1).filter(a => a && !a.startsWith('-')).map(a => path.resolve(cwd, a)).filter(p => p !== __dirname && p !== app.getAppPath() && p !== root && fs.existsSync(p));
app.on('open-file', (e, p) => { e.preventDefault(); openFiles([p]); });      // macOS；可能在启动完成之前就来
if (!app.requestSingleInstanceLock()) app.quit();
else {
  if (!MAC) openFiles(given(process.argv, process.cwd()));
  app.on('second-instance', (_, argv, cwd) => { show(); if (!MAC) openFiles(given(argv, cwd)); });
  app.whenReady().then(async () => {
    note('INFO', $t`启动，Electron ${process.versions.electron}，${process.execPath}`);
    env = { ...process.env, PATH: await loginPath() };
    if (!fs.existsSync(python)) return failed($t('还没安装依赖。请在终端里进入仓库运行一次：bash start.sh'));
    // 网页权限：只有自己的界面能用麦克风（不含摄像头）和剪贴板，其余一律不给
    const ours = u => { try { return !!origin && new URL(u).origin === origin; } catch { return false; } }, plain = p => ['clipboard-read', 'clipboard-sanitized-write', 'fullscreen'].includes(p);
    session.defaultSession.setPermissionCheckHandler((_, p, from, d) => ours(from) && (plain(p) || (p === 'media' && d.mediaType === 'audio')));
    session.defaultSession.setPermissionRequestHandler(async (wc, p, ok, d) => {
      if (!ours(d.requestingUrl || wc.getURL())) return ok(false);
      if (p !== 'media') return ok(plain(p));
      if ((d.mediaTypes || []).some(t => t !== 'audio')) return ok(false);
      ok(process.platform !== 'darwin' || await systemPreferences.askForMediaAccess('microphone').catch(() => false));
    });
    try { app.dock?.setIcon(path.join(root, 'assets/logo/pda-icon-1024.png')); } catch (e) { console.error(e); }      // 换 logo 后，运行时就能看到新图标，不必重新生成 PDA.app
    hotkey.start();
    if (packed) return start();
    watch();
    enqueue(async () => { if (await installDeps()) start(); });
  });
}

function show() { if (win) { win.show(); win.focus(); } }
const run = (cmd, args, timeout) => new Promise(ok => execFile(cmd, args, { cwd: root, env, timeout, maxBuffer: 1e7 }, (err, out, errOut) => ok({ err, out, text: (errOut || err?.message || '').trim().slice(-2500) })));

// 从 Dock 启动时 PATH 只有系统目录，要从登录 shell 里取，否则找不到 npx、uv、ollama 等命令
async function loginPath() {
  const { out } = await run(process.env.SHELL || (MAC ? '/bin/zsh' : '/bin/bash'), ['-ilc', 'printf "\\n__PDA__%s\\n" "$PATH"'], 8000);
  return /__PDA__(.+)/.exec(out || '')?.[1] || (MAC ? `/opt/homebrew/bin:/usr/local/bin:${process.env.PATH}` : process.env.PATH);
}

async function installDeps() {
  const want = path.join(root, 'requirements.txt'), done = path.join(root, '.venv/installed.txt');
  if (process.env.PDA_PYTHON || (fs.existsSync(done) && fs.readFileSync(want).equals(fs.readFileSync(done)))) return true;
  tell($t('正在安装 Python 依赖…'));
  const r = await run(python, ['-m', 'pip', 'install', '-q', '-r', 'requirements.txt'], 900000);
  if (r.err) { trouble($t('依赖没装上'), r.text); return false; }
  fs.copyFileSync(want, done);
  return true;
}

// ---- 引擎 ----
function start() {
  log = '';
  const e = engine = spawn(python, [...FLAGS, '-m', 'pda', '--child', '--port', String(port)], { cwd: root, env: packed ? { ...env, PDA_PACKED: '1' } : env, stdio: ['pipe', 'pipe', 'pipe'] });
  e.stdin.on('error', () => {});
  e.stderr.on('data', d => { process.stderr.write(d); log = (log + d).slice(-2500); });
  e.on('error', x => { log = x.message; ended(null); });
  e.on('close', ended);
  readline.createInterface({ input: e.stdout }).on('line', l => {
    if (l.startsWith('READY ')) open(l.slice(6));
    else if (l.startsWith('NOTIFY ')) try { notices.show(JSON.parse(l.slice(7))); } catch (x) { console.error(x); }
  });
  function ended(code) {
    if (engine !== e) return;
    engine = null;
    if (quitting) return;
    note(code === RESTART ? 'INFO' : 'ERROR', code === RESTART ? $t('引擎按要求重启') : $t`引擎意外退出（${code}）\n${log}`);
    if (code !== RESTART) return failed(log || $t`引擎意外退出（${code}）`);
    if (relaunch) { quitting = true; reopen(); } else start();
  }
}

function window_() {
  if (win) return win;
  win = new BrowserWindow({ width: 1240, height: 820, minWidth: 640, minHeight: 480, ...(MAC ? { titleBarStyle: 'hiddenInset' } : { autoHideMenuBar: true, icon: path.join(root, 'assets/logo/pda-icon-1024.png') }),
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true, nodeIntegration: false } });
  // 应用窗口只显示自己的界面；外部链接一律交给系统浏览器
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https?:\/\//i.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  win.webContents.on('will-navigate', (e, u) => { if (new URL(u).origin !== origin) e.preventDefault(); });
  win.webContents.on('console-message', e => { if (e.level === 'error' && !/^ResizeObserver loop/.test(e.message)) note('ERROR', $t`界面：${e.message}（${path.basename(String(e.sourceId || '').split('?')[0])}:${e.lineNumber}）`); });
  win.webContents.on('render-process-gone', (_, d) => note('ERROR', $t('界面进程退出：') + d.reason)); win.on('unresponsive', () => note('WARNING', $t('界面没有响应'))); win.on('responsive', () => note('INFO', $t('界面恢复响应')));
  win.webContents.on('did-start-navigation', d => { if (d.isMainFrame && !d.isSameDocument) uiReady = false; });
  for (const x of ['enter', 'leave']) win.on(x + '-full-screen', () => win.webContents.send('full', x === 'enter'));      // 全屏时没有红黄绿按钮，界面不用让位置
  win.on('focus', () => notices.close(hash()));      // 已经看到了，收起通知
  // 关窗口只是隐藏，定时任务继续跑；⌘Q 才真正退出
  win.on('close', e => { if (process.platform === 'darwin' && !quitting) { e.preventDefault(); win.hide(); } });
  return win;
}
let lastHash = '';
function open(url) {
  const u = new URL(url), w = window_(), now = w.webContents.getURL();
  if (now.startsWith('http')) lastHash = new URL(now).hash;      // 重启后回到原来的对话
  origin = u.origin; port = Number(u.port); u.hash = lastHash;
  w.loadURL(u.href);
}
function failed(msg) {
  const w = window_(), now = w.webContents.getURL(), safe = String(msg).replace(/[&<>]/g, c => `&#${c.charCodeAt(0)};`);
  if (now.startsWith('http')) lastHash = new URL(now).hash;
  w.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(`<meta charset="utf-8"><meta name="color-scheme" content="light dark"><body style="font:15px/1.6 -apple-system,sans-serif;max-width:760px;margin:12vh auto;padding:0 24px"><h2>${$t('PDA 没能启动')}</h2><p>${packed ? $t('请按 ⌘Q 退出后重新打开。如果刚改过 ~/.pda/config.yaml，先检查一下。') : $t('改好代码保存后会自动重试。改的是 ~/.pda/config.yaml 的话，请退出后重新打开。')}</p><pre style="white-space:pre-wrap;overflow-wrap:anywhere;font-size:12.5px">${safe}</pre>`));
}
let warned = false;
const tell = text => win?.webContents.send('status', text);
function trouble(title, detail) {
  if (!engine) return failed(`${title}\n\n${detail}`);
  note('WARNING', `${title}\n${detail}`);
  if (warned) return;                   // 已经有一个提示开着，不重复弹
  warned = true;
  dialog.showMessageBox(win, { type: 'warning', message: title, detail: $t`先继续用旧版，改好保存后会再试。\n\n${detail}` }).finally(() => { warned = false; });
}

// ---- 代码改动 → 自动重启 ----
let snap, queue = Promise.resolve(), timer;
const enqueue = f => { queue = queue.then(f).catch(e => console.error(e)); };
function snapshot() {
  const out = new Map();
  const add = f => { try { out.set(path.relative(root, f), crypto.createHash('sha1').update(fs.readFileSync(f)).digest('hex')); } catch {} };
  const walk = d => { for (const x of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, x.name); if (x.isDirectory()) { if (x.name !== '__pycache__') walk(p); } else if (/\.(py|yaml|js|css|html)$/.test(x.name)) add(p); } };
  walk(path.join(root, 'pda'));
  for (const f of ['requirements.txt', 'desktop/main.js', 'desktop/preload.js', 'desktop/terminal.js', 'desktop/notify.js', 'desktop/hotkey.js', 'desktop/hotkey.py']) add(path.join(root, f));
  return out;
}
function watch() {
  snap = snapshot();
  const poke = () => { clearTimeout(timer); timer = setTimeout(() => enqueue(changed), 700); };
  fs.watch(path.join(root, 'pda'), { recursive: true }, poke);
  fs.watch(path.join(root, 'desktop'), poke);
  fs.watch(root, (_, f) => { if (f === 'requirements.txt') poke(); });
}
async function changed() {
  const next = snapshot(), files = [...new Set([...snap.keys(), ...next.keys()])].filter(f => snap.get(f) !== next.get(f));
  snap = next;
  if (!files.length) return;
  note('INFO', $t('代码有改动：') + files.slice(0, 8).join($t('、')) + (files.length > 8 ? $t` 等 ${files.length} 个` : ''));
  const has = re => files.some(f => re.test(f));
  const shellChanged = has(/^desktop\//), pyChanged = has(/\.(py|yaml)$|^requirements/);
  if (!shellChanged && !pyChanged && engine) { win?.webContents.reloadIgnoringCache(); return; }

  // 先确认新代码能加载，再动正在用的旧版
  if (shellChanged) {
    try { for (const f of ['main.js', 'preload.js', 'terminal.js', 'notify.js', 'hotkey.js']) new vm.Script(`(function(){${fs.readFileSync(path.join(__dirname, f), 'utf8')}\n})`, { filename: f }); }
    catch (e) { return trouble($t('新代码有错，没有重启'), e.stack.split('\n').slice(0, 5).join('\n')); }
    relaunch = true;
  }
  if (has(/^requirements/) && !await installDeps()) return;
  if (shellChanged && terms.count()) {      // 重开应用会关掉终端，先问
    const { response } = await dialog.showMessageBox(win, { type: 'question', message: $t('外壳代码有更新，要重开 PDA 吗？'), detail: $t`重开会关掉 ${terms.count()} 个终端。选「稍后」的话，下次打开时生效。`, buttons: [$t('重开'), $t('稍后')], defaultId: 1, cancelId: 1 });
    if (response !== 0) { relaunch = false; if (!pyChanged) return; }
  }
  const r = await run(python, ['-c', 'import pda.server'], 90000);
  if (r.err) return trouble($t('新代码有错，没有重启'), r.text);
  if (engine) { tell($t('代码有更新，空闲时自动重启')); engine.stdin.write('restart\n'); }
  else if (relaunch) { quitting = true; reopen(); }
  else start();
}

ipcMain.handle('pick-folder', async (e, current) => {
  if (!fromUI(e)) return null;
  if (process.platform === 'darwin' && !fs.existsSync(process.execPath)) { note('WARNING', $t('PDA.app 在运行时被挪走了：') + process.execPath); throw new Error($t('PDA.app 刚被挪动或重新生成过，请按 ⌘Q 退出再打开')); }
  const t = Date.now(), r = await dialog.showOpenDialog(win, { defaultPath: current, properties: ['openDirectory', 'createDirectory'] });
  note('INFO', $t`系统的选文件夹窗口：${r.canceled ? $t('取消') : $t('选好了')}，${Math.round((Date.now() - t) / 1000)} 秒`);
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle('reveal', (e, p) => { if (fromUI(e) && path.isAbsolute(String(p)) && fs.existsSync(p)) shell.showItemInFolder(p); });
// 用系统默认的应用打开。打开就等于运行的（脚本、程序、安装包），只在访达里显示：文件可能是助手写的，双击不该直接执行
const RUNS = /\.(app|command|tool|sh|bash|zsh|fish|csh|py|pyw|pl|rb|php|js|mjs|cjs|jar|scpt|scptd|applescript|workflow|action|terminal|pkg|mpkg|dmg|prefpane|kext|mobileconfig|webloc|inetloc|fileloc|url|exe|msi|bat|cmd|com|ps1|vbs|lnk|scr|desktop|appimage|deb|rpm|run)$/i;
const PLAIN = /\.(mp4|m4v|mov|mkv|webm|avi|mp3|m4a|wav|aac|flac|ogg|png|jpe?g|gif|webp|heic|tiff?|bmp|svg|pdf|docx?|xlsx?|pptx?|key|pages|numbers|odt|ods|odp|csv|tsv|txt|md|rtf|epub|psd|ai|sketch|fig|srt|vtt)$/i;      // 从移动硬盘拷来的常带着执行权限，不算程序
ipcMain.handle('open-file', async (e, p) => {
  if (!fromUI(e) || !path.isAbsolute(String(p))) return 'missing';
  let real, st; try { real = fs.realpathSync(p); st = fs.statSync(real); } catch { return 'missing'; }
  if (!st.isFile() || RUNS.test(real) || RUNS.test(p) || (!PLAIN.test(real) && st.mode & 0o111)) { shell.showItemInFolder(p); return 'runs'; }
  const bad = await shell.openPath(real); if (bad) note('WARNING', $t`打不开文件：${bad}`); return bad ? 'noapp' : '';
});
// 用户在文件树里删除：移到废纸篓，可以找回。返回没删掉的
ipcMain.handle('trash', async (e, paths) => {
  if (!fromUI(e) || !Array.isArray(paths)) return [];
  const failed = [];
  for (const p of paths.map(String)) {
    const clean = path.normalize(p).replace(/\/$/, '');
    try {
      if (!path.isAbsolute(clean) || app.getPath('home').startsWith(clean)) throw new Error($t('不能删除这个位置'));
      await shell.trashItem(clean);
    } catch (x) { failed.push({ path: p, error: x.message }); }
  }
  return failed;
});
ipcMain.handle('is-full', e => fromUI(e) && !!win?.isFullScreen());
ipcMain.on('ui-ready', e => { if (fromUI(e)) { uiReady = true; handOver(); if (voiceAsked) { voiceAsked = false; win.webContents.send('voice-key'); } } });
ipcMain.on('seen', (e, id) => { if (fromUI(e) && win?.isFocused()) notices.close(String(id)); });
ipcMain.handle('hotkey', (e, v) => !fromUI(e) ? null : v === undefined ? hotkey.get() : hotkey.set(String(v)));
ipcMain.handle('front', e => { if (!fromUI(e)) return; if (win?.isMinimized()) win.restore(); show(); app.focus({ steal: true }); });
ipcMain.handle('notify-test', e => fromUI(e) ? notices.test() : '');
ipcMain.on('badge', (e, n) => { if (fromUI(e) && process.platform === 'darwin') app.dock.setBadge(n > 0 ? String(Math.min(n | 0, 99)) : ''); });
app.on('activate', show);
app.on('window-all-closed', () => app.quit());
app.on('before-quit', e => {
  const n = quitting ? 0 : terms.busy();
  if (n && dialog.showMessageBoxSync(win, { type: 'question', message: $t`还有 ${n} 个终端在跑程序，要退出吗？`, buttons: [$t('退出'), $t('取消')], defaultId: 1, cancelId: 1 }) !== 0) return e.preventDefault();
  quitting = true; engine?.stdin.end(); terms.closeAll(); hotkey.stop();
});
