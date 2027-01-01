// 看板：面板的显示、拖动排序、添加和编辑。
(() => {
  const ICON = {      // 形状也不同，不只靠颜色区分
    ok: '<circle cx="8" cy="8" r="7" fill="currentColor"/><path d="M4.8 8.3l2.2 2.2 4.3-4.6" class="in"/>', idle: '<circle cx="8" cy="8" r="6" class="rg"/>',
    wait: '<circle cx="8" cy="8" r="6" class="rg"/><path d="M8 4.8V8l2.2 1.5" class="rg"/>', bad: '<circle cx="8" cy="8" r="7" fill="currentColor"/><path d="M5.5 5.5l5 5m0-5l-5 5" class="in"/>' };
  const $ = s => document.querySelector(s), body = $('.body'), view = $('#dash'), grid = $('#grid'), dlg = $('#paneldlg');
  const { el, api, guard, toast, md } = window.pda;
  let big = sessionStorage.bigPanel || null;      // 铺满看板区的面板
  const enlarge = id => { big = id; sessionStorage.bigPanel = id || ''; sig = ''; draw(); };
  let list = [], board = '', timer = null, sig = '', drag = null;
  const on = () => !view.hidden;

  async function show() {
    window.voice?.away();      // 看板上看不到语音条，不让麦克风在后台开着
    view.hidden = false; body.classList.add('dash'); $('.dtop').hidden = !!big; $('#dashbtn').classList.add('on'); $('#title').textContent = $t('看板'); $('#ws').hidden = true; $('#showchanges').hidden = true;
    history.replaceState(null, '', '#dash'); sig = ''; window.sidebar.refresh(); await load(); clearInterval(timer); timer = setInterval(() => { if (!document.hidden) load(); }, 5000);
  }
  function hide() { if (!on()) return; view.hidden = true; $('.dtop').hidden = true; body.classList.remove('dash'); $('#dashbtn').classList.remove('on'); $('#ws').hidden = false; clearInterval(timer); }
  let edits = 0, saving = Promise.resolve();      // 取数途中改过待办，就丢掉这次取到的旧数据
  async function load() { const at = edits, got = await saving.then(() => api('GET', '/panels')).catch(() => null); if (!got || drag || at !== edits) return; list = got; draw(); }

  // ---- 布局：栏数跟着宽度变，面板自动补空 ----
  const GAP = 14, SIZES = { s: 170, m: 310, l: 500 }, MIN = 120; let cols = 3;
  function place(c, p, width = p.width, height = p.height) {
    if (big) { c.style.cssText = ''; return; }
    c.style.gridColumn = `span ${Math.min(width, cols)}`; let h = SIZES[height] || +height;
    c.style.alignSelf = 'start'; if (height === 'auto') { c.style.height = 'auto'; h = Math.min(Math.max(c.offsetHeight + 2, MIN), 720); }
    c.style.height = h + 'px'; c.style.gridRow = `span ${Math.ceil((h + GAP) / 2)}`;
  }
  const cards = () => [...grid.querySelectorAll('.panel')];
  function layout() {
    const w = grid.clientWidth; if (!w) return; cols = w < 600 ? 1 : w < 960 ? 2 : w < 1500 ? 3 : 4;
    grid.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`; for (const c of cards()) { const p = list.find(x => x.id === c.dataset.id); if (p) place(c, p); }
  }
  let lastW = 0; new ResizeObserver(() => { if (grid.clientWidth !== lastW) { lastW = grid.clientWidth; layout(); } }).observe(grid);
  function resizer(c, p) {
    const g = el('div', 'psize'); g.title = $t('拖动调整大小，双击让高度跟随内容');
    const save = guard(async (width, height) => { const q = list.find(x => x.id === p.id) || p; q.width = width; q.height = String(height); p.width = width; p.height = String(height); sig = ''; draw(); await api('PUT', `/panels/${p.id}/layout`, { width, height: String(height) }); });
    g.ondblclick = () => save(p.width, 'auto');
    g.onpointerdown = e => {
      e.preventDefault(); drag = p.id; g.setPointerCapture(e.pointerId); c.classList.add('sizing');
      const x = e.clientX, y = e.clientY, w0 = c.offsetWidth, h0 = c.offsetHeight, one = (grid.clientWidth - GAP * (cols - 1)) / cols, w1 = Math.min(p.width, cols); let w = w1, h = h0, moved = false;
      g.onpointermove = m => { if (Math.abs(m.clientX - x) + Math.abs(m.clientY - y) < 4 && !moved) return; moved = true; w = Math.min(cols, Math.max(1, Math.round((w0 + m.clientX - x + GAP) / (one + GAP)))); h = Math.min(1600, Math.max(MIN, Math.round((h0 + m.clientY - y) / 10) * 10)); place(c, p, w, h); };
      const end = ok => { g.onpointermove = g.onpointerup = g.onpointercancel = null; drag = null; c.classList.remove('sizing'); if (!moved) return; if (!ok) return layout(); save(w === w1 ? p.width : w, Math.abs(h - h0) < 10 ? p.height : h); };
      g.onpointerup = () => end(true); g.onpointercancel = () => end(false);
    }; return g;
  }
  // 拖标题时直接挪动位置，其他面板跟着让开
  function dragging(c, h, p) {
    h.ondragstart = e => { drag = p.id; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', p.title); e.dataTransfer.setDragImage(c, e.offsetX, e.offsetY); setTimeout(() => c.classList.add('moving')); };
    h.ondragend = () => { c.classList.remove('moving'); if (drag) { drag = null; sig = ''; draw(); } };      // 没放下：恢复原样
  }
  let over = '';
  grid.ondragover = e => {
    if (!drag) return; e.preventDefault(); const t = e.target.closest('.panel'), me = cards().find(c => c.dataset.id === drag); if (!t || !me || t === me) return;
    const r = t.getBoundingClientRect(), after = t.offsetWidth >= grid.clientWidth - 2 ? e.clientY > r.top + r.height / 2 : e.clientX > r.left + r.width / 2, key = t.dataset.id + after; if (key === over) return; over = key; t[after ? 'after' : 'before'](me);
  };
  grid.ondrop = guard(async e => { if (!drag) return; e.preventDefault(); drag = null; over = ''; await reorder(cards().map(c => c.dataset.id)); });
  // 只在当前分组里换位置，别的分组不受影响
  async function reorder(ids) { const at = new Set(ids), by = Object.fromEntries(list.map(p => [p.id, p])); let i = 0; list = list.map(p => at.has(p.id) ? by[ids[i++]] : p); sig = ''; draw(); await api('PUT', '/panel-order', { ids: list.map(p => p.id) }); }

  // ---- 显示 ----
  const num = v => typeof v !== 'number' ? v : v.toLocaleString(document.documentElement.lang, { maximumFractionDigits: Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 1 ? 2 : 6 });
  const ago = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? $t('刚刚') : m < 60 ? $t`${m} 分钟前` : m < 1440 ? $t`${Math.round(m / 60)} 小时前` : $t`${Math.round(m / 1440)} 天前`; };
  function spark(v) {
    const lo = Math.min(...v), hi = Math.max(...v), y = x => hi === lo ? 13 : 23 - (x - lo) / (hi - lo) * 20, NS = 'http://www.w3.org/2000/svg', s = document.createElementNS(NS, 'svg'), p = document.createElementNS(NS, 'polyline');
    s.setAttribute('viewBox', '0 0 100 26'); s.setAttribute('preserveAspectRatio', 'none'); s.setAttribute('class', 'spark'); s.setAttribute('aria-hidden', 'true');
    for (const [k, x] of Object.entries({ points: v.map((x, i) => `${i / (v.length - 1) * 100},${y(x)}`).join(' '), fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6, 'vector-effect': 'non-scaling-stroke' })) p.setAttribute(k, x); s.append(p); return s;
  }
  function metric(m) {
    const d = el('div', 'met'), v = el('div', 'v', m.digits != null ? m.value.toLocaleString(document.documentElement.lang, { minimumFractionDigits: 2, maximumFractionDigits: m.digits }) : num(m.value)); if (m.unit) v.append(el('small', '', m.unit)); d.append(el('div', 'l', m.label), v);
    if (typeof m.bar === 'number') { const b = el('div', 'bar' + (m.bar >= 90 ? ' hot' : '')), i = el('i'); i.style.width = Math.min(100, m.bar) + '%'; b.append(i); d.append(b); }
    if (typeof m.change === 'number') d.append(el('div', 'c', $t`${m.change > 0 ? '▲' : m.change < 0 ? '▼' : ''} ${Math.abs(m.change).toFixed(2)}%（${m.since || $t('24 小时内')}）`));
    if (m.trend?.length > 1) d.append(spark(m.trend)); return d;
  }
  // 上面汇总数字、下面内容：只滚下面。面板太矮、数字占掉大半时改成整个滚，免得下面看不到
  const pins = new ResizeObserver(es => { for (const b of new Set(es.map(e => e.target.closest('.pbody')))) if (b?.isConnected) b.classList.toggle('pin', b.querySelector(':scope>.metrics').offsetHeight < b.clientHeight * .6); });
  function content(p) {
    const b = el('div', 'pbody'), d = p.data || {};
    if (p.type === 'todo') return todo(p, b);
    if (d.metrics?.length) { const g = el('div', 'metrics'); g.append(...d.metrics.map(metric)); g.classList.toggle('flat', !g.querySelector('.bar,.spark,.c')); b.append(g); }
    for (const x of d.items || []) {
      const r = el('div', 'news'); if (ICON[x.state]) { r.classList.add('srv'); r.title = x.tip || ''; const i = el('span', 'st ' + x.state); i.innerHTML = `<svg viewBox="0 0 16 16">${ICON[x.state]}</svg>`; i.setAttribute('role', 'img'); i.setAttribute('aria-label', x.tip || x.state); r.append(i); }
      if (/^https?:/i.test(x.url || '')) { const a = el('a', '', x.title); a.href = x.url; a.onclick = e => { e.preventDefault(); window.open(x.url, '_blank', 'noopener'); }; r.append(a); } else r.append(el('span', '', x.title));
      const n = [x.note, x.time ? ago(x.time) : ''].filter(Boolean).join(' · '); if (n) r.append(el('div', 'note', n)); b.append(r);
    }
    if (d.markdown) { const m = el('div', 'ai'); m.innerHTML = md(d.markdown); b.append(m); }
    const g = b.querySelector(':scope>.metrics'); if (g && b.children.length > 1) { const s = el('div', 'scroll'); s.append(...[...b.children].slice(1)); b.append(s); b.classList.add('pin'); pins.observe(b); pins.observe(g); }
    if (!b.children.length && p.error) b.append(el('p', 'msg bad', p.error));
    if (!b.children.length) b.append(el('p', 'note', p.busy ? $t('正在取数…') : $t('没有内容')));
    return b;
  }
  function todo(p, b) {
    const items = p.data?.todos || [], save = focus => {
      // 后台刷新可能已换成新的对象，所以按 id 找
      (list.find(x => x.id === p.id) || p).data = { todos: items }; edits++; sig = ''; draw(); if (focus) grid.querySelector(`[data-id="${p.id}"] .tadd`)?.focus();
      const todos = items.map(t => ({ ...t })), job = saving.then(() => api('PUT', `/panels/${p.id}/todos`, { todos })); saving = job.catch(() => {}).then(() => { edits++; }); return job;      // 按顺序保存
    };
    // 解析成一条或多条。lines：按行拆（粘贴时用）；「* 甲 * 乙」挤在一行的也拆开。末尾打了勾的算已完成
    const parse = (text, lines) => {
      let rows = lines ? text.split(/\r?\n/) : [text]; if (!/\n/.test(text.trim()) && /^\s*[*•]\s/.test(text)) rows = text.split(/\s+(?=[*•]+\s)/);
      const many = rows.length > 1;
      return rows.map(r => {
        const m = many || !/\n/.test(r) ? /^\s*(?:[-*•·]\s+|\d+[.、)]\s+)?(?:\[( |x|X)\]\s*)?([\s\S]*)$/.exec(r) : [, , r], tick = /\s*(?:☑️?|✅|✔️?)\s*$/u;
        return { text: m[2].replace(tick, '').trim(), done: /x/i.test(m[1] || '') || tick.test(m[2]) };
      }).filter(t => t.text);
    };
    const fresh = t => ({ id: crypto.randomUUID(), ...t }), grow = i => { i.style.height = 'auto'; i.style.height = i.scrollHeight + 2 + 'px'; };
    // 回车保存；Option（或 Shift）+ 回车换行
    const keys = (i, ok, cancel) => {
      i.oninput = () => grow(i);
      i.onkeydown = guard(async e => {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === 'Enter' && (e.altKey || e.shiftKey)) { e.preventDefault(); i.setRangeText('\n', i.selectionStart, i.selectionEnd, 'end'); grow(i); i.scrollTop = i.scrollHeight; }
        else if (e.key === 'Enter') { e.preventDefault(); await ok(true); }
        else if (e.key === 'Escape' && cancel) { e.preventDefault(); e.stopPropagation(); cancel(); }
      });
    };
    const add = el('textarea', 'field tadd'); add.rows = 1; add.placeholder = $t('加一条，回车保存，⌥ 回车换行'); add.setAttribute('aria-label', $t('新待办'));
    const insert = got => { if (got.length) { items.unshift(...got.map(fresh)); return save(true); } };
    keys(add, () => insert(parse(add.value)));
    add.onpaste = guard(async e => { const t = e.clipboardData.getData('text/plain'); if (!add.value.trim() && /\n\s*\S/.test(t.trim())) { e.preventDefault(); await insert(parse(t, true)); } });
    const editing = (r, t) => {
      const i = el('textarea', 'field tedit'); i.rows = 1; i.value = t.text; i.setAttribute('aria-label', $t('编辑待办')); let over = false;
      const finish = async enter => {
        if (over) return; const same = i.value.trim() === t.text, got = parse(i.value), at = items.indexOf(t);
        if (!i.value.trim() || same && !(enter && got.length > 1)) return cancel(); over = true;      // 清空不等于删除，删除请点 ✕
        items.splice(at, 1, ...got.map((x, n) => n ? fresh(x) : { ...t, text: x.text, done: t.done || x.done })); await save();
      };
      const cancel = () => { if (over) return; over = true; sig = ''; draw(); };
      keys(i, finish, cancel); i.onblur = guard(() => finish(false)); r.querySelector('.ttext').replaceWith(i); grow(i); i.focus(); i.setSelectionRange(i.value.length, i.value.length);
    };
    b.append(add, ...[...items].sort((x, y) => x.done - y.done).map(t => {
      const r = el('div', 'todo' + (t.done ? ' done' : '')), c = el('input'), x = el('button', '', '✕'), w = el('span', 'ttext', t.text); c.type = 'checkbox'; c.checked = t.done; c.setAttribute('aria-label', t.text); c.onchange = guard(async () => { t.done = c.checked; await save(); });
      w.title = $t('点击编辑'); w.tabIndex = 0; w.setAttribute('role', 'button'); w.onclick = () => { if (!String(getSelection())) editing(r, t); }; w.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); editing(r, t); } };
      x.setAttribute('aria-label', $t('删除')); x.onclick = guard(async () => { items.splice(items.indexOf(t), 1); await save(); }); r.append(c, w);
      const rows = t.text.split('\n').filter(l => l.trim()); if (rows.length > 1 && rows.every(l => /^\s*(?:[-*•·]+|\d+[.、)])\s/.test(l))) {      // 写成了多行列表：可以一键拆开
        const got = rows.flatMap(l => l.split(/\s+(?=[*•]+\s)/)).flatMap(l => parse(l, true)), s = el('button', 'tsplit', $t`拆成 ${got.length} 条`); s.onclick = guard(async () => { items.splice(items.indexOf(t), 1, ...got.map((x, n) => n ? fresh(x) : { ...t, ...x, done: t.done || x.done })); await save(); }); r.append(s);
      }
      r.append(x); return r;
    })); return b;
  }
  // ---- 背景颜色：预设在浅色和深色模式下各有一套；自选颜色按深浅自动换文字颜色 ----
  const COLORS = [['', $t('默认')], ['gray', $t('灰')], ['red', $t('红')], ['orange', $t('橙')], ['yellow', $t('黄')], ['green', $t('绿')], ['cyan', $t('青')], ['blue', $t('蓝')], ['purple', $t('紫')], ['pink', $t('粉')]];
  const custom = c => /^#/.test(c || '');
  function paint(c, color) {
    c.classList.toggle('tint', !!color); c.classList.toggle('own', custom(color)); c.style.removeProperty('--own'); delete c.dataset.color; c.classList.remove('dark', 'mid');
    if (!color) return; if (!custom(color)) { c.dataset.color = color; return; }
    const [r, g, b] = [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16) / 255).map(x => x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4), L = .2126 * r + .7152 * g + .0722 * b;
    c.style.setProperty('--own', color); const w = 1.05 / (L + .05), k = (L + .05) / .05; c.classList.toggle('dark', w > k); c.classList.toggle('mid', Math.max(w, k) < 9);      // 哪种文字对比更强就用哪种；中间色只用纯黑或纯白
  }
  function swatches(p) {
    const w = el('div', 'sws'), row = el('div', 'swr'), live = () => list.find(x => x.id === p.id) || p; let t;
    const set = (color, now) => { live().color = p.color = color; const c = grid.querySelector(`[data-id="${p.id}"]`); if (c) paint(c, color); mark(); clearTimeout(t); edits++; t = setTimeout(guard(async () => { await api('PUT', `/panels/${p.id}/color`, { color }); edits++; }), now ? 0 : 300); };
    const own = el('label', 'swc own'), i = el('input'); i.type = 'color'; i.value = custom(p.color) ? p.color : '#dbeafe'; i.setAttribute('aria-label', $t('自选颜色')); own.title = $t('自选颜色'); own.append(i); i.oninput = () => set(i.value.toLowerCase());
    const btns = COLORS.map(([id, name]) => { const b = el('button', 'swc tint'); if (id) b.dataset.color = id; b.title = name; b.setAttribute('aria-label', name); b.onclick = () => set(id, true); b.dataset.id = id; return b; });
    const mark = () => { for (const b of btns) b.setAttribute('aria-pressed', String((p.color || '') === b.dataset.id)); own.classList.toggle('on', custom(p.color)); own.style.background = custom(p.color) ? p.color : ''; };
    mark(); row.append(...btns, own); row.setAttribute('role', 'group'); row.setAttribute('aria-label', $t('背景颜色')); w.append(el('span', 'note', $t('背景颜色')), row); return w;
  }
  // ---- 磨砂：截图、共享屏幕时把内容糊掉。存在本机，刷新、重启后还是糊的 ----
  const EYE = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 10s3-5.5 8-5.5S18 10 18 10s-3 5.5-8 5.5S2 10 2 10z"/><circle cx="10" cy="10" r="2.5"/></svg>', EYE_OFF = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4.5 6.3C2.9 7.8 2 10 2 10s3 5.5 8 5.5c1.4 0 2.6-.4 3.700-1M7.9 4.8A7.6 7.6 0 0 1 10 4.5c5 0 8 5.5 8 5.5s-.7 1.5-2 2.9M3 3l14 14"/></svg>';
  function eye(b, on, what) { b.innerHTML = on ? EYE_OFF : EYE; b.classList.toggle('on', !!on); b.setAttribute('aria-pressed', String(!!on)); b.title = on ? $t`显示${what}` : $t`磨砂${what}，截图或共享屏幕时用`; b.setAttribute('aria-label', b.title); }
  function veil(c, on) { c.classList.toggle('frost', !!on); for (const x of c.querySelectorAll('.pbody,.pfoot')) x.inert = !!on; const b = c.querySelector('.peye'); if (b) eye(b, on, $t('内容')); }
  function veilAll() { const b = $('#panelfrost'); b.hidden = !list.length; eye(b, list.length && list.every(p => p.frost), $t('全部面板')); }
  async function frost(on, id) {
    document.activeElement?.blur?.(); edits++; for (const p of list) if (!id || p.id === id) { p.frost = on ? 1 : 0; const c = grid.querySelector(`[data-id="${p.id}"]`); if (c) veil(c, on); } veilAll();      // 先糊掉，再保存
    await api('PUT', '/panel-frost', { on, id: id || null }); edits++;
  }
  const frostAll = guard(() => frost(!list.every(p => p.frost))); $('#panelfrost').onclick = frostAll;
  document.addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.code === 'KeyB' && on() && list.length) { e.preventDefault(); frostAll(); } });
  function card(p) {
    const c = el('section', 'panel'), h = el('div', 'phead'), more = el('button', '', '⋯'), f = el('div', 'pfoot'); c.dataset.id = p.id; c.setAttribute('aria-label', p.title); more.setAttribute('aria-label', $t('更多'));
    const full = big === p.id, seen = shown(), i = seen.findIndex(x => x.id === p.id), swap = guard(async (a, b) => { const ids = seen.map(x => x.id); [ids[a], ids[b]] = [ids[b], ids[a]]; await reorder(ids); });
    more.onclick = () => window.sidebar.popup(more, [swatches(p), [$t('编辑…'), () => edit(p)], !full && i > 0 && [$t('往前移'), () => swap(i, i - 1)], !full && i < seen.length - 1 && [$t('往后移'), () => swap(i, i + 1)], [$t('删除…'), guard(async () => { if (confirm($t`删除面板「${p.title}」？` + (p.type === 'todo' ? $t('里面的待办也会删掉。') : ''))) { await api('DELETE', '/panels/' + p.id); load(); } }), 'bad']]);
    const max = el('button', 'pmaxi', full ? '⤡' : '⤢'), label = full ? $t('还原（Esc）') : $t('放大到整个看板区'); max.title = label; max.setAttribute('aria-label', label); max.onclick = () => enlarge(full ? null : p.id);
    h.ondblclick = e => { if (!e.target.closest('button')) enlarge(full ? null : p.id); };
    const see = el('button', 'peye'); see.onclick = guard(() => frost(!(list.find(x => x.id === p.id) || p).frost, p.id)); const btns = [see, max, more];
    if (p.type !== 'todo') {
      const re = el('button', 'pre' + (p.busy && p.type !== 'system' || busy.has(p.id) ? ' spinning' : ''), '↻'), what = p.type === 'schedule' ? $t('现在再运行一次') : $t('立即刷新'); re.title = what; re.setAttribute('aria-label', what);
      re.onclick = guard(() => refresh(p)); btns.unshift(re);
    }
    paint(c, p.color); h.append(el('b', '', p.title), ...btns); h.draggable = !full;
    dragging(c, h, p);
    if (p.error) { const x = el('span', 'bad', $t('没更新成功：') + p.error); x.title = p.error; f.append(x); } else if (p.data?.warning) { const x = el('span', 'bad', p.data.warning); x.title = p.data.warning; f.append(x); }
    else if (p.updated && !['todo', 'system'].includes(p.type)) f.append(el('span', '', $t`${ago(p.updated)}更新`));
    if (p.data?.session) { const l = el('button', 'link', $t('打开对话 ›')); l.onclick = guard(async () => { const s = (await api('GET', '/sessions')).find(x => x.id === p.data.session); if (s) { window.pda.open(s); window.sidebar.refresh(); } }); f.append(l); }
    c.append(h, content(p)); if (f.children.length) c.append(f); if (!full) c.append(resizer(c, p)); veil(c, p.frost); return c;
  }
  const busy = new Set();      // 正在手动刷新的
  async function refresh(p) {
    if (busy.has(p.id)) return; busy.add(p.id); draw();
    try { await Promise.all([api('POST', `/panels/${p.id}/refresh`), new Promise(r => setTimeout(r, 400))]); } finally { busy.delete(p.id); draw(); await load(); if (p.type === 'schedule') window.sidebar.refresh(); }
  }
  // 全部刷新：定时任务会花模型调用，不包括在内
  $('#panelre').onclick = guard(async () => { const b = $('#panelre'); b.classList.add('spinning'); b.disabled = true; await Promise.allSettled(shown().filter(p => !['todo', 'schedule'].includes(p.type)).map(refresh)); b.classList.remove('spinning'); b.disabled = false; });
  const shown = () => list.filter(p => !board || p.board === board);
  function draw() {
    const boards = [...new Set(list.map(p => p.board).filter(Boolean))]; if (board && !boards.includes(board)) board = '';
    veilAll(); $('#boards').replaceChildren(...(boards.length ? ['', ...boards] : []).map(b => { const x = el('button', b === board ? 'on' : '', b || $t('全部')); x.onclick = () => { board = b; sig = ''; draw(); }; return x; }));
    // 正在待办里打字时先不重画
    if (big && !list.some(p => p.id === big)) big = null; view.classList.toggle('big', !!big); $('.dtop').hidden = !!big || !on();
    const now = JSON.stringify([big, shown(), Math.floor(Date.now() / 60000), [...busy]]), force = !sig; if (now === sig || (sig && grid.contains(document.activeElement) && document.activeElement.value)) return; sig = now;
    if (!list.length) { const e = el('div', 'dempty'); e.append(el('h2', '', $t('把常看的信息放到一起')), el('p', 'note', $t('待办、新闻、职位、汇率、算力，或者让助手定时整理的内容。'))); const b = el('button', 'pri', $t('添加第一个面板')); b.onclick = choose; e.append(b); return grid.replaceChildren(e); }
    // 只换有变化的面板：算力几秒就更新一次，全部重建的话页面会抖，还会跳回顶上
    const top = view.scrollTop, want = big ? list.filter(p => p.id === big) : shown(), ids = shown().map(p => p.id), old = Object.fromEntries(cards().map(c => [c.dataset.id, c])), changed = [];
    const inner = c => [...c.querySelectorAll('.pbody,.scroll')];
    for (const n of [...grid.children]) if (!want.some(p => p.id === n.dataset.id)) n.remove();
    let at = grid.firstElementChild;
    for (const p of want) {
      const was = old[p.id], key = JSON.stringify([p, big, ids, busy.has(p.id), ['todo', 'system'].includes(p.type) ? 0 : Math.floor(Date.now() / 60000)]), same = !force && was?.key === key;
      if (same && was === at) { at = at.nextElementSibling; continue; }
      const pos = was ? Math.max(0, ...inner(was).map(x => x.scrollTop)) : 0, c = same ? was : card(p); c.key = key;
      if (was && was === at) { at = at.nextElementSibling; was.replaceWith(c); } else { grid.insertBefore(c, at); if (was && was !== c) was.remove(); }
      changed.push([c, p, pos]);
    }
    if (force) layout(); else for (const [c, p] of changed) place(c, p);
    for (const [c, , pos] of changed) if (pos) for (const x of inner(c)) x.scrollTop = pos;
    if (view.scrollTop !== top) view.scrollTop = top;
  }

  // ---- 添加和编辑 ----
  const FORMS = {
    todo: { note: $t('待办只存在这台电脑上。') },
    feed: { note: $t('支持 RSS 和 Atom。很多新闻、博客和招聘网站都有订阅地址，在网站里找「RSS」。'), every: true, fields: [['urls', $t('订阅地址，每行一个'), 'area'], ['filter', $t('只看包含这些词的（可不填，用逗号隔开）')], ['limit', $t('最多显示几条'), 'number']] },
    metric: { note: $t('从返回 JSON 的接口里取数字，会自动记录走势。需要密钥时写成 {key:名字}，再到「设置 → 密钥」里填。'), every: true, fields: [['url', $t('接口地址')], ['fields', $t('要显示的数字，每行一个：名称 = 字段路径 | 单位'), 'area'], ['headers', $t('请求头（可不填），每行一个：名称: 值'), 'area']] },
    market: { note: $t('汇率和金银每天更新一次，带近 30 天走势。油价默认取自 Yahoo 财经（非官方接口，可能不稳定）；想用官方数据，可以申请美国能源署的免费密钥，存到「设置 → 密钥」的 eia。'), every: true, fields: [['symbols', $t('已选的项目，每行一个，也可以自己写，如 EUR/CNY'), 'market']] },
    system: { note: $t('显示这台电脑的 CPU、内存、GPU、磁盘，以及 Ollama、MLX-LM 等模型服务的状态。只在看板打开时更新。Ollama 能看到正在用的模型和占用；MLX-LM 不提供这些，只能看到是否正常、有几个模型。'), fields: [['system', '', 'system']] },
    schedule: { note: $t('显示某个定时任务最近一次的结果。先建好定时任务，写清楚要整理什么。'), fields: [['schedule', $t('定时任务'), 'schedule']] },
    script: { note: '', every: true, fields: [['script', $t('脚本'), 'script']] },
  };
  const COIN = 'https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum&vs_currencies=usd';
  const PRESETS = [
    [$t('待办'), $t('随手记，勾掉就完成'), 'todo', {}, { title: $t('待办') }], [$t('新闻'), $t('订阅网站，可按关键词筛选'), 'feed', { urls: 'https://hnrss.org/frontpage\nhttps://www.solidot.org/index.rss', limit: 20 }, { title: $t('科技新闻'), every: 30 }],
    [$t('职位'), $t('招聘网站的订阅，按关键词筛选'), 'feed', { urls: 'https://weworkremotely.com/remote-jobs.rss', filter: 'AI, Python', limit: 20 }, { title: $t('远程职位'), every: 360 }], [$t('行情'), $t('汇率、金价、油价'), 'market', { symbols: 'USD/MYR\nCNY/MYR\nSGD/MYR\nXAU/USD\nXAU/MYR/g\nBRENT' }, { title: $t('行情'), every: 360, width: 2, height: 'auto' }],
    [$t('加密货币'), $t('比特币、以太坊价格'), 'metric', { url: COIN, fields: 'BTC = bitcoin.usd | USD\nETH = ethereum.usd | USD' }, { title: $t('加密货币'), every: 15, height: 's' }], [$t('算力'), $t('本机占用和模型服务状态'), 'system', {}, { title: $t('算力') }],
    [$t('定时任务结果'), $t('让助手定时整理好，直接看结果'), 'schedule', {}, { title: $t('每日简报'), width: 2, height: 'l' }], [$t('自定义接口'), $t('任何返回 JSON 的接口'), 'metric', {}, { title: '' }], ['Google Analytics', $t('所有网站的实时人数，今天、7 天、30 天访问量'), 'script', { script: 'google_analytics.sites' }, { title: $t('网站访问'), every: 5, width: 2, height: 'auto' }], [$t('自己写的脚本'), $t('任何需要登录或计算的数据'), 'script', {}, { title: '' }],
  ];
  function choose() {
    $('#pform').hidden = true; $('#ptypes').hidden = false;
    $('#ptlist').replaceChildren(...PRESETS.map(([name, what, type, config, more]) => { const b = el('button'); b.append(el('b', '', name), el('span', '', what)); b.onclick = () => edit({ type, config, board, every: 60, width: 1, height: 'm', ...more }); return b; })); if (!dlg.open) dlg.showModal();
  }
  // 算力：勾选要看的项目和模型服务，再选多久更新一次
  async function systemFields(c) {
    const o = await api('GET', '/panel-system'), w = el('div'), group = (k, name, xs, on, read) => {
      const g = el('div', 'lab', name), b = el('div', 'checks'), ins = xs.map(x => { const l = el('label'), i = el('input'); i.type = 'checkbox'; i.value = x.id; i.checked = on(x.id); l.append(i, $t(x.name)); l.title = x.id; b.append(l); return i; }); b.dataset.k = k; b.read = () => read(ins); g.append(b); return g;
    };
    const show = c.show || o.default, hide = c.hide || [];
    w.append(group('show', $t('这台电脑'), o.items, id => show.includes(id), ins => ins.filter(i => i.checked).map(i => i.value)));
    if (o.servers.length) w.append(group('hide', $t('模型服务'), o.servers.map(x => ({ id: x.id, name: $t`${x.name}（${x.id.replace(/^https?:\/\//, '')}）` })), id => !hide.includes(id), ins => ins.filter(i => !i.checked).map(i => i.value)));
    const h = el('label', '', $t('再添加别的模型服务（可不填），每行一个地址，Ollama、MLX-LM 都行')), a = el('textarea', 'field'); a.rows = 2; a.spellcheck = false; a.placeholder = 'http://192.168.1.20:11434\nhttp://studio:8080'; a.value = c.hosts || ''; a.dataset.k = 'hosts'; h.append(a);
    const f = el('label', '', $t('多久更新一次')), s = el('select', 'field'); for (const [v, t] of [[5, $t('5 秒')], [10, $t('10 秒')], [30, $t('30 秒')], [60, $t('1 分钟')], [300, $t('5 分钟')]]) { const x = el('option', '', t); x.value = v; s.append(x); } s.value = c.seconds || 5; s.dataset.k = 'seconds'; s.read = () => +s.value; f.append(s);
    w.append(h, f); return w;
  }
  // 行情：点选常用的，结果写进下面的文本框
  const CUR = { USD: $t('美元'), MYR: $t('令吉'), CNY: $t('人民币'), SGD: $t('新元'), EUR: $t('欧元'), GBP: $t('英镑'), JPY: $t('日元'), HKD: $t('港元'), THB: $t('泰铢'), IDR: $t('印尼盾'), AUD: $t('澳元'), TWD: $t('新台币'), KRW: $t('韩元'), INR: $t('印度卢比') };
  function marketPicker(area) {
    const w = el('div', 'lab'), to = el('select', 'field'), rows = () => area.value.split('\n').map(x => x.trim().toUpperCase()).filter(Boolean), box = el('div');
    window.pda.options(to, Object.entries(CUR).map(([id, name]) => ({ id, name: $t`换算成${name}` })), '', (rows().find(x => /^[A-Z]{3}\/[A-Z]{3}$/.test(x) && !x.startsWith('XA')) || 'USD/MYR').split('/')[1]); to.options[0].remove(); if (to.selectedIndex < 0) to.value = 'MYR';
    const paint = () => {
      const t = to.value, chips = (name, xs) => { const g = el('div', 'chipset'); g.append(el('span', 'note', name), ...xs.map(([s, n]) => { const b = el('button', rows().includes(s.toUpperCase()) ? 'on' : '', n); b.type = 'button'; b.setAttribute('aria-pressed', b.className === 'on'); b.onclick = () => { const r = area.value.split('\n').map(x => x.trim()).filter(Boolean), at = r.findIndex(x => x.toUpperCase() === s.toUpperCase()); at < 0 ? r.push(s) : r.splice(at, 1); area.value = r.join('\n'); paint(); }; return b; })); return g; };
      box.replaceChildren(chips($t('汇率'), Object.entries(CUR).filter(([c]) => c !== t).map(([c, n]) => [`${c}/${t}`, n])), chips($t('金银'), [['XAU/USD', $t('黄金 美元/盎司')], [`XAU/${t}/g`, $t`黄金 ${CUR[t]}/克`], ['XAG/USD', $t('白银 美元/盎司')], [`XAG/${t}/g`, $t`白银 ${CUR[t]}/克`]]), chips($t('原油'), [['BRENT', $t('布伦特')], ['WTI', 'WTI']]));
    };
    to.onchange = paint; area.oninput = paint; to.setAttribute('aria-label', $t('换算成哪种货币')); w.append(to, box); paint(); return w;
  }
  const edit = guard(async p => {
    const F = FORMS[p.type], box = $('#pfbody'); $('#ptypes').hidden = true; $('#pform').hidden = false; $('#pfmsg').textContent = ''; box.replaceChildren(); $('#pfyes').disabled = true; $('#pform').onsubmit = e => e.preventDefault();      // 选项取回来之前不能提交，免得提交成上一个表单
    $('#pft').textContent = p.id ? $t('编辑面板') : $t('添加面板'); $('#pfnote').textContent = F.note; $('#pftitle').value = p.title; $('#pfboard').value = p.board || ''; $('#pfevery').value = p.every; if (!$('#pfevery').value) $('#pfevery').value = 60; $('#pfeveryl').hidden = !F.every; $('#pfw').value = p.width; $('#pfh .custom')?.remove(); if (+p.height) { const o = el('option', 'custom', $t`自定义（${p.height} 像素）`); o.value = p.height; $('#pfh').append(o); } $('#pfh').value = p.height;
    $('#pfboards').replaceChildren(...new Set(list.map(x => x.board).filter(Boolean)).values().map(b => { const o = el('option'); o.value = b; return o; }));
    for (const [k, name, kind] of F.fields || []) {
      if (kind === 'system') { box.append(await systemFields(p.config)); continue; }
      const l = el('label', '', name), i = el(['area', 'market'].includes(kind) ? 'textarea' : ['schedule', 'script'].includes(kind) ? 'select' : 'input', 'field'); if (kind === 'area') { i.rows = 3; i.spellcheck = false; } if (kind === 'number') { i.type = 'number'; i.min = 1; i.max = 100; }
      if (kind === 'schedule') { const ss = await api('GET', '/schedules'); window.pda.options(i, ss, ss.length ? $t('请选择') : $t('还没有定时任务，先去新建一个'), p.config[k]); }
      else if (kind === 'script') { const s = await api('GET', '/panel-scripts'); window.pda.options(i, s.scripts.map(x => ({ id: x, name: x })), s.scripts.length ? $t('请选择') : $t('还没有脚本'), p.config[k]); $('#pfnote').textContent = (p.config[k] || '').startsWith('google_analytics.') ? $t('需要先准备一次密钥，步骤在仓库 MANUAL.md 的「Google Analytics」里。「实时」是最近 30 分钟的人数，其余是访问次数，7 天和 30 天不含今天。') : $t`把 Python 文件放进 ${s.folder}，里面的函数返回文字，或 {"metrics": […], "items": […], "markdown": "…"}。脚本不在沙箱里运行，只放你信任的代码。` + (s.errors.length ? $t(' 有文件没加载成功：') + s.errors.join($t('；')) : ''); }
      else i.value = p.config[k] ?? (k === 'limit' ? 20 : '');
      i.dataset.k = k; if (kind === 'market') { i.rows = 6; i.spellcheck = false; box.append(marketPicker(i)); } l.append(i); box.append(l);
    }
    $('#pfno').onclick = () => p.id ? dlg.close() : choose(); if (!dlg.open) dlg.showModal(); $('#pftitle').focus(); $('#pfyes').disabled = false;
    $('#pform').onsubmit = async e => {
      e.preventDefault(); const config = Object.fromEntries([...box.querySelectorAll('[data-k]')].map(i => [i.dataset.k, i.read ? i.read() : i.type === 'number' ? +i.value || 20 : i.value.trim()])), v = { type: p.type, title: $('#pftitle').value.trim(), board: $('#pfboard').value.trim(), config, every: +$('#pfevery').value, width: +$('#pfw').value, height: $('#pfh').value };
      const y = $('#pfyes'); y.disabled = true; $('#pfmsg').className = 'msg'; $('#pfmsg').textContent = $t('正在取数…');
      try { await api(p.id ? 'PUT' : 'POST', '/panels' + (p.id ? '/' + p.id : ''), v); dlg.close(); if (v.board !== board) board = board && v.board; sig = ''; await load(); window.pda.loadInfo(); } catch (x) { $('#pfmsg').className = 'msg bad'; $('#pfmsg').textContent = x.message; } y.disabled = false;
    };
  });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && on() && big && !e.isComposing && !document.querySelector('dialog[open], [popover]:popover-open')) enlarge(null); });
  $('#dashbtn').onclick = guard(async () => { if (on() && big) enlarge(null); else await show(); }); $('#paneladd').onclick = choose; $('#ptx').onclick = () => dlg.close();
  window.dash = { show, hide, on };
})();
