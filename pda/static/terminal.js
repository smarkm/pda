// 终端面板。只有桌面窗口里有；浏览器模式没有，避免把 shell 暴露到网络接口上。
(() => {
  const T = window.desktop?.term; if (!T) return;
  const $ = s => document.querySelector(s), panel = $('#term'), views = $('#tviews'), maxBtn = $('#tmax');
  const all = new Map(), early = new Map(); let ready = false;
  $('#showterm').hidden = false;

  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const theme = () => { const dark = matchMedia('(prefers-color-scheme: dark)').matches; return { background: css('--bg'), foreground: css('--ink'), cursor: css('--acc'), cursorAccent: css('--bg'), selectionBackground: dark ? '#3b5a56' : '#bfe0db',
    ...(dark ? {} : { black: '#1a2022', red: '#b3261e', green: '#1a7f37', yellow: '#8a6100', blue: '#0b57b7', magenta: '#8b3fa8', cyan: '#0b6b75', white: '#667175', brightBlack: '#667175', brightRed: '#c9372c', brightGreen: '#1f8a3f', brightYellow: '#946800', brightBlue: '#1766cc', brightMagenta: '#9a4db8', brightCyan: '#0f7986', brightWhite: '#1a2022' }) }; };
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { for (const t of all.values()) t.x.options.theme = theme(); });

  // ---- 布局：一棵树。叶子是一组标签 { t: [终端 id], a: 正在看的 }，枝是 { d: 'row' 左右 | 'col' 上下, k: [子项], s: [各占多少] } ----
  let tree = { t: [], a: null }, cur = tree;      // cur：正在用的那一组
  const leaves = (n = tree) => n.t ? [n] : n.k.flatMap(leaves), home = id => leaves().find(l => l.t.includes(id));
  const branch = (x, n = tree) => { if (n.t) return null; if (n.k.includes(x)) return n; for (const k of n.k) { const b = branch(x, k); if (b) return b; } return null; };
  // 去掉空的组；只剩一个子项的枝、方向相同的嵌套都合并掉
  function tidy(n) {
    if (n.t) return n.t.length ? n : null; const k = [], s = [];
    n.k.forEach((x, i) => { const y = tidy(x); if (!y) return; if (y.k && y.d === n.d) { const all = y.s.reduce((a, b) => a + b, 0); y.k.forEach((z, j) => { k.push(z); s.push(n.s[i] * y.s[j] / all); }); } else { k.push(y); s.push(n.s[i]); } });
    n.k = k; n.s = s; return !k.length ? null : k.length === 1 ? k[0] : n;
  }
  function settle() { tree = tidy(tree) || { t: [], a: null }; if (!leaves().includes(cur)) cur = leaves()[0]; for (const l of leaves()) if (!l.t.includes(l.a)) l.a = l.t.at(-1) ?? null; }
  function pluck(id) { const l = home(id); if (!l) return; const i = l.t.indexOf(id); l.t.splice(i, 1); if (l.a === id) l.a = l.t[Math.min(i, l.t.length - 1)] ?? null; }
  // 把一组放到另一组的旁边
  function beside(leaf, near, side) {
    const d = side === 'left' || side === 'right' ? 'row' : 'col', after = side === 'right' || side === 'bottom', up = branch(near);
    if (up?.d === d) { const i = up.k.indexOf(near), half = up.s[i] / 2; up.s[i] = half; up.k.splice(i + after, 0, leaf); up.s.splice(i + after, 0, half); }
    else { const n = { d, k: after ? [near, leaf] : [leaf, near], s: [1, 1] }; if (up) up.k[up.k.indexOf(near)] = n; else tree = n; }
    if (d === 'col' && !panel.classList.contains('max')) { const rows = n => n.t ? 1 : n.d === 'col' ? n.k.reduce((a, k) => a + rows(k), 0) : Math.max(...n.k.map(rows)); setH(Math.max(panel.offsetHeight, rows(tree) * 130)); }      // 上下分屏后太挤，就把面板拉高
  }
  function move(id, to, side, at) {
    const from = home(id); if (side !== 'mid' && from === to && from.t.length < 2) return;
    if (side === 'mid') { const i = from === to ? from.t.indexOf(id) : -1; let n = at ?? to.t.length; if (i >= 0 && i < n) n--; pluck(id); to.t.splice(n, 0, id); to.a = id; cur = to; }
    else { pluck(id); const l = { t: [id], a: id }; beside(l, to, side); cur = l; }
    settle(); draw(); all.get(id)?.x.focus();
  }

  const toggleKey = e => e.ctrlKey && !e.metaKey && !e.altKey && e.code === 'Backquote', mac = /Mac/.test(navigator.platform);
  // ⌘D 左右分屏，⇧⌘D 上下分屏，⌥⌘ 方向键换到旁边那个
  const paneKey = e => { if (mac ? !e.metaKey || e.ctrlKey : !(e.ctrlKey && e.altKey)) return null; if (e.code === 'KeyD' && (!mac || !e.altKey)) return e.shiftKey ? 'bottom' : 'right'; return e.altKey && /^Arrow/.test(e.key) ? e.key : null; };
  // 不是 Mac 时，终端里 Ctrl+C 要留给程序，复制粘贴按惯例用 Ctrl+Shift+C / V
  const clip = (e, x) => {
    if (mac || !e.ctrlKey || !e.shiftKey || e.altKey || !['KeyC', 'KeyV'].includes(e.code)) return false;
    e.preventDefault(); if (e.type === 'keydown') (e.code === 'KeyC' ? navigator.clipboard.writeText(x.getSelection()) : navigator.clipboard.readText().then(t => x.paste(t))).catch(() => { });
    return true;
  };
  const maxKey = e => (mac ? e.metaKey && !e.ctrlKey : e.ctrlKey) && e.shiftKey && !e.altKey && e.key === 'Enter';
  // 放大：铺满整个应用窗口。Esc 要留给 vim 之类的程序，所以用按钮、双击标签栏或快捷键还原
  function maximize(on = !panel.classList.contains('max')) {
    panel.classList.toggle('max', on); sessionStorage.termMax = on ? '1' : ''; const b = maxBtn, k = mac ? '⇧⌘↩' : 'Ctrl+Shift+Enter'; b.title = on ? $t`还原（${k}）` : $t`铺满窗口（${k}）`; b.setAttribute('aria-label', b.title); b.setAttribute('aria-pressed', String(on));
    b.firstChild.innerHTML = on ? '<path d="M8 3v5H3M12 17v-5h5M8 8L3.5 3.5M12 12l4.5 4.5"/>' : '<path d="M12 3h5v5M8 17H3v-5M17 3l-5.5 5.5M3 17l5.5-5.5"/>'; fitNow();
  }
  function step(key) {
    const me = cur.el.getBoundingClientRect(), mx = me.left + me.width / 2, my = me.top + me.height / 2; let best = null, near = 1e9;
    for (const l of leaves()) { if (l === cur) continue; const r = l.el.getBoundingClientRect(), dx = r.left + r.width / 2 - mx, dy = r.top + r.height / 2 - my, ok = { ArrowLeft: r.right <= me.left + 9, ArrowRight: r.left >= me.right - 9, ArrowUp: r.bottom <= me.top + 9, ArrowDown: r.top >= me.bottom - 9 }[key], d = Math.hypot(dx, dy); if (ok && d < near) { near = d; best = l; } }
    if (best) select(best.a);
  }
  function add({ id, cwd, history }) {
    const x = new Terminal({ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace', fontSize: 13, scrollback: 8000, cursorBlink: true, macOptionIsMeta: true, theme: theme() });
    const fit = new FitAddon.FitAddon(); x.loadAddon(fit); x.attachCustomKeyEventHandler(e => !toggleKey(e) && !paneKey(e) && !maxKey(e) && !clip(e, x));
    const view = document.createElement('div'); view.className = 'tview'; views.append(view);
    const t = { id, x, fit, view, cwd, live: !history?.length }; all.set(id, t);
    x.open(view);
    // 打开的瞬间就到达的输出
    for (const d of early.get(id) || []) x.write(d, () => T.ack(id, d.length)); early.delete(id);
    // 回放历史时，终端对旧查询的自动应答不能再发给 shell
    if (history?.length) x.write(history, () => { t.live = true; });
    x.onData(d => { if (t.live) T.write(id, d); });
    x.onResize(({ cols, rows }) => T.resize(id, cols, rows));
    view.addEventListener('focusin', () => { const l = home(id); if (l && l !== cur) { cur = l; mark(); remember(); } });
    return t;
  }
  const shut = async id => { if (await T.busy(id) && !confirm($t('里面还有程序在跑，要关掉吗？'))) return; T.close(id); };

  // ---- 画出来 ----
  const mk = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  const ico = (text, label, f) => { const b = mk('button', 'ghost', text); b.title = label; b.setAttribute('aria-label', label); b.onclick = f; return b; };
  const SPLIT = { right: '<path d="M3 4h14v12H3zM10 4v12"/>', bottom: '<path d="M3 4h14v12H3zM3 10h14"/>' };
  const names = () => { const n = {}, out = {}; for (const t of all.values()) { const b = t.cwd.split('/').filter(Boolean).pop() || '/'; n[b] = (n[b] || 0) + 1; out[t.id] = n[b] > 1 ? `${b} ${n[b]}` : b; } return out; };
  function group(l, label) {
    const g = l.el = mk('div', 'tgroup'), bar = mk('div', 'tbar'), tabs = mk('div', 'ttabs'), body = l.body = mk('div', 'tbody'); l.tabs = tabs;
    for (const id of l.t) {
      const t = all.get(id), tab = mk('div', 'ttab' + (id === l.a ? ' on' : '')), b = mk('button', '', label[id]); b.title = $t`${t.cwd}\n拖到边上可以分屏`; b.onclick = () => select(id);
      tab.dataset.id = id; tab.append(b, ico('✕', $t('关闭终端'), () => shut(id))); tabs.append(tab); grab(tab, id, label[id]); t.view.hidden = id !== l.a; body.append(t.view);
    }
    const sp = side => { const b = ico('', side === 'right' ? $t`左右分屏（${mac ? '⌘D' : 'Ctrl+Alt+D'}）` : $t`上下分屏（${mac ? '⇧⌘D' : 'Ctrl+Alt+Shift+D'}）`, () => create(side, l)); b.innerHTML = `<svg viewBox="0 0 20 20" aria-hidden="true">${SPLIT[side]}</svg>`; return b; };
    const plus = ico($t('＋'), $t('在当前文件夹打开新终端'), () => create(null, l)); plus.classList.add('tnew'); bar.append(tabs, plus, mk('span', 'sp'), sp('right'), sp('bottom')); g.append(bar, body);
    bar.addEventListener('dblclick', e => { if (e.target === bar || e.target === tabs || e.target.classList.contains('sp')) maximize(); });
    g.addEventListener('pointerdown', () => { if (cur !== l) { cur = l; mark(); remember(); } }, true); return g;
  }
  function build(n, label) {
    if (n.t) return group(n, label); const w = mk('div', 'tsplit t-' + n.d);
    n.k.forEach((k, i) => { if (i) w.append(sash(n, i, w)); const el = build(k, label); el.style.flex = `${n.s[i]} 1 0px`; w.append(el); }); return w;
  }
  function sash(n, i, w) {
    const h = mk('div', 'tsash'), row = n.d === 'row'; h.title = $t('拖动调整大小，双击平分');
    h.onpointerdown = e => {
      e.preventDefault(); h.setPointerCapture(e.pointerId); const kids = [...w.children].filter(x => !x.classList.contains('tsash')), a = kids[i - 1], b = kids[i], len = x => row ? x.offsetWidth : x.offsetHeight, from = row ? e.clientX : e.clientY, A = len(a), B = len(b), sum = n.s[i - 1] + n.s[i], min = Math.min(row ? 120 : 64, (A + B) / 3);
      h.onpointermove = m => { const p = Math.min(Math.max(A + (row ? m.clientX : m.clientY) - from, min), A + B - min); n.s[i - 1] = sum * p / (A + B); n.s[i] = sum - n.s[i - 1]; a.style.flexGrow = n.s[i - 1]; b.style.flexGrow = n.s[i]; };
      h.onpointerup = h.onpointercancel = () => { h.onpointermove = h.onpointerup = h.onpointercancel = null; remember(); };
    };
    h.ondblclick = () => { n.s = n.s.map(() => 1); draw(); }; return h;
  }
  function draw() {
    const at = new Map([...all.values()].map(t => [t.id, t.x.buffer.active.viewportY < t.x.buffer.active.baseY ? t.x.buffer.active.viewportY : -1])), hide = $('#thide');
    sizes.disconnect(); const el = build(tree, names()); el.style.flex = '1 1 0px'; views.replaceChildren(el);
    let n = tree; while (n.k) n = n.d === 'row' ? n.k.at(-1) : n.k[0]; const top = n.el.querySelector('.tbar'); top.append(hide); top.querySelector('.sp').after(maxBtn);      // 收起和放大总在右上角
    let f = tree; while (f.k) f = f.k[0]; f.el.querySelector('.tbar').classList.add('first');
    for (const l of leaves()) sizes.observe(l.body); mark(); fitNow(); for (const [id, y] of at) { const t = all.get(id); if (y >= 0) t.x.scrollToLine(y); else t.x.scrollToBottom(); } remember();
  }
  const mark = () => { const many = leaves().length > 1; for (const l of leaves()) l.el?.classList.toggle('now', many && l === cur); };
  function fitNow() { if (!panel.hidden) for (const l of leaves()) { const t = all.get(l.a); if (t && l.body?.offsetWidth > 20 && l.body.offsetHeight > 20) try { t.fit.fit(); } catch {} } }
  const sizes = new ResizeObserver(fitNow);
  function select(id) { const l = home(id); if (!l) return; l.a = id; cur = l; draw(); all.get(id).x.focus(); }

  // ---- 拖标签：放到标签栏里是移过去，放到四边是分屏 ----
  let dragged = false; const spot = mk('div', 'tspot'), ghost = mk('div', 'tghost'); spot.hidden = ghost.hidden = true; panel.append(spot, ghost);
  function aim(x, y, id) {
    for (const l of leaves()) {
      const g = l.el.getBoundingClientRect(); if (x < g.left || x > g.right || y < g.top || y > g.bottom) continue; const b = l.body.getBoundingClientRect(), alone = home(id) === l && l.t.length < 2;
      if (y < b.top) { const tabs = [...l.tabs.children], k = tabs.findIndex(t => { const r = t.getBoundingClientRect(); return x < r.left + r.width / 2; }), i = k < 0 ? tabs.length : k, r = (tabs[i] || tabs.at(-1)).getBoundingClientRect(); return { l, side: 'mid', at: i, box: [(k < 0 ? r.right : r.left) - 1, r.top, 3, r.height] }; }
      const fx = (x - b.left) / b.width, fy = (y - b.top) / b.height, near = Object.entries({ left: fx, right: 1 - fx, top: fy, bottom: 1 - fy }).sort((p, q) => p[1] - q[1])[0];
      if (alone) return null; const side = near[1] < .3 ? near[0] : 'mid'; if (side === 'mid') return home(id) === l ? null : { l, side, box: [b.left, b.top, b.width, b.height] };
      const w = b.width / 2, h = b.height / 2; return { l, side, box: { left: [b.left, b.top, w, b.height], right: [b.left + w, b.top, w, b.height], top: [b.left, b.top, b.width, h], bottom: [b.left, b.top + h, b.width, h] }[side] };
    }
    return null;
  }
  function grab(tab, id, label) {
    tab.addEventListener('click', e => { if (dragged) { e.preventDefault(); e.stopPropagation(); dragged = false; } }, true);
    tab.addEventListener('pointerdown', e => {
      if (e.button || e.target.closest('button + button')) return; const x0 = e.clientX, y0 = e.clientY; let to = null, on = false; dragged = false;
      const stop = () => { removeEventListener('pointermove', go, true); removeEventListener('pointerup', up, true); removeEventListener('pointercancel', stop, true); removeEventListener('keydown', esc, true); spot.hidden = ghost.hidden = true; panel.classList.remove('dragging'); tab.classList.remove('moving'); };
      const go = m => {
        if (!on) { if (Math.hypot(m.clientX - x0, m.clientY - y0) < 6) return; on = dragged = true; ghost.textContent = label; ghost.hidden = false; panel.classList.add('dragging'); tab.classList.add('moving'); }
        m.preventDefault(); ghost.style.transform = `translate(${m.clientX + 10}px,${m.clientY + 10}px)`; to = aim(m.clientX, m.clientY, id); spot.hidden = !to; if (to) { const [l, t, w, h] = to.box; Object.assign(spot.style, { left: l + 'px', top: t + 'px', width: w + 'px', height: h + 'px' }); }
      };
      const up = () => { stop(); if (on && to) move(id, to.l, to.side, to.at); setTimeout(() => { dragged = false; }); }, esc = k => { if (k.key === 'Escape') { k.preventDefault(); k.stopPropagation(); to = null; stop(); } };
      addEventListener('pointermove', go, true); addEventListener('pointerup', up, true); addEventListener('pointercancel', stop, true); addEventListener('keydown', esc, true);
    });
  }

  let opening = false;
  // side：在哪一边分屏打开；不填就是在这一组里加一个标签
  async function create(side, l = cur) {
    if (opening) return; opening = true;
    try {
      const t0 = all.get(l.a); panel.hidden = false; const t = add(await T.open({ cwd: side && t0 ? t0.cwd : window.currentFolder(), cols: 100, rows: 20 })); if (!leaves().includes(l)) l = cur;
      if (side && l.t.length) { const n = { t: [t.id], a: t.id }; beside(n, l, side); cur = n; } else { l.t.push(t.id); l.a = t.id; cur = l; } settle(); draw(); t.x.focus();
    } catch (e) { panel.hidden = !all.size; window.toast(e.message.replace(/^Error invoking.*?Error: /, '')); }
    opening = false; remember();
  }
  const pack = n => n.t ? { t: n.t, a: n.a, ...(n === cur && { now: 1 }) } : { d: n.d, k: n.k.map(pack), s: n.s };
  const remember = () => { sessionStorage.termOpen = panel.hidden ? '' : '1'; sessionStorage.termTree = JSON.stringify(pack(tree)); $('#showterm').setAttribute('aria-expanded', !panel.hidden); };
  async function toggle() {
    if (!panel.hidden) { panel.hidden = true; maximize(false); remember(); $('#input').focus(); return; }
    if (!all.size) return create();
    panel.hidden = false; select(cur.a);
  }

  T.onData((id, d) => { const t = all.get(id); if (t) t.x.write(d, () => T.ack(id, d.length)); else if (ready) { if (!early.has(id)) early.set(id, []); early.get(id).push(d); } });
  T.onExit(id => {
    const t = all.get(id); if (!t) return;
    const had = panel.contains(document.activeElement); t.x.dispose(); t.view.remove(); all.delete(id); pluck(id); settle(); draw();
    if (!all.size) { panel.hidden = true; maximize(false); remember(); $('#input').focus(); } else if (had) all.get(cur.a)?.x.focus();
  });

  $('#showterm').onclick = toggle; $('#thide').onclick = toggle; maxBtn.onclick = () => { maximize(); all.get(cur.a)?.x.focus(); }; window.unmaxTerm = () => maximize(false);
  document.addEventListener('keydown', e => { if (toggleKey(e)) { e.preventDefault(); toggle(); return; } if (maxKey(e) && !panel.hidden && panel.contains(e.target)) { e.preventDefault(); maximize(); return; } const k = views.contains(e.target) && paneKey(e); if (k) { e.preventDefault(); if (/^Arrow/.test(k)) step(k); else create(k); } });
  const setH = h => { panel.style.height = Math.min(Math.max(h, 120), innerHeight - 260) + 'px'; };
  $('#tgrip').onpointerdown = e => {
    e.preventDefault(); const g = e.target, y = e.clientY, h = panel.offsetHeight; g.setPointerCapture(e.pointerId);
    g.onpointermove = m => setH(h + y - m.clientY); g.onpointerup = () => { g.onpointermove = g.onpointerup = null; sessionStorage.termH = panel.offsetHeight; };
  };
  setH(Number(sessionStorage.termH) || 280); { const keep = sessionStorage.termMax; maximize(false); sessionStorage.termMax = keep || ''; }

  // 引擎重启会重新载入页面：原来在终端里打字的，焦点要还给终端
  const hadFocus = !!sessionStorage.termFocus;
  document.addEventListener('focusin', e => { sessionStorage.termFocus = panel.contains(e.target) ? '1' : ''; });
  window.restoreFocus = () => { const t = all.get(cur.a); if (hadFocus && t && !panel.hidden) t.x.focus(); else $('#input').focus(); };
  T.list().then(list => {
    ready = true; list.forEach(add); if (!list.length) return remember();
    // 恢复上次的布局；对不上号的终端放进第一组
    const seen = new Set(), load = n => { if (Array.isArray(n?.t)) { const l = { t: n.t.filter(i => all.has(i) && !seen.has(i) && seen.add(i)), a: n.a }; if (n.now) cur = l; return l; } return { d: n.d === 'col' ? 'col' : 'row', k: n.k.map(load), s: n.k.map((_, i) => +n.s?.[i] || 1) }; };
    try { tree = load(JSON.parse(sessionStorage.termTree)); } catch { tree = { t: [], a: null }; seen.clear(); }
    leaves()[0].t.push(...list.map(t => t.id).filter(i => !seen.has(i))); settle(); panel.hidden = !sessionStorage.termOpen; draw(); maximize(!panel.hidden && !!sessionStorage.termMax); window.restoreFocus();
  });
})();
