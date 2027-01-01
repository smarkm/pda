// 右侧面板：文件、改动、预览。以及输入框旁「＋」里的文件夹和工具设置。
(() => {
  const $ = s => document.querySelector(s), panel = $('#panel'), tree = $('#tree'), doc = $('#pdoc'), tabsEl = $('#ptabs');
  const { el, api, guard, toast, md, desk, setup, saveSetup } = window.pda;
  const base = p => p.split('/').filter(Boolean).pop() || '/';
  const q = o => new URLSearchParams(o).toString(), MAC = /Mac/.test(navigator.platform);
  const openDirs = new Set(), docs = [], drafts = new Map(); let active = 'files', searching = 0;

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
      const d = el('div', 'ttab' + (active === t ? ' on' : '') + (dirty(t) ? ' dirty' : '')), b = el('button', '', name); b.title = title || name; b.onclick = () => select(t); d.append(b);
      if (closable) { const x = el('button', '', '✕'); x.setAttribute('aria-label', $t('关闭 ') + name); x.onclick = () => { if (!drop(t)) return; const i = docs.indexOf(t); docs.splice(i, 1); select(active === t ? docs[i] || docs[i - 1] || 'files' : active); }; d.append(x); }
      return d;
    };
    tabsEl.replaceChildren(tab('files', $t('文件')), tab('changes', $t('改动') + (n ? ' ' + n : '')), ...docs.map(d => tab(d, base(d.path), d.root + '/' + d.path, true)));
  }

  // ---- 改文本文件 ----
  // 草稿按文件记，切标签、换对话、助手改了别的文件，都不会冲掉没保存的字。没关 PDA 就一直在
  const keyOf = d => d.root + '\0' + d.path, dirty = d => { const x = drafts.get(keyOf(d)); return !!x && x.text !== x.saved; };
  const drop = d => { if (dirty(d) && !confirm($t`「${base(d.path)}」还没保存，放弃修改？`)) return false; drafts.delete(keyOf(d)); return true; };
  const save = guard(async d => {
    const x = drafts.get(keyOf(d)); if (!x || x.busy) return; x.busy = true;
    try {
      const text = x.text, put = version => api('PUT', '/fs/write', { root: d.root, path: d.path, text, version });
      let r = await put(x.version); if (r.conflict) { if (!confirm($t('这个文件在别处改过了。用你现在的内容覆盖？'))) return; r = await put(''); }
      x.version = r.version; x.saved = text; toast($t('已保存')); paintDraft(d);
    } finally { x.busy = false; }
  });
  function paintDraft(d) { drawTabs(); if (doc.shown !== d) return; const on = dirty(d), s = doc.querySelector('.dsave'), c = doc.querySelector('.dend'); if (s) s.disabled = !on; if (c) c.textContent = on ? $t('放弃修改') : $t('完成'); }
  function editor(d, bar) {
    const x = drafts.get(keyOf(d)), t = el('textarea', 'dedit'), s = el('button', 'pri dsave', $t('保存')), c = el('button', 'ghost dend', $t('完成'));
    t.value = x.text; t.spellcheck = false; t.setAttribute('aria-label', d.path); s.title = MAC ? '⌘S' : 'Ctrl+S';
    t.oninput = () => { const was = dirty(d); x.text = t.value; if (dirty(d) !== was) paintDraft(d); };
    t.onscroll = () => x.top = t.scrollTop; s.onclick = () => save(d); c.onclick = () => { if (drop(d)) { drawTabs(); drawDoc(d); } };
    bar.append(c, s); return t;
  }
  addEventListener('keydown', e => { if ((MAC ? e.metaKey : e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 's' && !panel.hidden && typeof active !== 'string' && drafts.has(keyOf(active))) { e.preventDefault(); if (dirty(active)) save(active); } });

  // ---- 文件树 ----
  const roots = () => { const s = setup(); return [{ path: s.workspace, main: true }, ...s.folders]; };
  const abs = (root, path) => path ? root.replace(/\/$/, '') + '/' + path : root;
  const ref = (root, path) => '`' + (root === setup().workspace && path ? path : abs(root, path)) + '` ';
  const quote = (root, path) => { const t = ref(root, path), i = $('#input'); i.setRangeText(t, i.selectionStart, i.selectionEnd, 'end'); i.dispatchEvent(new Event('input')); i.focus(); };
  const act = (icon, label, f) => { const b = el('button', 'ghost act', icon); b.title = label; b.setAttribute('aria-label', label); b.onclick = e => { e.stopPropagation(); f(); }; return b; };
  const actions = (root, path) => { const s = el('span', 'acts'); s.append(act('@', $t('引用到对话'), () => quote(root, path))); if (desk) s.append(act('↗', $t('在访达中显示'), () => desk.reveal(abs(root, path)))); return s; };

  // ---- 选择：和访达一样，单击选中，Shift 连选，⌘（其他系统 Ctrl）加选；双击或小图标打开 ----
  const picked = new Map(); let anchor = null;      // 键 → {root, path, dir}
  const shown = () => [...tree.querySelectorAll('.frow[data-key]')].filter(r => r.offsetParent);
  function paintPick() {
    // 选中后，操作按钮就出现在搜索框那一行，离文件最近；高度一样，下面的列表不会跳
    $('#selbar').hidden = !picked.size; $('#pfiles .fbar').hidden = !!picked.size; $('#seldel').hidden = !desk; $('#treehint').textContent = $t`双击打开，Shift 连选，${MAC ? '⌘' : 'Ctrl'} 加选，右键更多操作`;
    for (const r of tree.querySelectorAll('.frow[data-key]')) { const on = picked.has(r.dataset.key); r.classList.toggle('sel', on); r.setAttribute('aria-selected', String(on)); }
    $('#selnum').textContent = $t`已选 ${picked.size} 个`;
  }
  function clearPick() { picked.clear(); anchor = null; paintPick(); }
  function pick(r, how) {
    const rows = shown(), i = rows.indexOf(r), from = how === 'range' ? rows.findIndex(x => x.dataset.key === anchor) : -1, put = x => picked.set(x.dataset.key, x.item);
    if (from >= 0) { picked.clear(); rows.slice(Math.min(i, from), Math.max(i, from) + 1).forEach(put); }
    else { if (how !== 'add') picked.clear(); how === 'add' && picked.has(r.dataset.key) ? picked.delete(r.dataset.key) : put(r); anchor = r.dataset.key; }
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
    clearPick(); $('#fq').value = ''; drawTabs(); window.mention?.stale(); drawTree();
    toast(failed.length ? $t`${failed.length} 项没删掉：${failed[0].error}` : $t`已把 ${gone.length} 项移到废纸篓`);
  }

  // 右键菜单：点在没选中的文件上，先选中它
  function menu(e, r) {
    e.preventDefault(); if (!picked.has(r.dataset.key)) pick(r);
    const pop = $('#menupop'), one = picked.size === 1, x = r.item, add = (name, f, cls) => { const b = el('button', cls || '', name); b.onclick = () => { pop.hidePopover(); f(); }; pop.append(b); };
    if (pop.parentNode !== document.body) document.body.append(pop);      // 上次可能在弹窗里用过
    pop.replaceChildren(); if (one) add(x.dir ? $t('展开或收起') : $t('打开'), r.open);
    if (one && !x.dir && desk?.openFile) add($t('用系统应用打开'), () => outside(x.root, x.path));
    add($t('引用到对话'), () => $('#selref').click()); if (one && desk) add($t('在访达中显示'), () => desk.reveal(abs(x.root, x.path)));
    if (desk) add(one ? $t('移到废纸篓…') : $t`把 ${picked.size} 项移到废纸篓…`, guard(removePicked), 'bad');
    pop.showPopover(); const w = pop.getBoundingClientRect(); pop.style.left = Math.min(e.clientX, innerWidth - w.width - 8) + 'px'; pop.style.top = Math.min(e.clientY, innerHeight - w.height - 8) + 'px';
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
    r.dataset.key = key; r.item = { root, path, dir }; if (picked.has(key)) r.classList.add('sel');
    r.addEventListener('click', e => {
      if (e.target.closest('.acts') || (dir && e.target.classList.contains('tw'))) return;
      if (e.detail === 0) return r.open();                       // 键盘上按回车
      pick(r, e.shiftKey ? 'range' : (MAC ? e.metaKey : e.ctrlKey) ? 'add' : ''); b.focus({ preventScroll: true });
    });
    r.addEventListener('contextmenu', e => menu(e, r));
    r.addEventListener('dblclick', e => { if (!e.target.closest('.acts') && !(dir && e.target.classList.contains('tw')) && !e.shiftKey && !e.metaKey && !e.ctrlKey) r.open(); });
    r.append(b, acts); w.append(r);
    if (!dir) { r.open = () => openDoc(root, path); const o = act('', $t('打开'), r.open); o.innerHTML = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 10s3-5.5 8-5.5S18 10 18 10s-3 5.5-8 5.5S2 10 2 10z"/><circle cx="10" cy="10" r="2.4"/></svg>'; acts.prepend(o); return w; }
    const kids = el('div', 'kids'); w.append(kids);
    const set = on => { b.setAttribute('aria-expanded', on); kids.hidden = !on; if (on) { openDirs.add(key); fill(kids, root, path); } else openDirs.delete(key); };
    r.open = () => set(kids.hidden); r.set = set; b.firstChild.onclick = r.open; set(openDirs.has(key)); return w;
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
  // 能预览的在这里开；视频、压缩包这类看不了的，直接交给系统默认的应用
  const openDoc = guard(async (root, path, here) => {
    let d = docs.find(x => x.root === root && x.path === path);
    if (!d && !here && desk?.openFile) { const f = await api('GET', '/fs/read?' + q({ root, path })).catch(() => null); if (['binary', 'large'].includes(f?.kind)) return outside(root, path); d = docs.find(x => x.root === root && x.path === path); }
    if (!d) docs.push(d = { root, path, source: false }); show(d);
  });
  // 从访达用 PDA 打开的文件或文件夹。当前对话或某个项目本来就含它，就在那里打开；否则新对话临时用它所在的文件夹
  async function arrive(path, isDir) {
    const dir = isDir ? path : path.slice(0, path.lastIndexOf('/')) || '/', holds = r => dir === r || dir.startsWith(r.replace(/\/$/, '') + '/'), best = rs => rs.filter(holds).sort((a, b) => b.length - a.length)[0];
    if (isDir ? setup().workspace !== path : !best(roots().map(r => r.path))) {
      const p = (await api('GET', '/projects')).find(p => isDir ? p.workspace === path : best([p.workspace, ...(p.folders || []).map(f => f.path)]));
      if (p) window.pda.draft(p); else window.pda.visit(dir);
    } else if (window.dash?.on()) { const c = window.pda.current(); if (c) window.pda.open(c); else { const at = setup().workspace; window.pda.draft(); if (setup().workspace !== at) window.pda.visit(at); } }
    if (isDir) return show('files'); const root = best(roots().map(r => r.path)); await openDoc(root, path.slice(root.replace(/\/$/, '').length + 1), true);      // 不再交给系统：系统默认的可能就是 PDA
  }
  const outside = guard(async (root, path) => {
    const r = await desk.openFile(abs(root, path)), name = path.split('/').pop();
    toast(!r ? $t`已用系统应用打开 ${name}` : r === 'runs' ? $t('这类文件一打开就会运行，所以只在访达里显示了') : r === 'noapp' ? $t('没有能打开这种文件的应用') : $t('文件不在了，刷新看看'));
  });
  async function drawDoc(d) {
    const draft = drafts.get(keyOf(d)); if (draft && doc.shown === d && doc.querySelector('.dedit')) return;      // 正在改，别重画
    const bar = el('div', 'dbar'), body = el('div', 'dbody'), isMd = /\.(md|markdown)$/i.test(d.path), top = d === doc.shown ? doc.lastChild?.scrollTop : 0;
    const p = el('span', 'path2', d.path); p.title = abs(d.root, d.path); bar.append(p);
    if (desk?.openFile) { const o = el('button', 'ghost', $t('用系统应用打开')); o.onclick = () => outside(d.root, d.path); bar.append(o); }
    if (isMd && !draft) { const b = el('button', 'ghost', d.source ? $t('看排版') : $t('看原文')); b.onclick = () => { d.source = !d.source; drawDoc(d); }; bar.append(b); }
    bar.append(actions(d.root, d.path));
    if (draft) { const t = editor(d, bar); doc.replaceChildren(bar, t); doc.shown = d; paintDraft(d); t.scrollTop = draft.top || 0; t.focus({ preventScroll: true }); return; }
    try {
      const f = await api('GET', '/fs/read?' + q({ root: d.root, path: d.path })); if (active !== d) return;
      if (f.kind === 'text') {
        const b = el('button', 'ghost', $t('编辑')), ro = setup().folders.some(x => x.path === d.root && x.readonly); b.disabled = ro; if (ro) b.title = $t('这个文件夹设成了只读');
        b.onclick = () => { const s = f.content.replace(/\r\n/g, '\n'), k = body.scrollTop / Math.max(1, body.scrollHeight - body.clientHeight); drafts.set(keyOf(d), { text: s, saved: s, version: f.version }); drawDoc(d).then(() => { const t = doc.querySelector('.dedit'); t.setSelectionRange(0, 0); t.scrollTop = k * (t.scrollHeight - t.clientHeight); }); };
        bar.lastChild.before(b);
      }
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
    const pic = el('button', 'wide', $t('添加图片…')); pic.onclick = () => { pop.hidePopover(); $('#shotfile').click(); };
    const list = all.map(t => { const l = el('label', 'mrow'), c = el('input'); c.type = 'checkbox'; c.checked = on.has(t.id); c.onchange = guard(async () => { c.checked ? on.add(t.id) : on.delete(t.id); await saveSetup({ tools: all.map(x => x.id).filter(x => on.has(x)) }); drawPop(); }); l.append(c, el('span', '', t.name), el('span', 'note', t.id.startsWith('mcp:') ? $t('工具服务') : '')); return l; });
    const reset = el('button', 'ghost', $t('恢复助手默认')); reset.hidden = !tools; reset.onclick = guard(async () => { await saveSetup({ tools: null }); drawPop(); });
    pop.replaceChildren(pic, add, el('div', 'note', folders.length ? $t`已添加 ${folders.length} 个文件夹` : $t('助手只能碰主文件夹和你添加的文件夹')), el('b', '', $t('这个对话能用的工具')), ...list, reset);
  }
  pop.addEventListener('beforetoggle', e => { if (e.newState === 'open') { drawPop(); const r = $('#addbtn').getBoundingClientRect(); pop.style.left = r.left + 'px'; pop.style.bottom = innerHeight - r.top + 8 + 'px'; } });
  function chips() {
    const { folders, tools } = setup();
    const OK = { 'cmd:files': $t('改文件都不问'), write: $t('写文件不问'), 'web:public': $t('打开网页不问') }, id = window.pda.current()?.id;
    const free = window.pda.grants().filter(g => g !== 'write' || !window.pda.grants().includes('cmd:files')).map(g => { const c = el('span', 'chip free'), x = el('button', '', '✕'); x.title = $t('以后重新问我'); x.setAttribute('aria-label', $t('以后重新问我') + $t('：') + OK[g]); x.onclick = guard(async () => { await api('DELETE', `/sessions/${id}/grants/${encodeURIComponent(g)}`); if (g === 'cmd:files') await api('DELETE', `/sessions/${id}/grants/write`); }); c.append(el('span', '', OK[g]), x); return c; });
    $('#chips').replaceChildren(...free, ...folders.map(f => { const c = el('span', 'chip'), b = el('button', '', base(f.path) + (f.readonly ? $t('（只读）') : '')), x = el('button', '', '✕'); b.title = f.path; b.onclick = () => show('files'); x.setAttribute('aria-label', $t('移除 ') + base(f.path)); x.onclick = guard(() => saveSetup({ folders: setup().folders.filter(y => y.path !== f.path) })); c.append(b, x); return c; }),
      ...(tools ? [(() => { const c = el('span', 'chip'), b = el('button', '', $t`工具已调整（${tools.length} 组）`); b.onclick = () => pop.showPopover(); c.append(b); return c; })()] : []));
  }

  window.files = {
    show, drawTabs, chips, ref, arrive, opened: () => docs.map(d => d.root + '\0' + d.path),
    setupChanged() { clearPick(); chips(); const ok = new Set(roots().map(r => r.path)); for (let i = docs.length; i--;) if (!ok.has(docs[i].root)) docs.splice(i, 1); if (typeof active !== 'string' && !docs.includes(active)) active = 'files'; if (!panel.hidden) select(active); else drawTabs(); },
    refresh() { window.mention?.stale(); if (panel.hidden) return; if (active === 'files') drawTree(); else if (typeof active !== 'string') drawDoc(active); },
  };
  $('#showpanel').onclick = toggle; $('#padd').onclick = addFolder; $('#prefresh').onclick = () => { $('#fq').value = ''; drawTree(); };
  $('#selend').onclick = clearPick; $('#seldel').onclick = guard(removePicked);
  $('#selall').onclick = () => { for (const r of shown()) if (r.item.path !== '.tmp') picked.set(r.dataset.key, r.item); paintPick(); };
  $('#selref').onclick = () => { const t = chosen(); clearPick(); for (const x of t) quote(x.root, x.path); };
  $('#pfiles').addEventListener('click', e => { if (picked.size && !e.target.closest('.frow, .fbar, #selbar')) clearPick(); });
  tree.addEventListener('keydown', e => {
    const r = e.target.closest('.frow[data-key]'), cmd = MAC ? e.metaKey : e.ctrlKey, stop = () => { e.preventDefault(); e.stopPropagation(); };
    if (e.key === 'Escape' && picked.size) { stop(); clearPick(); }
    else if (cmd && e.key === 'a') { stop(); $('#selall').click(); }
    else if (picked.size && desk && (e.key === 'Delete' || (e.key === 'Backspace' && e.metaKey))) { stop(); guard(removePicked)(); }
    else if (r && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { const rows = shown(), n = rows[rows.indexOf(r) + (e.key === 'ArrowDown' ? 1 : -1)]; if (n) { stop(); pick(n, e.shiftKey ? 'range' : ''); n.querySelector('.fname').focus(); } }
    else if (r?.set && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) { stop(); r.set(e.key === 'ArrowRight'); }
  });
  $('#pmax').onclick = () => panel.classList.toggle('max');
  const setW = w => { panel.style.width = Math.min(Math.max(w, 280), innerWidth - 420) + 'px'; };
  $('#pgrip').onpointerdown = e => { e.preventDefault(); const g = e.target, x = e.clientX, w = panel.offsetWidth; g.setPointerCapture(e.pointerId); g.onpointermove = m => setW(w + x - m.clientX); g.onpointerup = () => { g.onpointermove = g.onpointerup = null; sessionStorage.panelW = panel.offsetWidth; }; };
  if (innerWidth > 820) setW(Number(sessionStorage.panelW) || 400);
  panel.hidden = !sessionStorage.panel; remember(); drawTabs();
  addEventListener('focus', () => window.files.refresh());
})();
