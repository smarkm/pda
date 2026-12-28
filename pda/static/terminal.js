// 终端面板。只有桌面窗口里有；浏览器模式没有，避免把 shell 暴露到网络接口上。
(() => {
  const T = window.desktop?.term; if (!T) return;
  const $ = s => document.querySelector(s), panel = $('#term'), tabs = $('#ttabs'), views = $('#tviews');
  const all = new Map(), early = new Map(); let active = null, ready = false;
  $('#showterm').hidden = false;

  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const theme = () => { const dark = matchMedia('(prefers-color-scheme: dark)').matches; return { background: css('--bg'), foreground: css('--ink'), cursor: css('--acc'), cursorAccent: css('--bg'), selectionBackground: dark ? '#3b5a56' : '#bfe0db',
    ...(dark ? {} : { black: '#1a2022', red: '#b3261e', green: '#1a7f37', yellow: '#8a6100', blue: '#0b57b7', magenta: '#8b3fa8', cyan: '#0b6b75', white: '#667175', brightBlack: '#667175', brightRed: '#c9372c', brightGreen: '#1f8a3f', brightYellow: '#946800', brightBlue: '#1766cc', brightMagenta: '#9a4db8', brightCyan: '#0f7986', brightWhite: '#1a2022' }) }; };
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { for (const t of all.values()) t.x.options.theme = theme(); });

  const toggleKey = e => e.ctrlKey && !e.metaKey && !e.altKey && e.code === 'Backquote';
  function add({ id, cwd, history }) {
    const x = new Terminal({ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace', fontSize: 13, scrollback: 8000, cursorBlink: true, macOptionIsMeta: true, theme: theme() });
    const fit = new FitAddon.FitAddon(); x.loadAddon(fit); x.attachCustomKeyEventHandler(e => !toggleKey(e));
    const view = document.createElement('div'), tab = document.createElement('div'), name = document.createElement('button'), close = document.createElement('button');
    view.className = 'tview'; tab.className = 'ttab'; name.textContent = cwd.split('/').filter(Boolean).pop() || '/'; name.title = cwd; close.textContent = '✕'; close.setAttribute('aria-label', '关闭终端');
    tab.append(name, close); tabs.append(tab); views.append(view); view.hidden = true;
    const t = { id, x, fit, view, tab, live: !history?.length }; all.set(id, t);
    x.open(view);
    // 打开的瞬间就到达的输出
    for (const d of early.get(id) || []) x.write(d, () => T.ack(id, d.length)); early.delete(id);
    // 回放历史时，终端对旧查询的自动应答不能再发给 shell
    if (history?.length) x.write(history, () => { t.live = true; });
    x.onData(d => { if (t.live) T.write(id, d); });
    x.onResize(({ cols, rows }) => T.resize(id, cols, rows));
    name.onclick = () => select(id);
    close.onclick = async () => { if (await T.busy(id) && !confirm('里面还有程序在跑，要关掉吗？')) return; T.close(id); };
    return t;
  }
  function fitNow() { const t = all.get(active); if (t && !panel.hidden) try { t.fit.fit(); } catch {} }
  function select(id) {
    active = id; for (const t of all.values()) { t.view.hidden = t.id !== id; t.tab.classList.toggle('on', t.id === id); }
    sessionStorage.term = id; fitNow(); all.get(id)?.x.focus();
  }
  let opening = false;
  async function create() {
    if (opening) return; opening = true;
    try { panel.hidden = false; select(add(await T.open({ cwd: window.currentFolder(), cols: 100, rows: 20 })).id); }
    catch (e) { panel.hidden = !all.size; window.toast(e.message.replace(/^Error invoking.*?Error: /, '')); }
    opening = false; remember();
  }
  const remember = () => { sessionStorage.termOpen = panel.hidden ? '' : '1'; $('#showterm').setAttribute('aria-expanded', !panel.hidden); };
  async function toggle() {
    if (!panel.hidden) { panel.hidden = true; remember(); $('#input').focus(); return; }
    if (!all.size) return create();
    panel.hidden = false; remember(); select(all.has(active) ? active : [...all.keys()].pop());
  }

  T.onData((id, d) => { const t = all.get(id); if (t) t.x.write(d, () => T.ack(id, d.length)); else if (ready) { if (!early.has(id)) early.set(id, []); early.get(id).push(d); } });
  T.onExit(id => {
    const t = all.get(id); if (!t) return;
    t.x.dispose(); t.view.remove(); t.tab.remove(); all.delete(id);
    if (!all.size) { active = null; panel.hidden = true; remember(); $('#input').focus(); } else if (active === id) select([...all.keys()].pop());
  });

  $('#showterm').onclick = toggle; $('#tnew').onclick = create; $('#thide').onclick = toggle;
  document.addEventListener('keydown', e => { if (toggleKey(e)) { e.preventDefault(); toggle(); } });
  const setH = h => { panel.style.height = Math.min(Math.max(h, 120), innerHeight - 260) + 'px'; };
  $('#tgrip').onpointerdown = e => {
    e.preventDefault(); const g = e.target, y = e.clientY, h = panel.offsetHeight; g.setPointerCapture(e.pointerId);
    g.onpointermove = m => setH(h + y - m.clientY); g.onpointerup = () => { g.onpointermove = g.onpointerup = null; sessionStorage.termH = panel.offsetHeight; };
  };
  setH(Number(sessionStorage.termH) || 280);
  new ResizeObserver(fitNow).observe(views);

  // 引擎重启会重新载入页面：原来在终端里打字的，焦点要还给终端
  const hadFocus = !!sessionStorage.termFocus;
  document.addEventListener('focusin', e => { sessionStorage.termFocus = panel.contains(e.target) ? '1' : ''; });
  window.restoreFocus = () => { const t = all.get(active); if (hadFocus && t && !panel.hidden) t.x.focus(); else $('#input').focus(); };
  T.list().then(list => {
    ready = true; list.forEach(add); if (!list.length) return remember();
    panel.hidden = !sessionStorage.termOpen; remember();
    const want = Number(sessionStorage.term); select(all.has(want) ? want : list.at(-1).id); window.restoreFocus();
  });
})();
