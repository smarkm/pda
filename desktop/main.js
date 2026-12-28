const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron');
const { spawn } = require('child_process');
const path = require('path'), readline = require('readline');
const root = path.join(__dirname, '..');
let engine, win, origin, quitting = false, log = '';

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { win?.show(); win?.focus(); });
  app.whenReady().then(start);
}

function start() {
  engine = spawn(process.env.PDA_PYTHON || path.join(root, '.venv/bin/python'), ['-m', 'pda', '--child'], { cwd: root, stdio: ['pipe', 'pipe', 'pipe'] });
  engine.on('error', e => fail(e.message));
  engine.stderr.on('data', d => { process.stderr.write(d); log = (log + d).slice(-1500); });
  engine.on('exit', () => { if (!quitting) fail(log || '引擎意外退出'); });
  readline.createInterface({ input: engine.stdout }).on('line', l => { if (l.startsWith('READY ')) open(l.slice(6)); });
}
function fail(msg) { quitting = true; dialog.showErrorBox('PDA 没能启动', msg); app.quit(); }

function open(url) {
  origin = new URL(url).origin;
  win = new BrowserWindow({ width: 1240, height: 820, minWidth: 640, minHeight: 480, titleBarStyle: 'hiddenInset',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true, nodeIntegration: false } });
  // 应用窗口只显示自己的界面；外部链接一律交给系统浏览器
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https?:\/\//i.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  win.webContents.on('will-navigate', (e, u) => { if (new URL(u).origin !== origin) e.preventDefault(); });
  // 关窗口只是隐藏，定时任务继续跑；⌘Q 才真正退出
  win.on('close', e => { if (process.platform === 'darwin' && !quitting) { e.preventDefault(); win.hide(); } });
  win.loadURL(url);
}
ipcMain.handle('pick-folder', async (e, current) => {
  if (new URL(e.senderFrame.url).origin !== origin) return null;
  const r = await dialog.showOpenDialog(win, { defaultPath: current, properties: ['openDirectory', 'createDirectory'] });
  return r.canceled ? null : r.filePaths[0];
});
app.on('activate', () => win?.show());
app.on('window-all-closed', () => app.quit());
app.on('before-quit', () => { quitting = true; engine?.stdin.end(); });
