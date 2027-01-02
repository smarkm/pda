// 设置 → 能力 → 工具服务：添加、修改、删除 MCP 服务。写进 config.yaml，密钥只进钥匙串
(() => {
  const $ = s => document.querySelector(s), { el, api, guard, toast } = window.pda, dlg = $('#mcpdlg');
  const KINDS = [['command', $t('本机程序')], ['url', $t('网址')], ['desktop', $t('沿用 Claude 桌面版')]], SECRET = /key|token|secret|pass|auth|credential|cookie|session/i;
  const f = { name: $('#mcname'), cmd: $('#mccmd'), url: $('#mcurl'), sse: $('#mcsse'), json: $('#mcjson') };
  let kind = 'command', old = null, again = () => { }, seq = 0, tools = null, desk = [];
  const say = (t, bad) => { $('#mcmsg').className = 'msg' + (bad ? ' bad' : ''); $('#mcmsg').textContent = t; };
  // 改了怎么连，之前检查的结果就不算了
  const stale = () => { seq++; $('#mctry').disabled = false; tools = null; $('#mctools').hidden = true; say(''); hints(); };

  function varRow(v = { name: '', value: '', secret: true }) {
    const r = el('div', 'mcv'), n = el('input', 'field'), i = el('input', 'field'), l = el('label', 'chk'), c = el('input'), x = el('button', 'ghost', '✕'); let touched = !!v.name;
    n.value = v.name; i.value = v.value; c.type = 'checkbox'; c.checked = v.secret; n.placeholder = $t('名字'); n.spellcheck = false; n.setAttribute('aria-label', $t('名字')); i.setAttribute('aria-label', $t('值')); i.maxLength = 8000; i.autocomplete = 'new-password';
    const show = () => { i.type = c.checked ? 'password' : 'text'; i.placeholder = v.saved && c.checked ? $t('已保存，填新的可替换') : $t('值'); }; show();
    l.append(c, $t('密钥')); l.title = $t('存进系统钥匙串，不写进配置文件'); x.type = 'button'; x.title = $t('去掉这一行'); x.setAttribute('aria-label', $t('去掉这一行'));
    c.onchange = () => { touched = true; show(); stale(); }; n.oninput = () => { if (!touched && n.value) { c.checked = SECRET.test(n.value); show(); } stale(); }; i.oninput = stale; x.onclick = () => { r.remove(); stale(); };
    r.get = () => ({ name: n.value, value: i.value, secret: c.checked }); r.append(n, i, l, x); return r;
  }
  const rows = () => [...$('#mcvars').children].map(r => r.get()).filter(v => v.name.trim() || v.value.trim());
  const body = () => ({ name: f.name.value, kind, command: f.cmd.value, url: f.url.value, sse: f.sse.checked, vars: kind === 'desktop' ? [] : rows(), old: old?.name || '',
    assistants: [...$('#mcwho').querySelectorAll('input:checked')].map(x => x.value), modes: Object.fromEntries((tools || []).filter(t => t.mode !== 'deny').map(t => [t.name, t.mode])) });

  function hints() {
    const w = $('#mcwarn'); let host = ''; try { host = new URL(f.url.value).hostname; } catch { }
    const plain = kind === 'command' ? /(--?[\w-]*(key|token|secret|password)[= ]\S{6,}|\b(sk|ghp|gho|xox[abp])[-_]\w{12,})/i.test(f.cmd.value) : kind === 'url' && /[?&][\w-]*(key|token|secret|auth)[\w-]*=[^&{]{6,}/i.test(f.url.value);
    w.textContent = plain ? $t('这里面像是有密钥，会明文写进配置文件。服务支持的话，改放到下面那一栏更安全。') : kind === 'url' && /^http:/i.test(f.url.value) && host && !window.models.near(host) ? $t('这个地址不是 https，密钥和内容会明文传输。') : ''; w.hidden = !w.textContent;
  }
  function choose(k) {
    kind = k; for (const b of $('#mckinds').children) b.setAttribute('aria-pressed', String(b.kind === k));
    $('#mccmdl').hidden = k !== 'command'; $('#mcurll').hidden = $('#mcssel').hidden = k !== 'url'; $('#mcvarsl').hidden = k === 'desktop'; $('#mcpaste').hidden = !!old || k === 'desktop'; $('#mcdesk').hidden = k !== 'desktop' || !!old; $('#mcnamel').hidden = k === 'desktop' && !old;
    $('#mcvart').textContent = k === 'url' ? $t('请求头（比如 Authorization）') : $t('环境变量（比如 API_KEY）'); $('#mcmore').textContent = k === 'url' ? $t('加一个请求头') : $t('加一个环境变量'); stale();
  }
  const quote = s => /^[\w@%+=:,./~-]+$/.test(s) ? s : "'" + s.replaceAll("'", `'"'"'`) + "'";
  const safe = n => { const s = n.replace(/[^A-Za-z0-9_-]+/g, '-').replace(/^[^A-Za-z]+|-+$/g, '').slice(0, 31); return s || 'server'; };
  function fill(name, s) {
    const url = s.url || s.serverUrl || s.httpUrl; f.name.value = safe(name || ''); f.cmd.value = url ? '' : [s.command, ...(s.args || [])].map(x => quote(String(x))).join(' '); f.url.value = url || ''; f.sse.checked = !!url && (s.type === 'sse' || s.transport === 'sse' || !s.type && /\/sse\/?$/.test(url));
    $('#mcvars').replaceChildren(...Object.entries((url ? s.headers : s.env) || {}).map(([k, v]) => { v = String(v); const empty = /^(<.*>|\$\{.*\}|your[-_ ].*|xxx+|\.\.\.|…)$/i.test(v.trim()) || /YOUR[-_]/.test(v); return varRow({ name: k, value: empty ? '' : v, secret: empty || SECRET.test(k) }); }));
    choose(url ? 'url' : 'command');
  }
  // 各家的写法：{"mcpServers": {名字: {…}}}、{"servers": {…}}、{名字: {…}}、只有里面那一层；也有只给半截、不带最外面大括号的
  function parse(t) {
    let d; for (const x of [t, `{${t.replace(/,\s*$/, '')}}`]) try { d = JSON.parse(x); break; } catch { }
    if (!d || typeof d !== 'object') return null; d = d.mcpServers || d.servers || d.mcp?.servers || d; const ok = s => s && typeof s === 'object' && (typeof s.command === 'string' || s.url || s.serverUrl || s.httpUrl) && (!s.args || Array.isArray(s.args));
    return ok(d) ? [[d.name || '', d]] : Object.entries(d).filter(([, s]) => ok(s));
  }
  function read() {
    const t = f.json.value.trim(), many = $('#mcmany'); many.replaceChildren(); if (!t) return say(''); const got = parse(t);
    if (!got?.length) return say($t('没认出来。要的是带 command 或 url 的那段 JSON，检查一下有没有复制全'), true);
    if (got.length > 1) many.append(...got.map(([n, s]) => { const b = el('button', '', n); b.type = 'button'; b.onclick = () => { for (const x of many.children) x.setAttribute('aria-pressed', String(x === b)); fill(n, s); }; return b; })); fill(...got[0]); many.firstChild?.setAttribute('aria-pressed', 'true');
    say(got.length > 1 ? $t`里面有 ${got.length} 个服务，一次加一个` : $t('已填好，点「检查」试一下'));
  }
  async function probe() {
    const me = ++seq, b = $('#mctry'); b.disabled = true; say(kind === 'command' ? $t('检查中…第一次可能要下载，最多等两三分钟') : $t('检查中…'));
    try { const r = await api('POST', '/mcp-try', body()); if (me !== seq) return; tools = r.tools; drawTools(); } catch (e) { if (me === seq) { tools = null; $('#mctools').hidden = true; say(e.message, true); } } finally { if (me === seq) b.disabled = false; }
  }
  function drawTools() {
    const sum = tools.reduce((n, t) => n + t.tokens, 0); say($t`已连接，${tools.length} 个工具，工具说明约 ${sum < 1000 ? sum : (sum / 1000).toFixed(1) + 'k'} token`); $('#mctools').hidden = !tools.length;
    $('#mctl').replaceChildren(...tools.map(t => { const l = el('label', 'mct'), c = el('input'), d = el('span'); c.type = 'checkbox'; c.checked = t.mode === 'auto'; c.disabled = t.mode === 'deny'; c.onchange = () => t.mode = c.checked ? 'auto' : 'ask'; d.append(el('b', '', t.name), el('span', 'note', (t.mode === 'deny' ? $t('已禁止') : t.readonly ? $t('它自称只读') : '') + (t.what && (t.readonly || t.mode === 'deny') ? ' · ' : '') + t.what)); d.title = t.what; l.append(c, d); return l; }));
  }
  async function open(name, done) {
    again = done; old = name ? await api('GET', '/mcp/' + encodeURIComponent(name)) : null; desk = old ? [] : await api('GET', '/mcp-desktop'); const info = window.pda.info();
    $('#mct').textContent = old ? $t`修改「${name}」` : $t('添加工具服务'); $('#mcdel').hidden = !old; f.name.disabled = !!old; $('#mckinds').hidden = !!old; f.json.value = ''; $('#mcmany').replaceChildren();
    $('#mckinds').replaceChildren(...KINDS.filter(k => k[0] !== 'desktop' || desk.length).map(([k, t]) => { const b = el('button', '', t); b.type = 'button'; b.kind = k; b.onclick = () => { if (k === 'desktop' && !desk.includes(f.name.value)) pick(desk[0]); choose(k); }; return b; }));
    const pick = n => { f.name.value = n; for (const b of $('#mcdesk').children) b.setAttribute('aria-pressed', String(b.textContent === n)); stale(); };
    $('#mcdesk').replaceChildren(...desk.map(n => { const b = el('button', '', n); b.type = 'button'; b.onclick = () => pick(n); return b; }));
    f.name.value = name; f.cmd.value = old?.command || ''; f.url.value = old?.url || ''; f.sse.checked = !!old?.sse; $('#mcvars').replaceChildren(...(old?.vars || []).map(varRow));
    $('#mcwho').replaceChildren(...info.assistants.filter(a => !a.org).map(a => { const l = el('label'), c = el('input'); c.type = 'checkbox'; c.value = a.id; c.checked = old ? old.assistants.includes(a.id) : a.id === info.default_assistant; l.append(c, a.name); return l; }));
    choose(old?.kind || 'command'); dlg.showModal(); if (old) { f.cmd.blur(); probe(); } else f.json.focus();
  }
  dlg.querySelector('form').onsubmit = guard(async e => {
    e.preventDefault(); const b = $('#mcok'); b.disabled = true;
    try { await api(old ? 'PUT' : 'POST', '/mcp' + (old ? '/' + encodeURIComponent(old.name) : ''), body()); const n = f.name.value.trim(); dlg.close(); toast(old ? $t('已保存，下一条消息起生效') : $t`已添加「${n}」，下一条消息起能用`); await window.pda.loadInfo(); await again(); }
    catch (x) { say(x.message, true); $('#mcmsg').scrollIntoView({ block: 'nearest' }); } finally { b.disabled = false; }
  });
  $('#mcdel').onclick = guard(async () => { if (!confirm($t`删除「${old.name}」？配置里的这一项、它的密钥和权限规则都会删掉。`)) return; try { await api('DELETE', '/mcp/' + encodeURIComponent(old.name)); } catch (e) { say(e.message, true); return; } dlg.close(); toast($t`已删除「${old.name}」`); await window.pda.loadInfo(); await again(); });
  $('#mctry').onclick = probe; $('#mcno').onclick = () => dlg.close(); $('#mcmore').onclick = () => { const r = varRow(); $('#mcvars').append(r); r.firstChild.focus(); stale(); };
  dlg.addEventListener('close', () => { seq++; $('#mcvars').replaceChildren(); f.json.value = ''; }); f.json.oninput = read; f.name.oninput = f.cmd.oninput = f.url.oninput = f.sse.onchange = stale;
  window.mcp = { open };
})();
