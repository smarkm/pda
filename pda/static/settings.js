// 设置：左边分类，右边一页。
(() => {
  const $ = s => document.querySelector(s), dlg = $('#dlg'), { el, api, guard, toast, desk, loadInfo } = window.pda, info = () => window.pda.info();
  const MODES = { auto: '自动', ask: '先问你', deny: '已禁止', mixed: '部分先问你' };
  const svg = d => `<svg viewBox="0 0 20 20" aria-hidden="true">${d}</svg>`;
  const ICONS = {
    ability: '<path d="M11 2.5L4.5 11H10l-1 6.5L15.5 9H10z"/>', models: '<rect x="5" y="5" width="10" height="10" rx="2"/><path d="M8 2.5V5m4-2.5V5M8 15v2.5m4-2.5v2.5M2.5 8H5m-2.5 4H5m10-4h2.5M15 12h2.5"/>',
    keys: '<circle cx="7" cy="10" r="3.5"/><path d="M10.5 10H17.5v3M14.5 10v2.5"/>', app: '<rect x="3" y="3" width="6" height="6" rx="1.5"/><rect x="11" y="3" width="6" height="6" rx="1.5"/><rect x="3" y="11" width="6" height="6" rx="1.5"/><rect x="11" y="11" width="6" height="6" rx="1.5"/>',
    config: '<path d="M5 2.5h7l3.5 3.5v11.5H5zM8 10.5h5M8 13.5h5"/>',
    logs: '<path d="M4 4h12M4 8h12M4 12h8M4 16h5"/>',
    voice: '<rect x="7.5" y="2.5" width="5" height="9" rx="2.5"/><path d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5"/>',
    notify: '<path d="M5 13.5V9a5 5 0 0 1 10 0v4.5l1.5 1.5h-13zM8.5 17h3"/>',
    read_file: '<path d="M5 2.5h7l3.5 3.5v11.5H5zM8 9h5M8 12h5"/>', list_files: '<circle cx="9" cy="9" r="5"/><path d="M13 13l4 4"/>', write_file: '<path d="M4 16l1-4L13.5 3.5l3 3L8 15z"/>', run_command: '<path d="M4 5.5L8.5 10 4 14.5M10.5 15H16"/>',
    fetch_url: '<circle cx="10" cy="10" r="7"/><path d="M3 10h14M10 3c5 4.5 5 9.5 0 14M10 3c-5 4.5-5 9.5 0 14"/>', web_search: '<circle cx="9" cy="9" r="5"/><path d="M13 13l4 4M6.5 9h5"/>',
    skills: '<path d="M10 2.5l6.5 3.7v7.6L10 17.5l-6.5-3.7V6.2zM3.5 6.2L10 10l6.5-3.8M10 10v7.5"/>', mcp: '<path d="M7 2.5V7m6-4.5V7M4.5 7h11v3a5.5 5.5 0 0 1-11 0zM10 15.5v2"/>', custom: '<path d="M7 6l-4 4 4 4M13 6l4 4-4 4"/>' };
  let page = 'ability', tab = 'basic', data;

  // ---- 能力 ----
  function abilityRow(a, g) {
    const r = el('div', 'ab' + (a.on && !a.broken ? '' : ' dim')), ic = el('span', 'ic'), t = el('div', 'at'), msg = el('span', 'note', a.broken || a.what), sw = el('button', 'sw');
    ic.innerHTML = svg(ICONS[a.id] || ICONS[g.id]); msg.title = msg.textContent; t.append(el('b', '', a.name), msg); r.append(ic, t);
    if (g.id === 'mcp' || a.id === 'web_search' && !a.broken) { const b = el('button', 'ghost', '检查'); b.onclick = async () => { b.disabled = true; msg.className = 'note'; msg.textContent = '检查中…'; try { msg.textContent = g.id === 'mcp' ? `已连接，${(await api('POST', `/mcp/${encodeURIComponent(a.name)}/test`)).tools.length} 个工具` : (await api('POST', '/search/test')).text; } catch (e) { msg.className = 'note bad'; msg.textContent = e.message; } msg.title = msg.textContent; b.disabled = false; }; r.append(b); }
    const tags = el('div', 'tags'); if (a.who.length) tags.append(el('span', 'note', '仅 ' + a.who.join('、'))); if (!a.broken && a.on && MODES[a.mode]) tags.append(el('span', 'tag m-' + a.mode, MODES[a.mode])); r.append(tags);
    sw.setAttribute('role', 'switch'); sw.setAttribute('aria-label', a.name); sw.setAttribute('aria-checked', String(a.on && !a.broken)); sw.disabled = !!a.broken; if (a.broken) sw.title = a.broken;
    sw.onclick = guard(async () => { await api('PUT', '/abilities', { id: a.id, on: !a.on }); a.on = !a.on; drawAbility(); toast(a.on ? `已打开「${a.name}」，下一条消息起生效` : `已关掉「${a.name}」，所有对话的下一条消息起生效`); [...$('#abil').querySelectorAll('.sw')].find(x => x.getAttribute('aria-label') === a.name)?.focus(); });
    if (g.id === 'skills') { const b = el('button', 'ghost', '卸载'); b.onclick = () => window.hub.remove(a.name); r.append(b); }
    r.append(sw); return r;
  }
  function drawAbility() {
    const g = data.groups.find(x => x.id === tab), q = $('#abq').value.trim().toLowerCase(), hit = g.items.filter(a => (a.name + a.what).toLowerCase().includes(q));
    $('#abtabs').replaceChildren(...data.groups.map(x => { const b = el('button', x.id === tab ? 'on' : '', x.name); b.append(el('i', '', String(x.items.length))); b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', String(x.id === tab)); b.onclick = () => { tab = x.id; $('#abq').value = ''; drawAbility(); $('#abtabs .on').focus(); }; return b; }));
    $('#abil').replaceChildren(...hit.map(a => abilityRow(a, g))); if (!hit.length) $('#abil').append(el('p', 'note', g.items.length ? (tab === 'skills' ? '已安装的里没有匹配的' : '没有匹配的') : g.empty));
    $('#abq').placeholder = tab === 'skills' ? '搜索已安装和仓库里的' : '搜索';
    if (tab === 'skills') window.hub.show($('#abq').value, () => dlg.open && page === 'ability' && tab === 'skills', loadAbility); else window.hub.hide();
    const f = $('#abfoot'); f.replaceChildren(); if (g.error) f.append(el('p', 'msg bad', g.error));
    if (g.folder) { const l = el('div', 'line'), c = el('code', 'note', window.pda.tilde(g.folder)); c.title = g.folder; l.append(c); if (desk) { const b = el('button', '', '在访达中显示'); b.onclick = () => desk.reveal(g.folder); l.append(b); } f.append(l); }
  }
  $('#abq').oninput = () => drawAbility();
  const loadAbility = async () => { data = await api('GET', '/abilities'); drawAbility(); };

  // ---- 各页 ----
  const PAGES = {
    ability: ['能力', '助手能做什么。关掉后，所有对话都用不了；「先问你」和「自动」在配置文件的 permissions 里改。', loadAbility],
    models: ['模型', '勾上的会出现在输入框旁的菜单里。检测只读取列表，不花 token；「试一句」会真的调用一次。', async () => { await loadInfo(); $('#sources').replaceChildren(...info().sources.map(sourceRow)); }],
    keys: ['密钥', '存在系统钥匙串里，不会写进配置文件。', async () => { await loadInfo(); drawKeys(); }],
    app: ['功能和快捷键', '你自己动手用的功能，不靠模型。', async () => { const d = await api('GET', '/abilities'); $('#ablist').replaceChildren(...d.app.map(a => { const r = el('div', 'ab'), t = el('div', 'at'); t.append(el('b', '', a.name), el('span', 'note', a.what)); r.append(t, el('span', 'tag', a.where)); return r; })); }],
    voice: ['语音', '识别在这台电脑上跑，声音不上传、不保存；念出来用系统自带的声音。', drawVoice],
    notify: ['通知', '你没在看那个对话时，用系统通知提醒；点一下回到那个对话。', drawNotify],
    logs: ['日志', '出问题时先看这里。不记录对话内容，密钥会抹掉。每 3 秒更新。', () => { logText = null; return drawLogs(); }],
    config: ['配置文件', '', async () => { $('#cfg').value = (await api('GET', '/config')).text; $('#setnote').textContent = info().home + '/config.yaml'; const m = $('#cfgmsg'), bad = info().config_error; m.className = 'msg bad'; m.textContent = bad ? '配置有错，现在用的是默认配置：' + bad : ''; }],
  };
  // ---- 日志 ----
  let logName = 'engine', logText = null, logTimer, logDir = '';
  // 一条日志可能有好几行（出错时的调用过程），按时间开头分条
  const entries = t => t.split(/\n(?=\d{4}-\d\d-\d\d \d\d:)/).filter(x => x.trim());
  function paintLogs() {
    const q = $('#lgq').value.trim().toLowerCase(), out = $('#lgout'), end = out.scrollHeight - out.scrollTop - out.clientHeight < 40, all = entries(logText || ''), hit = all.filter(x => (!$('#lgbad').checked || / (WARNING|ERROR|CRITICAL) /.test(x.slice(0, 40))) && (!q || x.toLowerCase().includes(q))).slice(-1500);
    out.replaceChildren(...hit.map(x => el('span', / (ERROR|CRITICAL) /.test(x.slice(0, 40)) ? 'e' : / WARNING /.test(x.slice(0, 40)) ? 'w' : '', x + '\n'))); if (!hit.length) out.textContent = all.length ? '没有匹配的' : '还没有日志'; $('#lgn').textContent = hit.length === all.length ? `${all.length} 条` : `${hit.length} / ${all.length} 条`; if (end) out.scrollTop = out.scrollHeight;
  }
  async function drawLogs() {
    clearTimeout(logTimer); if (!dlg.open || page !== 'logs') return; const name = logName;
    $('#lgtabs').replaceChildren(...[['engine', '引擎', '模型、工具、看板、定时任务'], ['desktop', '外壳', '窗口、启动和重开、界面报错']].map(([k, t, what]) => { const b = el('button', k === logName ? 'on' : '', t); b.title = what; b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', String(k === logName)); b.onclick = () => { logName = k; logText = null; drawLogs(); }; return b; }));
    $('#lgdir').hidden = !desk; try { const r = await api('GET', '/logs/' + name); if (name !== logName) return; logDir = r.folder; const first = logText === null; if (r.text !== logText && getSelection().isCollapsed) { logText = r.text; paintLogs(); if (first) $('#lgout').scrollTop = 1e9; } } catch (e) { if (logText === null) $('#lgout').textContent = e.message; }
    logTimer = setTimeout(drawLogs, 3000);
  }
  $('#lgq').oninput = $('#lgbad').onchange = paintLogs; $('#lgdir').onclick = () => desk.reveal(logDir); $('#lgcopy').onclick = guard(async () => { await navigator.clipboard.writeText($('#lgout').textContent); toast('已复制'); });
  let vtimer;
  async function drawVoice() {
    clearTimeout(vtimer); const v = await api('GET', '/voice'), s = v.settings, box = $('#vset'), mb = n => Math.round(n / 1048576);
    const row = (name, note, ...right) => { const r = el('div', 'ab'), t = el('div', 'at'); t.append(el('b', '', name), el('span', 'note' + (note?.bad ? ' bad' : ''), note?.bad || note)); r.append(t, ...right); return r; };
    const save = guard(async () => { await api('PUT', '/voice', s); }), choose = (key, xs, label) => { const i = el('select', 'field'); i.append(...xs.map(([k, n]) => { const o = el('option', '', n); o.value = k; return o; })); i.value = String(s[key]); if (i.selectedIndex < 0) i.selectedIndex = 0; i.setAttribute('aria-label', label); i.onchange = () => { s[key] = typeof s[key] === 'number' ? Number(i.value) : i.value; save(); }; return i; };
    const get = el('button', v.ready ? '' : 'pri', v.downloading ? `${Math.floor(v.got / v.total * 100)}%` : '下载'); get.disabled = v.downloading; get.onclick = guard(async () => { await api('POST', '/voice/download'); drawVoice(); });
    const state = v.ready ? '已下载，可以用。支持中文、英文、粤语、日语、韩语' : v.downloading ? `正在下载 ${mb(v.got)} / ${mb(v.total)} MB，可以先做别的` : v.error ? { bad: v.error } : `第一次用要下载 ${mb(v.total)} MB，占 230 MB 左右`;
    const voiceRow = (zh, name) => { const xs = window.voice.voices(zh), t = el('button', 'ghost', '试听'); t.onclick = () => window.voice.preview(zh, s); return row(name, xs.length ? '更自然的声音可以在「系统设置 → 辅助功能 → 朗读内容 → 系统声音」里下载' : '没找到这种语言的声音', choose(zh ? 'zh' : 'en', [['', '自动选'], ...xs.map(x => [x.name, x.name])], name), t); };
    box.replaceChildren(row('识别模型', state, ...(v.ready ? [] : [get])), row('你说的语言', '自动时中英文可以混着说；老是认错成别的语言，就固定一种', choose('language', [['auto', '自动'], ['zh', '中文'], ['en', '英文'], ['yue', '粤语'], ['ja', '日语'], ['ko', '韩语']], '你说的语言')),
      row('停顿多久算说完', '只影响语音聊天。说话常停下来想，就调长一点', choose('pause', [[0.6, '0.6 秒'], [1, '1 秒'], [1.5, '1.5 秒'], [2.5, '2.5 秒']], '停顿多久算说完')), voiceRow(true, '中文声音'), voiceRow(false, '英文声音'), row('语速', '', choose('rate', [[0.8, '慢'], [1, '正常'], [1.2, '快'], [1.5, '很快']], '语速')));
    if (v.downloading) vtimer = setTimeout(() => { if (dlg.open && page === 'voice') drawVoice(); }, 1000);
  }
  window.speechSynthesis?.addEventListener?.('voiceschanged', () => { if (dlg.open && page === 'voice') drawVoice(); });
  const NOTES = [['wait', '等你确认', '要执行命令、改文件、打开网页时'], ['done', '做完了', '回答完或出错时，附上开头一段'], ['schedule', '定时任务做完了', '每天的简报这类']];
  async function drawNotify() {
    const v = await api('GET', '/notify'); $('#ntmsg').className = 'msg'; $('#ntmsg').textContent = desk ? '' : '只有桌面版会弹通知，浏览器里不会。'; $('#nttest').disabled = !desk?.notifyTest;
    $('#ntlist').replaceChildren(...NOTES.map(([k, name, what]) => { const r = el('div', 'ab'), t = el('div', 'at'), sw = el('button', 'sw'); t.append(el('b', '', name), el('span', 'note', what)); sw.setAttribute('role', 'switch'); sw.setAttribute('aria-label', name); sw.setAttribute('aria-checked', String(v[k])); sw.onclick = guard(async () => { await api('PUT', '/notify', { ...v, [k]: !v[k] }); v[k] = !v[k]; sw.setAttribute('aria-checked', String(v[k])); }); r.append(t, sw); return r; }));
  }
  $('#nttest').onclick = async () => { const m = $('#ntmsg'); m.className = 'msg'; m.textContent = '已发出…'; const why = await desk.notifyTest(); m.className = why ? 'msg bad' : 'msg'; m.textContent = why ? `没弹出来：${why}。到「系统设置 → 通知 → PDA」里打开` : '已经弹出。没看到的话，检查「系统设置 → 通知 → PDA」和专注模式'; };
  function show(p) {
    page = p; const [title, note, draw] = PAGES[p]; $('#settitle').textContent = title; $('#setnote').textContent = note;
    for (const b of dlg.querySelectorAll('nav button')) b.toggleAttribute('aria-current', b.dataset.page === p);
    for (const s of dlg.querySelectorAll('section')) s.hidden = s.dataset.page !== p;
    $('#setmain').scrollTop = 0; return guard(async () => draw())();
  }
  for (const b of dlg.querySelectorAll('nav button')) { const i = el('span', 'ni'); i.innerHTML = svg(ICONS[b.dataset.page]); b.prepend(i); b.onclick = () => { if (leave(b.dataset.page)) show(b.dataset.page); }; }
  // 配置改了没保存就离开时先问
  let clean = ''; const cfg = $('#cfg'), dirty = () => page === 'config' && cfg.value !== clean, leave = to => to === page && page === 'config' ? false : !dirty() || confirm('配置还没保存，确定放弃这些改动？');
  const drawConfig = PAGES.config[2]; PAGES.config[2] = async () => { await drawConfig(); clean = cfg.value; };
  function drawKeys() {
    $('#keys').replaceChildren(...Object.entries(info().keys).map(([k, ok]) => {
      const l = el('div', 'line'), i = el('input'), b = el('button', '', '保存'); i.type = 'password'; i.placeholder = ok ? '已保存，填新的可替换' : '还没填'; i.setAttribute('aria-label', k + ' 密钥');
      b.onclick = guard(async () => { if (!i.value) return; await api('POST', '/keys', { name: k, value: i.value }); toast('已保存到钥匙串'); await loadInfo(); drawKeys(); });
      l.append(el('span', '', k), i, b); return l;
    }));
  }
  function sourceRow(src) {
    const box = el('div', 'src'), l = el('div', 'line'), m = el('span', 'msg', '检测中…'), more = el('div', 'found'), again = el('button', '', '重新检测'), url = `/models/${encodeURIComponent(src.id)}`;
    const main = info().models.find(x => x.id === src.id);
    const tryIt = (id, b, out) => async () => { b.disabled = true; out.className = 'msg'; out.textContent = '等它回复…'; try { await api('POST', '/test-model', { id }); out.textContent = '可以用'; } catch (e) { out.className = 'msg bad'; out.textContent = e.message; } b.disabled = false; };
    const detect = async () => {
      again.disabled = true; m.className = 'msg'; m.textContent = '检测中…'; more.replaceChildren();
      try {
        const { models } = await api('POST', url + '/detect'), has = models.some(x => x.current);
        m.textContent = `已连接，${models.length} 个模型` + (has ? '' : `。注意：列表里没有配置的 ${main.model}`); if (!has) m.className = 'msg bad';
        const d = el('details'), s = el('summary', '', '选择模型'), rows = models.map(x => {
          const r = el('div', 'mrow'), lab = el('label'), c = el('input'), out = el('span', 'msg'), t = el('button', 'ghost', '试一句'); c.type = 'checkbox'; c.checked = x.current || x.shown; c.disabled = x.current;
          lab.append(c, ' ' + x.label); if (x.label !== x.name) lab.title = x.name;
          if (x.current) lab.append(el('span', 'note', '　配置里的')); if (x.tools === false) lab.append(el('span', 'note', '　不支持工具，当助手会出错'));
          c.onchange = guard(async () => { await api('PUT', url + '/pick', { name: x.name, shown: c.checked }); await loadInfo(); });
          t.onclick = tryIt(x.current ? src.id : `${src.id}::${x.name}`, t, out); r.append(lab, out, t); return r;
        });
        d.append(s); if (rows.length > 12) { const f = el('input', 'filter'); f.placeholder = '筛选'; f.setAttribute('aria-label', '筛选模型'); f.oninput = () => rows.forEach((r, i) => r.hidden = !(models[i].name + models[i].label).toLowerCase().includes(f.value.trim().toLowerCase())); d.append(f); }
        const wrap = el('div', 'mlist'); wrap.append(...rows); d.append(wrap); if (rows.length) more.append(d);
        await loadInfo();
      } catch (e) { m.className = 'msg bad'; m.textContent = e.message; }
      again.disabled = false;
    };
    again.onclick = detect; l.append(el('span', '', src.name), m, again); box.append(l, more);
    if (main.ready) detect(); else m.textContent = '还没有密钥，填好后会自动检测';
    return box;
  }

  const open = async p => { await loadInfo(); if (!dlg.open) dlg.showModal(); await show(p || page); };
  $('#settings').onclick = guard(() => open());
  $('#dclose').onclick = () => { if (leave()) { clean = cfg.value; dlg.close(); } };
  dlg.addEventListener('cancel', e => { if (!leave()) e.preventDefault(); else clean = cfg.value; });
  $('#cfgsave').onclick = async () => { const m = $('#cfgmsg'); try { await api('PUT', '/config', { text: cfg.value }); clean = cfg.value; m.className = 'msg'; m.textContent = '已保存，下一条消息起生效'; await loadInfo(); } catch (e) { m.className = 'msg bad'; m.textContent = e.message; } };
  window.settings = { open };
})();
