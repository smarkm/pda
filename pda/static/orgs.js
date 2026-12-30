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
  function card(kind, name, p, o, click) {
    const b = el('button', 'node ' + kind), tags = el('span', 'ntags'), bad = p.local && !isLocal(p.model || o.chief.model || info().default_model); b.type = 'button';
    tags.append(el('span', 'tag', kind === 'boss' && !p.model ? $t('用输入框旁选的模型') : model(p.model))); if (p.local) tags.append(el('span', 'tag' + (bad ? ' m-ask' : ' m-auto'), bad ? $t('要选一个本地模型') : $t('只用本地')));
    b.append(el('b', '', name), el('span', 'nduty', p.duty || $t('还没写职责')), tags); b.onclick = click; return b;
  }
  function paint() {
    const o = org(), top = $('#orgtop'), map = $('#orgmap'); $('#orgmsg').textContent = data.bad.map(x => $tr(x)).join('\n');
    if (!data.orgs.length) { top.replaceChildren(); map.replaceChildren(picker(true)); return; }
    const tabs = el('div', 'chips'); for (const x of data.orgs) { const b = el('button', '', x.name); b.setAttribute('aria-pressed', String(x.id === cur)); b.onclick = () => { cur = x.id; paint(); }; tabs.append(b); }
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
      if (t.lead) c.append(card('lead', $t('组长'), t.lead, o, () => edit(o, 'team', t, i)));
      t.members.forEach((m, k) => c.append(card('', m.name, m, o, () => edit(o, 'member', m, i, k))));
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
  window.orgs = { draw };
})();
