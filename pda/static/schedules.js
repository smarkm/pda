// 定时任务：列表和编辑。
(() => {
  const $ = s => document.querySelector(s), dlg = $('#scheddlg'), { el, api, guard, toast } = window.pda, WEEK = $t('一 二 三 四 五 六 日').split(' ');
  const pad = n => String(n).padStart(2, '0'), stamp = t => { const d = new Date(t * 1000), now = new Date(), day = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()), diff = Math.round((day(d) - day(now)) / 864e5); return ({ '-1': $t('昨天'), 0: $t('今天'), 1: $t('明天') }[diff] || d.toLocaleDateString(document.documentElement.lang, { month: 'short', day: 'numeric' })) + ` ${pad(d.getHours())}:${pad(d.getMinutes())}`; };
  const when = s => s.kind === 'hours' ? $t`每 ${s.every} 小时` : s.kind === 'once' ? $t('只一次 ') + s.at.replace('T', ' ') : ({ '1,2,3,4,5,6,7': $t('每天'), '1,2,3,4,5': $t('工作日'), '6,7': $t('周末') }[s.days.join()] || $t('每周') + s.days.map(d => WEEK[d - 1]).join($t('、'))) + ' ' + s.at;
  const pname = id => window.sidebar.projects().find(p => p.id === id)?.name;

  async function draw() {
    const all = await api('GET', '/schedules');
    $('#schedlist').replaceChildren(...(all.length ? all.map(s => {
      const r = el('div', 'sched' + (s.enabled ? '' : ' off')), a = el('div', 'sinfo'), b = el('div', 'row'), sw = el('input'); sw.type = 'checkbox'; sw.checked = !!s.enabled; sw.setAttribute('aria-label', $t('启用 ') + s.name);
      sw.onchange = async () => { try { await api('PATCH', '/schedules/' + s.id, { enabled: sw.checked }); } catch (e) { toast(e.message); } draw(); };
      a.append(el('b', '', s.name), el('div', 'note', [when(s), pname(s.project), s.enabled && s.next ? $t('下次 ') + stamp(s.next) : $t('已停用')].filter(Boolean).join($t('　·　'))));
      if (s.error) a.append(el('div', 'msg bad', s.error));
      if (s.last_session) { const l = el('button', 'link', (s.state === 'waiting' ? $t('等你确认') : s.state === 'running' ? $t('正在运行') : $t('上次 ') + stamp(s.last)) + ' ›'); l.onclick = () => go(s.last_session); a.append(l); }
      const btn = (t, f, c) => { const x = el('button', c || '', t); x.onclick = guard(f); return x; };
      b.append(btn($t('运行一次'), async () => go((await api('POST', `/schedules/${s.id}/run`)).id)), btn($t('编辑'), () => edit(s)), btn($t('删除'), async () => { if (confirm($t`删除定时任务「${s.name}」？以前跑出来的对话会保留。`)) { await api('DELETE', '/schedules/' + s.id); draw(); } }, 'ghost'));
      r.append(sw, a, b); return r;
    }) : [el('p', 'note', $t('还没有定时任务。比如：每天早上 8:30 整理 AI 简报，存成 Markdown。'))]));
  }
  async function go(id) { const s = (await api('GET', '/sessions')).find(x => x.id === id); if (s) { dlg.close(); window.pda.open(s); window.sidebar.refresh(); } }
  const page = form => { $('#schedform').hidden = !form; $('#schedhome').hidden = form; };
  const show = guard(async () => { page(false); if (!dlg.open) dlg.showModal(); await draw(); });

  function edit(s) {
    const info = window.pda.info(), later = new Date(Date.now() + 36e5); page(true); if (!dlg.open) dlg.showModal();
    $('#sft').textContent = s.id ? $t('编辑定时任务') : $t('新定时任务'); $('#sname').value = s.name || ''; $('#sprompt').value = s.prompt || ''; $('#smsg').textContent = '';
    window.pda.options($('#sproj'), window.sidebar.projects(), $t('不属于项目（用默认文件夹）'), s.project); window.pda.options($('#sas'), info.assistants, $t('跟随项目或默认'), s.assistant); window.pda.modelOptions($('#smo'), $t('跟随项目或助手'), s.model);
    const key = s.kind === 'hours' || s.kind === 'once' ? s.kind : ({ '1,2,3,4,5,6,7': 'daily', '1,2,3,4,5': 'work' }[(s.days || [1, 2, 3, 4, 5, 6, 7]).join()] || 'week');
    $('#skind').value = key; $('#stime').value = s.kind === 'days' ? s.at : '08:30'; $('#severy').value = s.every || 6;
    $('#sonce').value = s.kind === 'once' ? s.at : `${later.getFullYear()}-${pad(later.getMonth() + 1)}-${pad(later.getDate())}T${pad(later.getHours())}:00`;
    $('#sdays').replaceChildren(...[...WEEK].map((w, i) => { const l = el('label'), c = el('input'); c.type = 'checkbox'; c.value = i + 1; c.checked = (s.days || [1]).includes(i + 1); l.append(c, w); return l; }));
    for (const c of document.querySelectorAll('#sallow input')) c.checked = (s.allow || []).includes(c.value);
    const kind = () => { const k = $('#skind').value; $('#stime').hidden = k === 'hours' || k === 'once'; $('#sdays').hidden = k !== 'week'; $('#sh').hidden = k !== 'hours'; $('#sonce').hidden = k !== 'once'; }; $('#skind').onchange = kind; kind();
    $('#sno').onclick = show;
    $('#syes').onclick = async () => {
      const k = $('#skind').value, days = k === 'daily' ? [1, 2, 3, 4, 5, 6, 7] : k === 'work' ? [1, 2, 3, 4, 5] : k === 'week' ? [...document.querySelectorAll('#sdays input:checked')].map(c => +c.value) : [];
      const v = { name: $('#sname').value.trim(), prompt: $('#sprompt').value.trim(), project: $('#sproj').value || null, assistant: $('#sas').value || null, model: $('#smo').value || null, kind: k === 'hours' || k === 'once' ? k : 'days', at: k === 'once' ? $('#sonce').value : k === 'hours' ? null : $('#stime').value, days, every: k === 'hours' ? +$('#severy').value : null, allow: [...document.querySelectorAll('#sallow input:checked')].map(c => c.value), enabled: s.id ? !!s.enabled || k === 'once' : true };
      try { await api(s.id ? 'PUT' : 'POST', '/schedules' + (s.id ? '/' + s.id : ''), v); show(); } catch (e) { $('#smsg').className = 'msg bad'; $('#smsg').textContent = e.message; }
    };
    $('#sname').focus();
  }
  $('#schednew').onclick = () => edit({ project: window.pda.current()?.project || window.pda.draftProject()?.id }); $('#schedx').onclick = () => dlg.close();
  window.schedules = { show, edit };
})();
