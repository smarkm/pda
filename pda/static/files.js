// 右侧面板：文件、改动、预览。以及输入框旁「＋」里的文件夹和工具设置。
(() => {
  const $ = s => document.querySelector(s), panel = $('#panel'), tree = $('#tree'), doc = $('#pdoc'), tabsEl = $('#ptabs');
  const { el, api, guard, toast, md, desk, setup, saveSetup } = window.pda;
  const base = p => p.split('/').filter(Boolean).pop() || '/';
  const q = o => new URLSearchParams(o).toString();
  const openDirs = new Set(), docs = []; let active = 'files', searching = 0;

  // ---- 面板 ----
  const remember = () => { sessionStorage.panel = panel.hidden ? '' : '1'; $('#showpanel').setAttribute('aria-expanded', !panel.hidden); };
  function show(tab) { panel.hidden = false; remember(); select(tab || active); }
  function toggle() { if (panel.hidden) show(); else { panel.hidden = true; panel.classList.remove('max'); remember(); } }
  function select(tab) {
    active = tab; drawTabs(); $('#pfiles').hidden = tab !== 'files'; $('#pchanges').hidden = tab !== 'changes'; doc.hidden = typeof tab === 'string';
    paintPick(); if (tab === 'files') drawTree(); else if (typeof tab !== 'string') drawDoc(tab);
  }
  function drawTabs() {
    const n = window.pda.changeCount();
    const tab = (t, name, title, closable) => {
      const d = el('div', 'ttab' + (active === t ? ' on' : '')), b = el('button', '', name); b.title = title || name; b.onclick = () => select(t); d.append(b);
      if (closable) { const x = el('button', '', '✕'); x.setAttribute('aria-label', $t('关闭 ') + name); x.onclick = () => { const i = docs.indexOf(t); docs.splice(i, 1); select(active === t ? docs[i] || docs[i - 1] || 'files' : active); }; d.append(x); }
      return d;
    };
    tabsEl.replaceChildren(tab('files', $t('文件')), tab('changes', $t('改动') + (n ? ' ' + n : '')), ...docs.map(d => tab(d, base(d.path), d.root + '/' + d.path, true)));
  }

  // ---- 文件树 ----
  const roots = () => { const s = setup(); return [{ path: s.workspace, main: true }, ...s.folders]; };
  const abs = (root, path) => path ? root.replace(/\/$/, '') + '/' + path : root;
  const ref = (root, path) => '`' + (root === setup().workspace && path ? path : abs(root, path)) + '` ';
  const quote = (root, path) => { const t = ref(root, path), i = $('#input'); i.setRangeText(t, i.selectionStart, i.selectionEnd, 'end'); i.dispatchEvent(new Event('input')); i.focus(); };
  const act = (icon, label, f) => { const b = el('button', 'ghost act', icon); b.title = label; b.setAttribute('aria-label', label); b.onclick = e => { e.stopPropagation(); f(); }; return b; };
  const actions = (root, path) => { const s = el('span', 'acts'); s.append(act('@', $t('引用到对话'), () => quote(root, path))); if (desk) s.append(act('↗', $t('在访达中显示'), () => desk.reveal(abs(root, path)))); return s; };

  // ---- 多选 ----
  const picked = new Map(); let picking = false, anchor = null;      // 键 → {root, path, dir}
  const shown = () => [...tree.querySelectorAll('.frow[data-key]')].filter(r => r.offsetParent);
  function paintPick() {
    tree.classList.toggle('picking', picking); $('#selbar').hidden = !picking || active !== 'files'; $('#pselect').hidden = !desk || picking;
    for (const r of tree.querySelectorAll('.frow[data-key]')) { const on = picked.has(r.dataset.key); r.classList.toggle('sel', on); const c = r.querySelector('.pick'); if (c) c.checked = on; }
    $('#selnum').textContent = picked.size ? $t`已选 ${picked.size} 个` : $t('点文件来选，Shift 连选'); for (const b of ['#selref', '#seldel']) $(b).disabled = !picked.size;
  }
  function setPicking(on) { picking = on; if (!on) { picked.clear(); anchor = null; } paintPick(); }
  function pick(r, range) {
    const rows = shown(), i = rows.indexOf(r), from = range && anchor ? rows.findIndex(x => x.dataset.key === anchor) : -1, put = x => picked.set(x.dataset.key, x.item);
    if (from >= 0) rows.slice(Math.min(i, from), Math.max(i, from) + 1).forEach(put); else { picked.has(r.dataset.key) ? picked.delete(r.dataset.key) : put(r); anchor = r.dataset.key; }
    paintPick();
  }
  // 选了文件夹又选了里面的文件，只留文件夹
  const chosen = () => { const all = [...picked.values()]; return all.filter(x => !all.some(y => y !== x && y.dir && y.root === x.root && x.path.startsWith(y.path + '/'))); };
  async function removePicked() {
    const list = chosen(); if (!list.length) return;
    const names = list.slice(0, 12).map(x => '· ' + x.path + (x.dir ? $t('/（整个文件夹）') : '')).join('\n');
    if (!confirm($t`把这 ${list.length} 项移到废纸篓？\n\n${names}${list.length > 12 ? $t`\n……还有 ${list.length - 12} 项` : ''}`)) return;
    const failed = await desk.trash(list.map(x => abs(x.root, x.path))), bad = new Set(failed.map(f => f.path));
    const gone = list.filter(x => !bad.has(abs(x.root, x.path)));
    for (let i = docs.length; i--;) if (gone.some(x => x.root === docs[i].root && (docs[i].path === x.path || docs[i].path.startsWith(x.path + '/')))) docs.splice(i, 1);
    setPicking(false); $('#fq').value = ''; drawTabs(); window.mention?.stale(); drawTree();
    toast(failed.length ? $t`${failed.length} 项没删掉：${failed[0].error}` : $t`已把 ${gone.length} 项移到废纸篓`);
  }

  async function fill(box, root, path) {
    try {
      const d = await api('GET', '/fs/list?' + q({ root, path }));
      const rows = d.entries.map(x => row(root, path ? path + '/' + x.name : x.name, x.name, x.dir));
      if (!rows.length) rows.push(el('div', 'note pad', $t('空文件夹'))); if (d.truncated) rows.push(el('div', 'note pad', $t('内容太多，只显示前 2000 项')));
      box.replaceChildren(...rows);
    } catch (e) { box.replaceChildren(el('div', 'msg bad pad', e.message)); }
  }
  function row(root, path, name, dir) {
    const w = el('div'), r = el('div', 'frow'), b = el('button', 'fname'), key = root + '\0' + path;
    b.append(el('span', 'tw', dir ? '›' : ''), el('span', 'fl', name)); b.title = path; const acts = actions(root, path);
    if (path === '.tmp') { w.className = 'scratch'; b.title = $t('助手的临时脚本和中间数据，不会进 git'); acts.append(act($t('清空'), $t('清空临时文件'), guard(async () => { if (!confirm($t('清空 .tmp 里的临时文件？'))) return; await api('POST', '/fs/clear-scratch', { text: root }); drawTree(); }))); }
    if (desk) {
      const c = el('input', 'pick'); c.type = 'checkbox'; c.setAttribute('aria-label', $t('选择 ') + name); c.onclick = e => { e.stopPropagation(); pick(r, e.shiftKey); }; r.append(c);
      r.dataset.key = key; r.item = { root, path, dir }; if (picked.has(key)) { r.classList.add('sel'); c.checked = true; }
      // ⌘ 点击直接进入多选；多选时点文件是选中，点文件夹前的箭头仍是展开
      r.addEventListener('click', e => { if (!(picking || e.metaKey) || e.target === c || e.target.closest('.acts') || (dir && e.target.classList.contains('tw'))) return; e.preventDefault(); e.stopPropagation(); if (!picking) { picking = true; } pick(r, e.shiftKey); }, true);
    }
    r.append(b, acts); w.append(r);
    if (!dir) { b.onclick = () => openDoc(root, path); return w; }
    const kids = el('div', 'kids'); w.append(kids);
    const set = on => { b.setAttribute('aria-expanded', on); kids.hidden = !on; if (on) { openDirs.add(key); fill(kids, root, path); } else openDirs.delete(key); };
    b.onclick = () => set(kids.hidden); set(openDirs.has(key)); return w;
  }
  function drawTree() {
    if (panel.hidden || active !== 'files' || $('#fq').value.trim()) return;
    const top = $('#pfiles').scrollTop;
    tree.replaceChildren(...roots().map(f => {
      const w = el('div', 'root'), h = el('div', 'frow head'), b = el('button', 'fname'), kids = el('div', 'kids top'), key = 'root\0' + f.path;
      b.append(el('span', 'tw', '›'), el('b', 'fl', base(f.path))); b.title = f.path; h.append(b);
      if (f.main) h.append(el('span', 'tag', $t('主文件夹')));
      else {
        const ro = el('button', 'ghost act on', f.readonly ? $t('只读') : $t('可写')); ro.title = $t('点击切换只读 / 可写'); ro.onclick = guard(() => saveSetup({ folders: setup().folders.map(x => x.path === f.path ? { ...x, readonly: !x.readonly } : x) }));
        h.append(ro);
      }
      const a = actions(f.path, ''); if (!f.main) a.append(act('✕', $t('从这个对话移除（不会删除文件）'), guard(() => saveSetup({ folders: setup().folders.filter(x => x.path !== f.path) }))));
      h.append(a); w.append(h, kids);
      const set = on => { b.setAttribute('aria-expanded', on); kids.hidden = !on; if (on) { openDirs.delete(key); fill(kids, f.path, ''); } else openDirs.add(key); };   // 根目录默认展开
      b.onclick = () => set(kids.hidden); set(!openDirs.has(key)); return w;
    }));
    $('#pfiles').scrollTop = top;
  }
  let st; $('#fq').oninput = () => { clearTimeout(st); st = setTimeout(async () => {
    const query = $('#fq').value.trim(), id = ++searching; if (!query) return drawTree();
    const all = await Promise.all(roots().map(async f => ({ f, files: (await api('GET', '/fs/search?' + q({ root: f.path, q: query })).catch(() => ({ files: [] }))).files })));
    if (id !== searching) return;
    const rows = all.flatMap(({ f, files }) => files.map(p => { const w = row(f.path, p, base(p), false), dir = p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : ''; w.querySelector('.fname').append(el('span', 'where', (f.main ? '' : base(f.path) + '/') + dir)); return w; }));
    tree.replaceChildren(...(rows.length ? rows : [el('div', 'note pad', $t('没有找到'))]));
  }, 200); };

  // ---- 预览 ----
  function openDoc(root, path) { let d = docs.find(x => x.root === root && x.path === path); if (!d) docs.push(d = { root, path, source: false }); show(d); }
  async function drawDoc(d) {
    const bar = el('div', 'dbar'), body = el('div', 'dbody'), isMd = /\.(md|markdown)$/i.test(d.path), top = d === doc.shown ? doc.lastChild?.scrollTop : 0;
    const p = el('span', 'path2', d.path); p.title = abs(d.root, d.path); bar.append(p);
    if (isMd) { const b = el('button', 'ghost', d.source ? $t('看排版') : $t('看原文')); b.onclick = () => { d.source = !d.source; drawDoc(d); }; bar.append(b); }
    bar.append(actions(d.root, d.path));
    try {
      const f = await api('GET', '/fs/read?' + q({ root: d.root, path: d.path })); if (active !== d) return;
      if (f.kind === 'image') { const i = el('img'); i.alt = d.path; i.src = '/api/fs/raw?' + q({ root: d.root, path: d.path, v: f.version }); body.append(i); }
      else if (f.kind === 'sheets') body.append(sheetView(d, f.sheets));
      else if (f.kind === 'doc') { const n = el('div', 'ai'); if (/\.docx$/i.test(d.path)) n.innerHTML = md(f.content); else n.append(el('pre', 'plain', f.content)); body.append(n); }
      else if (f.kind === 'text' && isMd && !d.source) { const n = el('div', 'ai'); n.innerHTML = md(f.content); body.append(n); }
      else if (f.kind === 'text') {
        const w = el('div', 'code'), n = f.content.replace(/\n$/, '').split('\n').length; w.append(el('pre', 'ln', Array.from({ length: n }, (_, i) => i + 1).join('\n')), el('pre', '', f.content || ' ')); body.append(w);
      } else body.append(el('p', 'note', f.kind === 'large' ? $t`文件太大（${(f.size / 1e6).toFixed(1)} MB），不在这里显示。` : $t('这种文件不能在这里预览。')));
    } catch (e) { if (active !== d) return; body.append(el('p', 'msg bad', e.message)); }
    doc.replaceChildren(bar, body); doc.shown = d; body.scrollTop = top || 0;
  }

  function sheetView(d, sheets) {
    const w = el('div'), tabs = el('div', 'stabs'), box = el('div');
    const show = i => {
      d.sheet = i; const s = sheets[i]; [...tabs.children].forEach((b, j) => b.classList.toggle('on', j === i));
      if (!s.rows.length) return box.replaceChildren(el('p', 'note', $t('这个工作表是空的')));
      const t = el('table', 'grid'), b = el('tbody'); s.rows.forEach((r, n) => { const tr = el('tr'); tr.append(el('th', '', n + 1), ...r.map(c => el('td', /^-?[\d,.]+%?$/.test(c) ? 'num' : '', c))); b.append(tr); }); t.append(b);
      box.replaceChildren(t, ...(s.total > s.rows.length ? [el('p', 'note', $t`共 ${s.total} 行，这里显示前 ${s.rows.length} 行`)] : []));
    };
    sheets.forEach((s, i) => { const b = el('button', 'ghost', s.name); b.onclick = () => show(i); tabs.append(b); });
    w.append(tabs, box); show(Math.min(d.sheet ?? Math.max(0, sheets.findIndex(s => s.rows.length)), sheets.length - 1)); return w;
  }

  // ---- ＋ 菜单：文件夹和工具 ----
  const pop = $('#addpop'), addFolder = guard(async () => { const p = await window.pda.pickFolder($t('添加哪个文件夹？')); if (p) { await saveSetup({ folders: [...setup().folders, { path: p, readonly: false }] }); show('files'); } });
  function drawPop() {
    const { tools, defaults, all, folders } = setup(), on = new Set(tools ?? defaults);
    const add = el('button', 'wide', $t('添加文件夹…')); add.onclick = () => { pop.hidePopover(); addFolder(); };
    const list = all.map(t => { const l = el('label', 'mrow'), c = el('input'); c.type = 'checkbox'; c.checked = on.has(t.id); c.onchange = guard(async () => { c.checked ? on.add(t.id) : on.delete(t.id); await saveSetup({ tools: all.map(x => x.id).filter(x => on.has(x)) }); drawPop(); }); l.append(c, el('span', '', t.name), el('span', 'note', t.id.startsWith('mcp:') ? $t('工具服务') : '')); return l; });
    const reset = el('button', 'ghost', $t('恢复助手默认')); reset.hidden = !tools; reset.onclick = guard(async () => { await saveSetup({ tools: null }); drawPop(); });
    pop.replaceChildren(add, el('div', 'note', folders.length ? $t`已添加 ${folders.length} 个文件夹` : $t('助手只能碰主文件夹和你添加的文件夹')), el('b', '', $t('这个对话能用的工具')), ...list, reset);
  }
  pop.addEventListener('beforetoggle', e => { if (e.newState === 'open') { drawPop(); const r = $('#addbtn').getBoundingClientRect(); pop.style.left = r.left + 'px'; pop.style.bottom = innerHeight - r.top + 8 + 'px'; } });
  function chips() {
    const { folders, tools } = setup();
    $('#chips').replaceChildren(...folders.map(f => { const c = el('span', 'chip'), b = el('button', '', base(f.path) + (f.readonly ? $t('（只读）') : '')), x = el('button', '', '✕'); b.title = f.path; b.onclick = () => show('files'); x.setAttribute('aria-label', $t('移除 ') + base(f.path)); x.onclick = guard(() => saveSetup({ folders: setup().folders.filter(y => y.path !== f.path) })); c.append(b, x); return c; }),
      ...(tools ? [(() => { const c = el('span', 'chip'), b = el('button', '', $t`工具已调整（${tools.length} 组）`); b.onclick = () => pop.showPopover(); c.append(b); return c; })()] : []));
  }

  window.files = {
    show, drawTabs, ref, opened: () => docs.map(d => d.root + '\0' + d.path),
    setupChanged() { setPicking(false); chips(); const ok = new Set(roots().map(r => r.path)); for (let i = docs.length; i--;) if (!ok.has(docs[i].root)) docs.splice(i, 1); if (typeof active !== 'string' && !docs.includes(active)) active = 'files'; if (!panel.hidden) select(active); else drawTabs(); },
    refresh() { window.mention?.stale(); if (panel.hidden) return; if (active === 'files') drawTree(); else if (typeof active !== 'string') drawDoc(active); },
  };
  $('#showpanel').onclick = toggle; $('#padd').onclick = addFolder; $('#prefresh').onclick = () => { $('#fq').value = ''; drawTree(); };
  $('#pselect').onclick = () => setPicking(true); $('#selend').onclick = () => setPicking(false); $('#seldel').onclick = guard(removePicked);
  $('#selall').onclick = () => { for (const r of shown()) if (r.item.path !== '.tmp') picked.set(r.dataset.key, r.item); paintPick(); };
  $('#selref').onclick = () => { const t = chosen(); setPicking(false); for (const x of t) quote(x.root, x.path); };
  $('#pfiles').addEventListener('keydown', e => { if (!picking) return; if (e.key === 'Escape') { e.preventDefault(); setPicking(false); } else if (e.key === 'Backspace' && e.metaKey) { e.preventDefault(); guard(removePicked)(); } });
  $('#pmax').onclick = () => panel.classList.toggle('max');
  const setW = w => { panel.style.width = Math.min(Math.max(w, 280), innerWidth - 420) + 'px'; };
  $('#pgrip').onpointerdown = e => { e.preventDefault(); const g = e.target, x = e.clientX, w = panel.offsetWidth; g.setPointerCapture(e.pointerId); g.onpointermove = m => setW(w + x - m.clientX); g.onpointerup = () => { g.onpointermove = g.onpointerup = null; sessionStorage.panelW = panel.offsetWidth; }; };
  if (innerWidth > 820) setW(Number(sessionStorage.panelW) || 400);
  panel.hidden = !sessionStorage.panel; remember(); drawTabs();
  addEventListener('focus', () => window.files.refresh());
})();
