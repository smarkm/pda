// 设置 → 团队：组织架构图。总管在上，下面一列一个团队。改了就存。
(() => {
  const $ = s => document.querySelector(s), { el, api, guard, toast, desk, loadInfo } = window.pda, info = () => window.pda.info();
  const dlg = $('#nodedlg'); let data, cur = null, node = null;
  const copy = x => JSON.parse(JSON.stringify(x)), org = () => data.orgs.find(o => o.id === cur);
  const TOOLS = ['files', 'shell', 'web', 'skills'], model = id => id ? info().models.find(m => m.id === id)?.name || id.split('::').pop().split('/').pop() : $t('跟总管一样'), isLocal = id => data.local.includes((id || '').split('::')[0]);

  async function draw() { data = await api('GET', '/orgs'); if (!org()) cur = data.orgs[0]?.id || null; paint(); }
  async function save(o) {
    const { id, ...body } = o; let r;
    try { r = await api(id ? 'PUT' : 'POST', '/orgs' + (id ? '/' + id : ''), body); } catch (e) { await draw(); throw e; }
    cur = r.id; await loadInfo(); await draw(); return r;
  }
  const fresh = name => { const used = new Set(data.orgs.map(o => o.name)); let n = name, i = 2; while (used.has(n)) n = name + ' ' + i++; return n; };
  const local = t => { const o = copy(t); const f = x => $t(x || ''); o.name = f(o.name); o.about = f(o.about); for (const p of [o.chief, ...o.teams.flatMap(t => [t, t.lead, ...t.members])]) if (p) { p.duty = f(p.duty); if (p.name) p.name = f(p.name); } return o; };      // 模板按界面语言填
  const create = guard(async t => { const o = t ? local(t) : { name: $t('我的团队'), chief: {}, teams: [{ name: $t('第一组'), members: [{ name: $t('成员') + ' 1' }] }] }; o.name = fresh(o.name); await save(o); toast($t`已建好「${o.name}」，点卡片可以改`); });

  function picker(first) {
    const w = el('div', 'orgpick'); if (first) w.append(el('p', 'note', $t('还没有团队。选一套开始，之后随便改：')));
    for (const t of data.templates) { const b = el('button', 'orgt'), x = local(t); b.append(el('b', '', x.name), el('span', 'note', x.about), el('span', 'who', x.teams.map(t => t.name + ' ' + t.members.length).join('　'))); b.onclick = () => create(t); w.append(b); }
    const b = el('button', 'orgt'); b.append(el('b', '', $t('从头搭')), el('span', 'note', $t('一个总管，一个组，一个人'))); b.onclick = () => create(null); w.append(b); return w;
  }
  function card(kind, name, p, o, click, at = '') {
    const b = el('button', 'node ' + kind), tags = el('span', 'ntags'), bad = p.local && !isLocal(p.model || o.chief.model || info().default_model); b.type = 'button';
    tags.append(el('span', 'tag', kind === 'boss' && !p.model ? $t('用输入框旁选的模型') : model(p.model))); if (p.local) tags.append(el('span', 'tag' + (bad ? ' m-ask' : ' m-auto'), bad ? $t('要选一个本地模型') : $t('只用本地')));
    const top = el('span', 'ntop'); top.append(el('b', '', name), el('span', 'nst'), window.pda.stateIcon('idle')); b.append(top, el('span', 'nduty', p.duty || $t('还没写职责')), tags); b.onclick = click; b.dataset.who = 'org:' + o.id + at; return b;
  }
  // 谁在忙：设置页开着时每两秒看一次，只改标记，不重画整张图
  let timer, who = {};
  const SAY = { waiting: $t('等你确认'), running: $t('干活中'), queued: $t('排队中'), team: $t('等手下'), ok: $t('做完了'), stopped: $t('已停止'), error: $t('没做成'), idle: $t('空闲') }, ORDER = ['waiting', 'running', 'team', 'queued'];
  const isBusy = x => ORDER.includes(x?.state), rank = x => isBusy(x) ? ORDER.indexOf(x.state) : 9 + x.ago, ago = s => s < 60 ? $t('刚刚') : s < 3600 ? $t`${Math.floor(s / 60)} 分钟前` : $t`${Math.floor(s / 3600)} 小时前`;
  const group = xs => { const g = {}; for (const x of xs) (g[x.who] ||= []).push(x); for (const k in g) g[k].sort((a, b) => rank(a) - rank(b)); return g; };
  const peek = x => guard(async () => { const s = await api('GET', '/sessions/' + x.sid); $('#dlg').close(); $('#teampop').hidePopover(); window.pda.open(s); });
  const span = s => s < 60 ? $t`${s} 秒` : s < 3600 ? $t`${Math.floor(s / 60)} 分 ${s % 60} 秒` : $t`${Math.floor(s / 3600)} 小时 ${Math.floor(s % 3600 / 60)} 分`;
  async function live() {
    clearTimeout(timer); if (!$('#dlg').open || $('#orgmap').offsetParent === null) return;
    const xs = await api('GET', '/orgs/live').catch(() => null); if (xs) { who = group(xs.filter(x => isBusy(x) || x.ago < 1800)); mark(); }      // 做完半小时后算空闲
    timer = setTimeout(live, 2000);
  }
  function mark() {
    for (const b of $('#orgtop').querySelectorAll('[data-org]')) b.classList.toggle('busy', Object.keys(who).some(k => k.split('/')[0] === 'org:' + b.dataset.org && isBusy(who[k][0])));
    for (const c of $('#orgmap').querySelectorAll('[data-who]')) {
      const all = who[c.dataset.who] || [], xs = all.filter(isBusy), x = xs[0], end = x ? null : all[0], st = (x || end)?.state || 'idle'; window.pda.stateIcon(st, c.querySelector('.si')).hidden = !!x; c.querySelector('.nst').textContent = x ? '' : SAY[st] + (end ? ' ' + ago(end.ago) : ''); c.classList.toggle('busy', !!x); c.classList.toggle('waits', x?.state === 'waiting');
      let l = c.nextElementSibling?.classList.contains('nlive') ? c.nextElementSibling : null; if (!x) { l?.remove(); continue; }
      if (!l) { l = el('button', 'nlive'); l.type = 'button'; l.append(window.pda.stateIcon(x.state), el('span', 'nsay'), el('span', 'ndo')); c.after(l); }
      window.pda.stateIcon(x.state, l.querySelector('.si')); l.className = 'nlive s-' + x.state; l.querySelector('.nsay').textContent = SAY[x.state] + (x.secs == null ? '' : ' ' + span(x.secs)) + (xs.length > 1 ? $t` · 共 ${xs.length} 件` : '');
      l.querySelector('.ndo').textContent = x.doing ? window.pda.doing(x.doing) : ''; l.title = $t`在「${window.pda.titled(x.chat)}」里，点开看过程`; l.onclick = peek(x);
    }
  }
  function paint() { paintMap(); mark(); live(); }
  function paintMap() {
    const o = org(), top = $('#orgtop'), map = $('#orgmap'); $('#orgmsg').textContent = data.bad.map(x => $tr(x)).join('\n');
    if (!data.orgs.length) { top.replaceChildren(); map.replaceChildren(picker(true)); return; }
    const tabs = el('div', 'chips'); for (const x of data.orgs) { const b = el('button', '', x.name); b.dataset.org = x.id; b.setAttribute('aria-pressed', String(x.id === cur)); b.onclick = () => { cur = x.id; paint(); }; tabs.append(b); }
    const add = el('button', '', $t('＋ 新架构')); add.setAttribute('aria-pressed', String(!o)); add.onclick = () => { cur = ''; paint(); }; tabs.append(add); top.replaceChildren(tabs);
    if (!o) { map.replaceChildren(picker(false)); return; }
    const bar = el('div', 'row orgbar'), use = el('button', 'pri', $t('用它开始对话')), more = el('button', 'ghost', '⋯'); more.setAttribute('aria-label', $t('更多'));
    use.onclick = () => { $('#dlg').close(); window.pda.useAssistant('org:' + o.id); };
    more.onclick = () => window.sidebar.popup(more, [[$t('重命名'), () => window.sidebar.ask($t('重命名'), o.name, async v => { await save({ ...o, name: v.slice(0, 40) }); })], [$t('复制一份'), guard(async () => { await save({ ...copy(o), id: undefined, name: fresh(o.name) }); })], desk && [$t('在访达中显示'), () => desk.reveal(data.folder)],
      [$t('删除…'), guard(async () => { if (!confirm($t`删除「${o.name}」这套架构？文件会挪到 ~/.pda/removed-orgs，用过它的对话会留着。`)) return; await api('DELETE', '/orgs/' + o.id); cur = null; await loadInfo(); await draw(); }), 'bad']]);
    bar.append(el('span', 'note', o.about), el('span', 'sp'), more, use);
    const chart = el('div', 'chart'), chief = el('div', 'chief'), cols = el('div', 'cols');
    chief.append(card('boss', $t('总管'), o.chief, o, () => edit(o, 'chief', o.chief)));
    o.teams.forEach((t, i) => {
      const c = el('div', 'team'), h = el('button', 'thead'); h.type = 'button'; h.append(el('b', '', t.name), el('span', 'nduty', t.duty || $t('还没写职责'))); h.title = $t('改这个团队'); h.onclick = () => edit(o, 'team', t, i); c.append(h);
      if (t.lead) c.append(card('lead', $t('组长'), t.lead, o, () => edit(o, 'team', t, i), '/' + t.name));
      t.members.forEach((m, k) => c.append(card('', m.name, m, o, () => edit(o, 'member', m, i, k), '/' + t.name + '/' + m.name)));
      const b = el('button', 'ghost addn', $t('＋ 成员')); b.disabled = t.members.length >= 12; b.onclick = () => edit(o, 'member', null, i); c.append(b); cols.append(c);
    });
    if (o.teams.length < 12) { const b = el('button', 'ghost team addt', $t('＋ 团队')); b.onclick = () => edit(o, 'team', null); cols.append(b); }
    chart.append(chief, cols); map.replaceChildren(bar, chart);
  }

  // ---- 改一个位置 ----
  let picked = new Set();
  function edit(o, kind, p, i, k) {
    node = { o, kind, p, i, k }; const team = kind === 'team', who = team ? p?.lead : p, isNew = !p;
    $('#ndt').textContent = kind === 'chief' ? $t('总管') : team ? (isNew ? $t('新团队') : $t('团队')) : isNew ? $t('新成员') : $t('成员');
    $('#ndnamel').hidden = kind === 'chief'; $('#ndname').value = p?.name || ''; $('#nddutyl').textContent = team ? $t('这个团队负责什么（总管靠它决定派给谁）') : $t('职责：负责什么、怎么做、不做什么'); $('#ndduty').value = p?.duty || '';
    $('#ndleadl').hidden = $('#ndleaddl').hidden = !team; $('#ndlead').checked = !!p?.lead; $('#ndleadd').value = p?.lead?.duty || '';
    window.pda.modelOptions($('#ndmodel'), kind === 'chief' ? $t('用输入框旁选的模型') : $t('跟总管一样'), who?.model); $('#ndlocal').checked = !!who?.local; $('#ndlocall').hidden = kind === 'chief';
    picked = new Set(who?.tools || TOOLS); drawTools(); $('#ndperson').hidden = team && !$('#ndlead').checked; $('#nddel').hidden = kind === 'chief' || isNew; $('#ndmsg').textContent = ''; dlg.showModal(); (kind === 'chief' ? $('#ndduty') : $('#ndname')).focus();
  }
  function drawTools() { $('#ndtools').replaceChildren(...info().tools.map(t => { const b = el('button', '', $tr(t.name)); b.type = 'button'; b.setAttribute('aria-pressed', String(picked.has(t.id))); b.onclick = () => { picked.has(t.id) ? picked.delete(t.id) : picked.add(t.id); drawTools(); }; return b; })); }
  $('#ndlead').onchange = () => { $('#ndperson').hidden = !$('#ndlead').checked; };
  const put = async f => { const { id } = node.o, o = copy(node.o); f(o); try { await save({ ...o, id }); dlg.close(); } catch (e) { $('#ndmsg').textContent = e.message; } };
  dlg.querySelector('form').onsubmit = guard(async e => {
    e.preventDefault(); const { kind, p, i, k } = node, name = $('#ndname').value.trim(); if (kind !== 'chief' && !name) { $('#ndmsg').textContent = $t('先填名字'); return; }
    const person = duty => ({ duty: duty.trim(), model: $('#ndmodel').value || null, tools: [...picked], local: kind !== 'chief' && $('#ndlocal').checked });
    await put(o => {
      if (kind === 'chief') o.chief = person($('#ndduty').value);
      else if (kind === 'member') { const m = { name, ...person($('#ndduty').value) }; p ? o.teams[i].members[k] = m : o.teams[i].members.push(m); }
      else { const lead = $('#ndlead').checked ? person($('#ndleadd').value) : null, t = { name, duty: $('#ndduty').value.trim(), lead }; p ? Object.assign(o.teams[i], t) : o.teams.push({ ...t, members: [{ name: $t('成员') + ' 1' }] }); }
    });
  });
  $('#nddel').onclick = guard(async () => {
    const { o, kind, p, i, k } = node; if (kind === 'member' && o.teams[i].members.length === 1) { $('#ndmsg').textContent = $t('团队里至少要有一个人，不要的话删掉整个团队'); return; }
    if (kind === 'team' && !confirm($t`删除团队「${p.name}」和里面的 ${p.members.length} 个人？`)) return;
    await put(x => { kind === 'team' ? x.teams.splice(i, 1) : x.teams[i].members.splice(k, 1); });
  });
  $('#ndno').onclick = () => dlg.close();

  // ---- 对话里一键看团队：谁在忙、谁做完了、谁闲着，点一下看他的过程 ----
  const pop = $('#teampop'); let popTimer, rows = {}, popOrg;
  async function popLive() {
    clearTimeout(popTimer); if (!pop.matches(':popover-open')) return;
    const id = window.pda.current()?.id, xs = id ? await api('GET', '/orgs/live?chat=' + encodeURIComponent(id)).catch(() => null) : []; if (!pop.matches(':popover-open')) return;
    if (xs) {
      const g = group(xs), n = {};
      for (const [k, r] of Object.entries(rows)) {
        const x = g[k]?.[0], st = x?.state || 'idle', on = isBusy(x); n[on && st !== 'team' ? 'busy' : st] = (n[on && st !== 'team' ? 'busy' : st] || 0) + 1; window.pda.stateIcon(st, r.icon); r.b.className = 'trow s-' + st; r.b.disabled = !x || x.sid === id;
        r.say.textContent = SAY[st] + (x?.secs != null ? ' ' + span(x.secs) : x?.ago != null ? ' ' + ago(x.ago) : ''); r.doing.textContent = x?.doing ? window.pda.doing(x.doing) : ''; r.b.title = x && x.sid !== id ? $t('点开看过程') : ''; r.b.onclick = x ? peek(x) : null;
        r.halt.hidden = !on || k.split('/').length < 2; r.halt.onclick = guard(async () => { r.halt.disabled = true; try { await api('POST', `/sessions/${x.sid}/stop`); } finally { r.halt.disabled = false; } await popLive(); });
      }
      pop.querySelector('.tsum').textContent = [n.busy && $t`${n.busy} 个在忙`, n.ok && $t`${n.ok} 个做完`, n.error && $t`${n.error} 个没做成`].filter(Boolean).join($t('，')) || $t('都闲着');
    }
    popTimer = setTimeout(popLive, 1500);
  }
  async function openPop(at) {
    data = await api('GET', '/orgs'); popOrg = window.pda.teamId(); const o = data.orgs.find(x => x.id === popOrg); if (!o) { toast($t('这套架构已经删掉了')); return; }
    rows = {}; const head = el('div', 'thd'), list = el('div', 'tlist'), all = el('button', 'ghost', $t('打开架构图'));
    const row = (name, at) => { const b = el('button', 'trow'), r = rows['org:' + o.id + at] = { b, icon: window.pda.stateIcon('idle'), say: el('span', 'tsay', $t('空闲')), doing: el('span', 'tdo') }; b.type = 'button'; b.append(r.icon, el('b', '', name), r.say, r.doing); r.halt = el('button', 'ghost thalt', $t('停掉他')); r.halt.type = 'button'; r.halt.hidden = true; r.halt.title = $t('只停这一个人，总管会知道'); const line = el('div', 'tline'); line.append(b, r.halt); list.append(line); };
    row($t('总管'), ''); for (const t of o.teams) { list.append(el('div', 'tname', t.name)); if (t.lead) row($t('组长'), '/' + t.name); for (const m of t.members) row(m.name, '/' + t.name + '/' + m.name); }
    all.type = 'button'; all.onclick = () => { pop.hidePopover(); cur = o.id; window.settings.open('team'); }; head.append(el('b', '', o.name), el('span', 'tsum note'), el('span', 'sp'), all); pop.replaceChildren(head, list);
    const r = at.getBoundingClientRect(), w = Math.min(400, innerWidth - 24); pop.style.width = w + 'px'; pop.style.left = Math.max(12, Math.min(r.left, innerWidth - w - 12)) + 'px'; pop.style.bottom = innerHeight - r.top + 8 + 'px'; pop.style.maxHeight = r.top - 20 + 'px'; pop.showPopover(); await popLive();
  }
  function opener(b) { let was = false; b.addEventListener('pointerdown', () => { was = pop.matches(':popover-open'); }); b.addEventListener('click', guard(async () => { if (was || pop.matches(':popover-open')) { was = false; pop.hidePopover(); return; } await openPop(b); })); }
  opener($('#teambtn'));
  window.orgs = { draw, opener };
})();
