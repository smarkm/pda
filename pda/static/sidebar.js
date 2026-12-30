// 侧栏：定时任务入口、项目、对话。以及项目设置。
(() => {
  const $ = s => document.querySelector(s), box = $('#list'), menu = $('#menupop');
  const { el, api, guard, toast, open, draft, current } = window.pda;
  const base = p => p.split('/').filter(Boolean).pop() || '/', FEW = 6;
  const store = { get: k => { try { return JSON.parse(localStorage[k]); } catch { return null; } }, set: (k, v) => { try { localStorage[k] = JSON.stringify(v); } catch {} } };
  let sessions = [], projects = [], sig = '', timer; const closed = new Set(store.get('closedProjects') || []), full = new Set(); let showHidden = false;

  function popup(anchor, items) {
    menu.replaceChildren(...items.filter(Boolean).map(x => { if (x instanceof Node) return x; const [t, f, cls] = x; const b = el('button', cls || '', t); b.onclick = () => { menu.hidePopover(); f(); }; return b; }));
    const host = anchor.closest('dialog') || document.body; if (menu.parentNode !== host) host.append(menu);      // 弹窗开着时，它外面的东西都点不了，菜单要放进弹窗里
    menu.showPopover(); const r = anchor.getBoundingClientRect();
    menu.style.left = Math.min(r.left, innerWidth - menu.offsetWidth - 8) + 'px'; menu.style.top = Math.min(r.bottom + 4, innerHeight - menu.offsetHeight - 8) + 'px';
  }
  const iconBtn = (t, label, f) => { const b = el('button', 'x', t); b.title = label; b.setAttribute('aria-label', label); b.onclick = e => { e.stopPropagation(); f(b); }; return b; };

  function item(s) {
    const d = el('div', 'item' + (s.id === current()?.id && !window.dash?.on() ? ' on' : '') + (s.unread ? ' unread' : '')), b = el('button', '', window.pda.titled(s.title));
    b.title = `${window.pda.titled(s.title)}\n${s.workspace}`; b.onclick = () => { open(s); for (const x of sessions) if (x.id === s.id) x.unread = 0; draw(); }; d.append(b);
    const t = s.state === 'waiting' ? $t('等你确认') : s.state === 'running' ? $t('进行中') : s.unread ? '●' : ''; if (t) { const g = el('span', 'tag ' + s.state, t); if (t === '●') g.title = $t('有新结果'); d.append(g); }
    d.append(iconBtn('⋯', $t('更多'), a => popup(a, [
      [$t('重命名'), () => ask($t('重命名对话'), s.title, async v => { window.pda.renamed(await api('PATCH', '/sessions/' + s.id, { title: v })); refresh(); })],
      ...projects.filter(p => p.id !== s.project && !p.hidden).map(p => [$t`移到「${p.name}」`, guard(async () => { window.pda.renamed(await api('PATCH', '/sessions/' + s.id, { project: p.id })); refresh(); })]),
      s.project && [$t('移出项目'), guard(async () => { window.pda.renamed(await api('PATCH', '/sessions/' + s.id, { project: null })); refresh(); })],
      [$t('删除…'), guard(async () => { if (!confirm($t`删除「${window.pda.titled(s.title)}」？对话记录和撤销记录都会删掉，已改的文件不受影响。`)) return; await api('DELETE', '/sessions/' + s.id); if (current()?.id === s.id) draft(); refresh(); }), 'bad'],
    ])));
    return d;
  }
  function some(key, list) {
    const cur = current()?.id, show = full.has(key) ? list : list.filter((s, i) => i < FEW || s.id === cur || s.state !== 'idle' || s.unread), out = show.map(item);
    if (show.length < list.length || full.has(key) && list.length > FEW) { const b = el('button', 'ghost more', full.has(key) ? $t('收起') : $t`显示全部 ${list.length} 个`); b.onclick = () => { full.has(key) ? full.delete(key) : full.add(key); draw(); }; out.push(b); }
    return out;
  }
  function draw() {
    const top = box.scrollTop, loose = sessions.filter(s => !projects.some(p => p.id === s.project)), head = el('div', 'sect'), out = [];
    head.append(el('span', '', $t('项目')), iconBtn($t('＋'), $t('新项目'), newProject)); out.push(head);
    if (!projects.length) out.push(el('p', 'note pad0', $t('一个项目绑定一个文件夹，相关对话都放在里面。')));
    const away = projects.filter(p => p.hidden), busy = away.length ? sessions.filter(s => away.some(p => p.id === s.project) && (s.unread || s.state === 'waiting')).length : 0;
    for (const p of [...projects.filter(p => !p.hidden), ...(away.length ? [null] : []), ...(showHidden ? away : [])]) {
      if (!p) { const r = el('div', 'item hid'), b = el('button', '', showHidden ? $t('收起隐藏的项目') : $t`已隐藏 ${away.length} 个项目`); b.setAttribute('aria-expanded', String(showHidden)); b.onclick = () => { showHidden = !showHidden; draw(); }; r.append(b); if (busy && !showHidden) { const g = el('span', 'tag waiting', busy); g.title = $t('隐藏的项目里有新结果或等你确认'); r.append(g); } out.push(r); continue; }
      const on = !closed.has(p.id), mine = sessions.filter(s => s.project === p.id), h = el('div', 'item proj' + (p.hidden ? ' away' : '') + (window.pda.draftProject()?.id === p.id && !current() && !window.dash?.on() ? ' on' : '')), b = el('button');
      b.append(el('span', 'tw', '›'), el('span', '', ' ' + p.name)); b.title = p.workspace; b.setAttribute('aria-expanded', on); b.onclick = () => { on ? closed.add(p.id) : closed.delete(p.id); store.set('closedProjects', [...closed]); draw(); }; h.append(b);
      if (!on) { const n = mine.filter(s => s.unread || s.state === 'waiting').length; if (n) h.append(el('span', 'tag waiting', n)); }
      h.append(iconBtn('⋯', $t('更多'), a => popup(a, [[$t('项目设置…'), () => edit(p)], [$t('新建定时任务…'), () => window.schedules.edit({ project: p.id })],
        [p.hidden ? $t('恢复显示') : $t('隐藏'), guard(async () => { await api('PUT', `/projects/${p.id}/hidden`, { hidden: !p.hidden }); if (away.length === 1 && p.hidden) showHidden = false; if (!p.hidden) toast($t('已隐藏，点「已隐藏」那一行可以找回')); refresh(); })],
        [$t('删除项目…'), guard(async () => { if (!confirm($t`删除项目「${p.name}」？对话会保留，移到下方的「对话」里；挂在它上面的定时任务会停用。文件夹里的文件不受影响。`)) return; await api('DELETE', '/projects/' + p.id); if (!current()) draft(); refresh(); }), 'bad']])),
        iconBtn($t('＋'), $t`在「${p.name}」里新建对话`, () => draft(p)));
      out.push(h); if (on) { const k = el('div', 'inproj'); k.append(...(mine.length ? some(p.id, mine) : [el('p', 'note pad0', $t('还没有对话'))])); out.push(k); }
    }
    if (loose.length) out.push(el('div', 'sect', $t('对话')), ...some('', loose));
    box.replaceChildren(...out); box.scrollTop = top;
  }
  function refresh() {
    clearTimeout(timer); timer = setTimeout(async () => {
      const got = await Promise.all([api('GET', '/sessions'), api('GET', '/projects')]).catch(() => null); if (!got) return;
      [sessions, projects] = got; const c = sessions.find(s => s.id === current()?.id); if (c) { window.pda.renamed(c); c.unread = 0; }
      const n = sessions.filter(s => s.unread || s.state === 'waiting').length; window.desktop?.badge?.(n);
      const now = JSON.stringify([sessions.map(s => [s.id, s.title, s.project, s.state, s.unread]), projects, current()?.id, window.dash?.on(), window.pda.draftProject()?.id]);
      if (now !== sig) { sig = now; draw(); }
    }, 60);
  }

  // ---- 小输入框 ----
  function ask(title, value, done, hint = '') {
    const d = $('#ask1'), i = $('#ask1v'); $('#ask1t').textContent = title; i.value = value; i.placeholder = hint; i.maxLength = hint ? 500 : 80;
    d.querySelector('form').onsubmit = guard(async e => { e.preventDefault(); if (!i.value.trim()) return; d.close(); await done(i.value.trim()); }); $('#ask1no').onclick = () => d.close(); d.showModal(); i.select();
  }

  // ---- 项目设置 ----
  const newProject = guard(async () => { const ws = await window.pda.pickFolder($t('项目用哪个文件夹？')); if (ws) edit({ name: base(ws), workspace: ws, folders: [], instruction: '' }); });
  function edit(p) {
    const d = $('#projdlg'), info = window.pda.info(), folders = p.folders.map(f => ({ ...f }));
    $('#projt').textContent = p.id ? $t('项目设置') : $t('新项目'); $('#pname').value = p.name; $('#pws').textContent = window.pda.tilde(p.workspace); $('#pws').title = p.workspace; $('#pins').value = p.instruction || ''; $('#pmsg').textContent = '';
    window.pda.options($('#pas'), info.assistants, $t('用默认助手'), p.assistant); window.pda.modelOptions($('#pmo'), $t('跟随助手'), p.model);
    const drawF = () => $('#pfold').replaceChildren(...folders.map((f, i) => { const l = el('div', 'line'), t = el('span', 'path2', window.pda.tilde(f.path)), r = el('button', '', f.readonly ? $t('只读') : $t('可写')), x = el('button', 'ghost', '✕'); t.title = f.path; r.onclick = () => { f.readonly = !f.readonly; drawF(); }; x.setAttribute('aria-label', $t('移除')); x.onclick = () => { folders.splice(i, 1); drawF(); }; l.append(t, r, x); return l; })); drawF();
    $('#paddf').onclick = async () => { const f = await window.pda.pickFolder($t('添加哪个文件夹？')); if (f && f !== p.workspace && !folders.some(x => x.path === f)) { folders.push({ path: f, readonly: false }); drawF(); } };
    $('#pno').onclick = () => d.close();
    $('#pyes').onclick = async () => {
      const v = { name: $('#pname').value.trim(), workspace: p.workspace, folders, tools: p.tools || null, assistant: $('#pas').value || null, model: $('#pmo').value || null, instruction: $('#pins').value };
      try { const saved = await api(p.id ? 'PUT' : 'POST', '/projects' + (p.id ? '/' + p.id : ''), v); d.close(); if (!p.id || !current() && window.pda.draftProject()?.id === p.id) draft(saved); refresh(); }
      catch (e) { $('#pmsg').className = 'msg bad'; $('#pmsg').textContent = e.message; }
    };
    d.showModal();
  }
  window.sidebar = { refresh, popup, ask, sessions: () => sessions, projects: () => projects };
  $('#scheds').onclick = () => window.schedules.show();
})();
