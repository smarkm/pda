// 所有弹窗都能拖和缩放：按住标题区移动，拖四边和四角改大小；双击标题区恢复原样。大小会记住，位置下次还在中间。
(() => {
  const HANDLE = 'dialog header, dialog .dh, #schedform > h2, dialog > h2, dialog > h3, dialog > form > h2, dialog > form > h3, #dlg > nav', CONTROL = 'button, input, select, textarea, a, label, [contenteditable]';
  const at = d => d._at || [0, 0];
  // 桌面版顶部那条是「拖动整个应用」的区域，会盖过移上去的弹窗，所以弹窗挪开期间先关掉
  const mark = () => document.body.classList.toggle('dlgmoved', [...document.querySelectorAll('dialog[open]')].some(d => d._at));
  function move(d, x, y) {                                      // 标题区始终留在窗口里，免得拖出去够不着
    const r = d.getBoundingClientRect(), [ox, oy] = at(d), left = r.left - ox, top = r.top - oy, keep = Math.min(120, r.width);
    x = Math.max(keep - r.width - left, Math.min(innerWidth - keep - left, x)); y = Math.max(-top, Math.min(innerHeight - 56 - top, y));
    d._at = [x, y]; d.style.translate = `${x}px ${y}px`; mark();
  }
  const reset = d => { d._at = null; d.style.translate = ''; mark(); };

  // ---- 大小 ----
  const sizes = () => window.pda.info()?.dialogs || {}, flat = d => d.classList.contains('small');      // 小提示框只能改宽
  const least = d => d.id === 'dlg' ? [Math.min(innerWidth, 600), 320] : d.id === 'skilldlg' ? [Math.min(innerWidth, 400), 300] : [Math.min(innerWidth, 300), 200];
  function size(d, w, h) {                                      // 表单的高度跟着内容走，拖的是「最多多高」，免得下面空一截
    const set = (k, v) => { d.style[k] = v; }, form = d.classList.contains('form');
    if (w) { set('width', `min(${Math.round(w)}px, 98vw)`); set('maxWidth', 'none'); }
    if (h && !flat(d)) { set(form ? 'maxHeight' : 'height', `min(${Math.round(h)}px, 98vh)`); if (!form) set('maxHeight', 'none'); d.classList.add('sized'); }
  }
  function unsize(d) { for (const k of ['width', 'height', 'maxWidth', 'maxHeight']) d.style[k] = ''; d.classList.remove('sized'); }
  function save(d, v) {
    const all = sizes(); if (v) all[d.id] = v; else if (all[d.id]) delete all[d.id]; else return;
    if (window.pda.info()) window.pda.info().dialogs = all;
    window.pda.api('PUT', '/dialogs', { id: d.id, ...v }).catch(() => { });
  }
  function edge(e) {                                            // 边线内 5 像素、外 6 像素都算，角上放宽一点
    const d = e.target.closest?.('dialog'); if (!d) return null;
    const r = d.getBoundingClientRect(), x = e.clientX, y = e.clientY;
    if (x < r.left - 6 || x > r.right + 6 || y < r.top - 6 || y > r.bottom + 6) return null;
    const near = (a, b, n) => Math.abs(a - b) <= n, c = 14, side = x > r.right - 5 ? 'e' : x < r.left + 5 ? 'w' : '', up = flat(d) ? '' : y > r.bottom - 5 ? 's' : y < r.top + 5 ? 'n' : '';
    const v = up || (side && !flat(d) ? near(y, r.bottom, c) ? 's' : near(y, r.top, c) ? 'n' : '' : ''), h = side || (up ? near(x, r.right, c) ? 'e' : near(x, r.left, c) ? 'w' : '' : '');
    return v + h ? { d, dir: v + h, r } : null;
  }
  const point = g => { document.querySelectorAll('dialog.rz').forEach(d => { if (d !== g?.d) { d.classList.remove('rz'); d.style.cursor = ''; } }); if (g) { g.d.classList.add('rz'); g.d.style.cursor = g.dir + '-resize'; } };
  function stretch(g, dx, dy) {
    const { d, dir, r } = g, [mw, mh] = least(d); let { left, top, right, bottom } = r;
    if (dir.includes('e')) right = Math.max(left + mw, Math.min(innerWidth, right + dx)); if (dir.includes('w')) left = Math.min(right - mw, Math.max(0, left + dx));
    if (dir.includes('s')) bottom = Math.max(top + mh, Math.min(innerHeight, bottom + dy)); if (dir.includes('n')) top = Math.min(bottom - mh, Math.max(0, top + dy));
    const wide = /[ew]/.test(dir), tall = /[ns]/.test(dir); size(d, wide && right - left, tall && bottom - top);
    const n = d.getBoundingClientRect(), [ox, oy] = at(d);      // 弹窗本来是居中的，改了大小会往两边长；补回来，让没拖的那边不动
    move(d, ox + (dir.includes('w') ? right - n.right : left - n.left), oy + (dir.includes('n') ? bottom - n.bottom : top - n.top));
    g.now = { ...sizes()[d.id], ...(wide && { w: Math.round(right - left) }), ...(tall && { h: Math.round(bottom - top) }) };
  }
  function grip(e) {
    const d = e.target.closest?.('dialog'); if (!d || e.target.closest(CONTROL)) return null;
    if (e.target.closest(HANDLE)) return d;
    const r = d.getBoundingClientRect(), y = e.clientY - r.top;     // 标题上方的留白也算；弹窗外面的遮罩不算
    return e.target === d && y >= 0 && y < 24 && e.clientX >= r.left && e.clientX <= r.right ? d : null;
  }
  document.addEventListener('pointerdown', e => {
    const g = e.button === 0 && edge(e), d = g ? g.d : e.button === 0 && grip(e); if (!d) return; if (g) e.preventDefault();
    const [ox, oy] = at(d), sx = e.clientX, sy = e.clientY, id = e.pointerId; let on = false;
    const go = m => {
      if (m.pointerId !== id) return; if (!on && Math.hypot(m.clientX - sx, m.clientY - sy) < 4) return;
      if (!on) { on = true; d.setPointerCapture(id); d.classList.add('dragging'); getSelection().removeAllRanges(); }
      if (g) stretch(g, m.clientX - sx, m.clientY - sy); else move(d, ox + m.clientX - sx, oy + m.clientY - sy);
    };
    const end = m => { if (m.pointerId !== id) return; d.classList.remove('dragging'); if (g?.now) save(d, g.now); for (const t of ['pointermove', 'pointerup', 'pointercancel']) document.removeEventListener(t, t === 'pointermove' ? go : end); };
    document.addEventListener('pointermove', go); document.addEventListener('pointerup', end); document.addEventListener('pointercancel', end);
  });
  document.addEventListener('dblclick', e => { const d = grip(e); if (d && !edge(e)) { reset(d); unsize(d); save(d); } });
  document.addEventListener('pointermove', e => { if (!e.buttons) point(edge(e)); });
  new MutationObserver(ms => ms.forEach(({ target: d }) => { const v = d.open && sizes()[d.id]; if (v) size(d, v.w, v.h); })).observe(document.body, { subtree: true, attributes: true, attributeFilter: ['open'] });
  document.addEventListener('close', e => { if (e.target.matches?.('dialog')) reset(e.target); }, true);      // close 不冒泡
  addEventListener('resize', () => document.querySelectorAll('dialog[open]').forEach(d => d._at && move(d, ...d._at)));
})();
