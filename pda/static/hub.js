// 技能仓库：设置 → 能力 → 技能 的下半部分。
(() => {
  const $ = s => document.querySelector(s), { el, api, guard, toast, md, desk } = window.pda;
  const SUGGEST = ['anthropics/skills', 'openai/skills', 'vercel-labs/agent-skills'], MAX = 60, STATE = { installed: $t('已安装'), taken: $t('已有同名') };
  let d = null, only = '', timer, reload = () => { }, shown = () => false, query = '';

  const ago = t => { const m = (Date.now() / 1000 - t) / 60; return m < 2 ? $t('刚更新') : m < 60 ? $t`${Math.round(m)} 分钟前更新` : m < 1440 ? $t`${Math.round(m / 60)} 小时前更新` : $t`${Math.round(m / 1440)} 天前更新`; };
  const kb = n => n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))} KB` : `${(n / 1e6).toFixed(1)} MB`;
  const btn = (text, f, cls = '') => { const b = el('button', cls, text); b.type = 'button'; b.onclick = guard(f); return b; };

  async function load() {
    const old = d; d = await api('GET', '/hub'); clearTimeout(timer);
    if (only && !d.repos.some(r => r.id === only)) only = '';
    if (d.repos.some(r => r.busy)) timer = setTimeout(guard(load), 700);
    if (shown() && JSON.stringify(old) !== JSON.stringify(d)) draw();
  }
  // 每个词都要出现；名字里就有的排前面
  function search() {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean), out = [];
    for (const s of d.skills) {
      if (only && s.repo !== only) continue;
      const name = s.name.toLowerCase(), all = `${name} ${s.description} ${s.from}`.toLowerCase();
      if (words.every(w => all.includes(w))) out.push([words.filter(w => name.includes(w)).length, s]);
    }
    return out.sort((a, b) => b[0] - a[0]).map(x => x[1]);
  }
  const add = async url => { const r = await api('POST', '/hub/repos', { url }); only = r.id; await load(); };
  const askAdd = () => window.sidebar.ask($t('添加技能仓库'), '', add, $t('GitHub 的 owner/repo、网址，或本机文件夹'));
  async function install(s) {
    const send = force => api('POST', '/hub/install', { repo: s.repo, path: s.path, force });
    try { await send(false); } catch (e) { if (e.status !== 409) throw e; if (!confirm(e.message + $t('\n原来的会挪到 removed-skills 文件夹。'))) return false; await send(true); }
    toast(s.state === 'update' ? $t`已更新「${s.name}」，下一条消息起可以用` : $t`已装好「${s.name}」，下一条消息起可以用`); await load(); await reload(); return true;
  }
  const remove = guard(async name => {
    if (!confirm($t`卸载「${name}」？\n文件会挪到 removed-skills 文件夹，不会直接删除。`)) return;
    await api('DELETE', '/skills/' + encodeURIComponent(name)); toast($t`已卸载「${name}」`); await load(); await reload();
  });
  const action = (s, done = () => { }) => STATE[s.state] === $t('已安装') ? el('span', 'tag', $t('已安装')) : btn(s.state === 'update' ? $t('更新') : $t('安装'), async () => { if (await install(s)) done(); }, s.state === 'update' ? 'pri' : '');

  const view = guard(async s => {
    const v = await api('GET', `/hub/skill?${new URLSearchParams({ repo: s.repo, path: s.path })}`), dlg = $('#skilldlg'), body = $('#skillb'), foot = $('#skillf');
    s = d.skills.find(x => x.repo === s.repo && x.path === s.path) || s;
    $('#skillt').textContent = v.name; $('#skilln').textContent = [s.from, $t`${v.list.length} 个文件`, kb(v.size), v.license && $t('许可：') + v.license.slice(0, 60)].filter(Boolean).join(' · ');
    const w = $('#skillw'); w.hidden = !v.code.length; w.textContent = $t`带 ${v.code.length} 个脚本：${v.code.slice(0, 4).join($t('、'))}${v.code.length > 4 ? $t(' 等') : ''}。助手运行前会按你的命令权限来问。`;
    const text = el('div', 'ai'), files = el('details'), ul = el('pre', '', v.list.slice(0, 300).join('\n') + (v.list.length > 300 ? $t`\n…还有 ${v.list.length - 300} 个` : ''));
    text.innerHTML = md(v.text.replace(/^\ufeff?---[\s\S]*?\n---[ \t]*(\r?\n|$)/, '')); text.querySelectorAll('img').forEach(i => i.replaceWith(el('span', 'note', $t`[图片 ${i.alt}]`)));
    files.append(el('summary', '', $t('文件清单')), ul); body.replaceChildren(el('p', 'note', v.description), files, text);
    foot.replaceChildren(); if (v.url) foot.append(btn($t('在 GitHub 打开'), () => window.open(v.url, '_blank', 'noopener'))); foot.append(el('span', 'sp'), btn($t('关闭'), () => dlg.close()));
    if (s.state !== 'installed') { const b = action(s, () => dlg.close()); b.className = 'pri'; foot.append(b); }
    if (!dlg.open) dlg.showModal(); body.scrollTop = 0;
  });
  function row(s) {
    const r = el('div', 'ab hub'), t = el('button', 'at'), n = el('span', 'note', s.description); n.title = s.description; t.type = 'button'; t.title = $t('看内容');
    t.append(el('b', '', s.name), n); t.onclick = () => view(s); r.append(t); if (!only) r.append(el('span', 'note from', s.from));
    if (s.state === 'taken') r.append(el('span', 'note', STATE.taken)); r.append(action(s)); return r;
  }
  function draw() {
    const box = $('#abhub'), chips = el('div', 'chips'), head = el('div', 'hubh'); box.replaceChildren(); box.hidden = false;
    head.append(el('h3', '', $t('技能仓库')), btn($t('添加仓库'), askAdd)); box.append(head);
    if (!d) { box.append(el('p', 'note', $t('读取中…'))); return; }
    // 还没加过的推荐仓库一直留着，点一下就能加
    const suggest = () => SUGGEST.filter(u => !d.repos.some(r => r.kind === 'github' && r.name.toLowerCase() === u)).forEach(u => { const b = btn($t('＋ ') + u, () => add(u), 'sug'); b.title = $t('添加这个仓库'); chips.append(b); });
    if (!d.repos.length) {
      box.append(el('p', 'note', $t('添加 GitHub 上放技能的仓库，就能在这里搜索、看内容、安装。常用的几个：')));
      suggest(); box.append(chips); return;
    }
    const chip = (id, name, n) => { const b = btn(name, () => { only = id; draw(); }, only === id ? 'on' : ''); b.append(el('i', '', n)); b.setAttribute('aria-pressed', String(only === id)); chips.append(b); };
    if (d.repos.length > 1) chip('', $t('全部'), String(d.skills.length)); else only = d.repos[0].id;
    d.repos.forEach(r => chip(r.id, r.name, r.busy ? '…' : r.error && !r.count ? '!' : String(r.count))); suggest(); box.append(chips);
    const r = d.repos.find(r => r.id === only), line = el('div', 'hubl'), fresh = d.repos.some(r => r.busy);
    if (r) line.append(el('span', r.error && !r.busy ? 'msg bad' : 'note', r.busy ? $t('下载中…') : r.error ? r.error + (r.count ? $t('。先用上次的内容') : '') : ago(r.fetched)));
    else { const bad = d.repos.filter(r => r.error && !r.busy).length; line.append(el('span', bad && !fresh ? 'msg bad' : 'note', fresh ? $t('下载中…') : bad ? $t`${bad} 个仓库没更新成功，点开看原因` : '')); }
    line.append(el('span', 'sp')); const up = btn(r ? $t('检查更新') : $t('全部检查更新'), async () => { for (const x of r ? [r] : d.repos) await api('POST', '/hub/refresh?id=' + encodeURIComponent(x.id)); await load(); }, 'ghost'); up.disabled = r ? r.busy : fresh; line.append(up);
    if (r) line.append(btn($t('移除仓库'), async () => { if (!confirm($t`移除「${r.name}」？已经装好的技能会留着。`)) return; await api('DELETE', '/hub/repos?id=' + encodeURIComponent(r.id)); only = ''; await load(); }, 'ghost'));
    box.append(line);
    const hit = search(); hit.slice(0, MAX).forEach(s => box.append(row(s)));
    if (hit.length > MAX) box.append(el('p', 'note', $t`还有 ${hit.length - MAX} 个，输入关键词缩小范围`));
    if (!hit.length && !(r ? r.busy : fresh) && !(r && r.error)) box.append(el('p', 'note', $t('仓库里没有匹配的。多数技能的说明是英文，换英文词试试')));
  }
  $('#skillx').onclick = () => $('#skilldlg').close();
  window.hub = {
    show(q, visible, again) { query = q; shown = visible; reload = again; draw(); if (!d) load().catch(e => toast(e.message)); },
    hide() { $('#abhub').hidden = true; }, refresh: load, remove, origin: n => d?.installed[n] || '',
  };
})();
