const $ = s => document.querySelector(s);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const desk = window.desktop;                       // Electron 提供；浏览器里没有
if (desk) document.body.classList.add('app');
let info, cur = null, es = null, seq = 0, live = null, thinking = null, state = 'idle', draftWs = null;
let toolEls = {}, askEls = {}, chgEls = {}, chgCount = 0;

async function api(method, path, body) {
  const r = await fetch('/api' + path, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body && JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : '请求失败');
  return d;
}
let tt; const toast = m => { $('#toast').textContent = m; $('#toast').classList.add('on'); clearTimeout(tt); tt = setTimeout(() => $('#toast').classList.remove('on'), 4000); };
const guard = f => async (...a) => { try { return await f(...a); } catch (e) { toast(e.message); } };

const md = t => DOMPurify.sanitize(marked.parse(t), { FORBID_TAGS: ['style', 'form', 'input', 'iframe'], FORBID_ATTR: ['style'] });
document.addEventListener('click', e => { const a = e.target.closest('.ai a'); if (a) { e.preventDefault(); if (/^https?:/i.test(a.href)) window.open(a.href, '_blank', 'noopener'); } });

function diffView(d) {
  const w = el('div', 'diff');
  for (const l of d.trimEnd().split('\n')) {
    if (/^(---|\+\+\+) /.test(l)) continue;
    w.append(el('div', l[0] === '+' ? 'a' : l[0] === '-' ? 'd' : l.startsWith('@@') ? 'h' : '', l || ' '));
  }
  if (!w.children.length) w.append(el('div', 'h', '（没有内容变化）'));
  return w;
}
const NAMES = { read_file: '读取', list_files: '查看文件夹', search_files: '搜索', write_file: '写入', edit_file: '修改', run_command: '执行', fetch_url: '打开网页', web_search: '搜索网页' };
const brief = (n, a) => NAMES[n] ? [NAMES[n], a.path || a.command || a.url || a.query || ''] : [n, Object.keys(a).length ? JSON.stringify(a) : ''];

const chat = $('#chat'), logEl = $('#log');
function add(node) {
  const stick = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 80;
  if (node && !node.isConnected) logEl.append(node);
  if (stick) chat.scrollTop = chat.scrollHeight;
}
const clearLive = () => { live?.node.remove(); live = null; thinking?.remove(); thinking = null; };

const handlers = {
  user(e) { logEl.querySelector('.empty')?.remove(); add(el('div', 'user', e.text)); chat.scrollTop = chat.scrollHeight; },
  thinking() { if (!live && !thinking) add(thinking = el('div', 'think', '正在想…')); },
  delta(e) {
    thinking?.remove(); thinking = null;
    if (!live) { live = { node: el('div', 'ai'), text: '', raf: 0 }; add(live.node); }
    live.text += e.text;
    const l = live; l.raf ||= requestAnimationFrame(() => { l.raf = 0; l.node.innerHTML = md(l.text); add(); });
  },
  assistant(e) { clearLive(); const n = el('div', 'ai'); n.innerHTML = md(e.text); n.title = e.model; add(n); },
  tool(e) {
    clearLive();
    const d = el('details', 'tool'), s = el('summary'), [name, what] = brief(e.name, e.args);
    s.append(name + ' ', el('code', '', what)); d.append(s); toolEls[e.id] = d; add(d);
  },
  tool_done(e) { const d = toolEls[e.id]; if (!d) return; if (!e.ok) d.classList.add('bad'); d.append(el('pre', 'out', e.result || '（没有输出）')); add(); },
  approval(e) {
    clearLive();
    const c = el('div', 'ask'), sid = cur.id, k = e.detail.kind;
    c.append(el('b', '', k === 'command' ? '要执行这条命令吗？' : k === 'diff' ? `要改 ${e.detail.path} 吗？` : e.tool === 'fetch_url' ? '要打开这个网页吗？' : e.tool === 'read_file' ? '这个文件可能有密钥，要读取吗？' : `要使用 ${e.tool} 吗？`));
    c.append(k === 'diff' ? diffView(e.detail.diff) : el('pre', 'out', k === 'command' ? e.detail.command : e.detail.args.url || e.detail.args.path || JSON.stringify(e.detail.args, null, 2)));
    const row = el('div', 'row'), why = el('input'); why.placeholder = '拒绝的话，可以写原因'; why.setAttribute('aria-label', '拒绝原因');
    const btn = (t, choice, cls) => { const b = el('button', cls, t); b.onclick = guard(() => api('POST', `/sessions/${sid}/approvals/${e.id}`, { choice, reason: why.value })); return b; };
    row.append(btn('允许', 'once', 'pri')); if (e.session_label) row.append(btn(e.session_label, 'session'));
    row.append(why, btn('拒绝', 'deny')); c.append(row); askEls[e.id] = c; add(c); chat.scrollTop = chat.scrollHeight;
  },
  approval_done(e) { askEls[e.id]?.remove(); delete askEls[e.id]; },
  change(e) {
    const c = el('div', 'chg'), r = el('div', 'row'), b = el('button', '', '撤销');
    r.append(el('code', '', (e.new ? '新增 ' : '') + e.path), b); c.append(r, diffView(e.diff));
    b.onclick = guard(async () => { await api('POST', `/changes/${e.id}/revert`); toast('已撤销'); });
    chgEls[e.id] = c; $('#chglist').prepend(c); count(1);
  },
  reverted(e) { const c = chgEls[e.id]; if (!c) return; c.classList.add('rev'); c.querySelector('button').replaceWith(el('span', 'note', '已撤销')); count(-1); },
  notice(e) { clearLive(); add(el('div', 'notice', e.text)); },
  error(e) { clearLive(); add(el('div', 'error', '出错了：' + e.text)); },
  done() { clearLive(); },
  state(e) {
    state = e.state; const busy = state !== 'idle';
    if (e.pending) for (const id in askEls) if (!e.pending.includes(id)) handlers.approval_done({ id });   // 上次退出时没处理的确认
    $('#send').hidden = busy; $('#stop').hidden = !busy;
    if (state === 'running') handlers.thinking(); else { thinking?.remove(); thinking = null; }
    list();
  }
};
function count(n) { chgCount += n; $('#nchg').textContent = chgCount || ''; $('#showchanges').hidden = !Object.keys(chgEls).length; }

function reset() {
  es?.close(); es = null; seq = 0; live = thinking = null; toolEls = {}; askEls = {}; chgEls = {}; chgCount = 0; state = 'idle';
  logEl.replaceChildren(); $('#chglist').replaceChildren(); $('#changes').hidden = true; count(0); $('#send').hidden = false; $('#stop').hidden = true;
}
function heading() {
  $('#title').textContent = cur?.title || '新对话'; const w = cur?.workspace || draftWs;
  $('#ws').textContent = w; $('#ws').title = cur ? w : `${w}\n点击更换`; $('#ws').disabled = !!cur;
}
function draft() {
  cur = null; reset(); draftWs = localStorage.ws || info.default_workspace; heading();
  $('#assistant').value = info.default_assistant; pickModel(info.default_assistant);
  const e = el('div', 'empty'); e.append(el('h1', '', '想做点什么？'), el('p', 'note', '助手只能读写上方选的文件夹。改文件、跑命令之前会先问你。')); logEl.append(e);
  list(); $('#input').focus();
}
function pickModel(aid) { $('#model').value = info.assistants.find(a => a.id === aid)?.model || info.default_model; }
function open(s) {
  reset(); cur = s; heading(); $('#assistant').value = s.assistant; $('#model').value = s.model;
  if (!$('#assistant').value) $('#assistant').value = info.default_assistant; if (!$('#model').value) $('#model').value = info.default_model;
  es = new EventSource(`/api/sessions/${s.id}/events`);
  es.onmessage = m => { const e = JSON.parse(m.data); if (e.seq) { if (e.seq <= seq) return; seq = e.seq; } handlers[e.type]?.(e); };
}
let lt; const list = () => { clearTimeout(lt); lt = setTimeout(async () => {
  const ss = await api('GET', '/sessions').catch(() => null); if (!ss) return;
  $('#list').replaceChildren(...ss.map(s => {
    const d = el('div', 'item' + (s.id === cur?.id ? ' on' : '')), b = el('button', '', s.title), x = el('button', 'x', '✕');
    b.onclick = () => { open(s); list(); }; b.title = s.workspace; x.setAttribute('aria-label', '删除对话');
    x.onclick = guard(async () => { if (!confirm(`删除「${s.title}」？对话记录和撤销记录都会删掉，已改的文件不受影响。`)) return; await api('DELETE', '/sessions/' + s.id); if (cur?.id === s.id) draft(); else list(); });
    d.append(b); const t = s.state === 'waiting' ? '等你确认' : s.state === 'running' ? '进行中' : s.task ? '定时' : '';
    if (t) d.append(el('span', 'tag ' + s.state, t)); d.append(x);
    if (s.id === cur?.id) { cur.title = s.title; heading(); }
    return d;
  }));
}, 60); };

const input = $('#input'), grow = () => { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; };
input.oninput = grow;
const send = guard(async () => {
  const text = input.value.trim(); if (!text || state !== 'idle') return;
  if (!cur) open(await api('POST', '/sessions', { workspace: draftWs, assistant: $('#assistant').value, model: $('#model').value }));
  await api('POST', `/sessions/${cur.id}/messages`, { text }); input.value = ''; grow();
});
input.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(); } };
$('#send').onclick = send; $('#stop').onclick = guard(() => api('POST', `/sessions/${cur.id}/stop`));
$('#new').onclick = draft; $('#menu').onclick = () => document.body.classList.toggle('noside');
document.addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && e.key === 'n') { e.preventDefault(); draft(); } });
$('#showchanges').onclick = () => $('#changes').hidden = !$('#changes').hidden; $('#closechg').onclick = () => $('#changes').hidden = true;
$('#model').onchange = guard(async () => { if (cur) cur = await api('PATCH', '/sessions/' + cur.id, { model: $('#model').value }); });
$('#assistant').onchange = guard(async () => { pickModel($('#assistant').value); if (cur) cur = await api('PATCH', '/sessions/' + cur.id, { assistant: $('#assistant').value, model: $('#model').value }); });

const setWs = w => { draftWs = localStorage.ws = w; heading(); };
$('#ws').onclick = async () => { if (desk) { const p = await desk.pickFolder(draftWs); if (p) setWs(p); } else { $('#pickv').value = draftWs; $('#pick').showModal(); } };
$('#pickno').onclick = () => $('#pick').close(); $('#pickok').onclick = () => { if ($('#pickv').value.trim()) setWs($('#pickv').value.trim()); $('#pick').close(); };

async function loadInfo() {
  info = await api('GET', '/info');
  const fill = (s, xs, label) => { const v = s.value; s.replaceChildren(...xs.map(x => { const o = el('option', '', label(x)); o.value = x.id; return o; })); if (xs.some(x => x.id === v)) s.value = v; };
  fill($('#assistant'), info.assistants, a => a.name); fill($('#model'), info.models, m => m.name + (m.ready ? '' : '（缺密钥）'));
}
function settingsBody() {
  $('#keys').replaceChildren(...Object.entries(info.keys).map(([k, ok]) => {
    const l = el('div', 'line'), i = el('input'), b = el('button', '', '保存'); i.type = 'password'; i.placeholder = ok ? '已保存，填新的可替换' : '还没填'; i.setAttribute('aria-label', k + ' 密钥');
    b.onclick = guard(async () => { if (!i.value) return; await api('POST', '/keys', { name: k, value: i.value }); toast('已保存到钥匙串'); await loadInfo(); settingsBody(); });
    l.append(el('span', '', k), i, b); return l;
  }));
  const check = (name, path, good) => {
    const l = el('div', 'line'), m = el('span', 'msg'), b = el('button', '', '检查');
    b.onclick = async () => { b.disabled = true; m.className = 'msg'; m.textContent = '检查中…'; try { m.textContent = good(await api('POST', path)); } catch (e) { m.className = 'msg bad'; m.textContent = e.message; } b.disabled = false; };
    l.append(el('span', '', name), b, m); return l;
  };
  $('#checks').replaceChildren(...info.models.map(m => check(m.name, `/models/${encodeURIComponent(m.id)}/test`, () => '可以用')), ...info.mcp.map(n => check(n, `/mcp/${encodeURIComponent(n)}/test`, d => `已连接，${d.tools.length} 个工具`)));
}
$('#settings').onclick = guard(async () => { await loadInfo(); settingsBody(); $('#cfg').value = (await api('GET', '/config')).text; $('#cfgpath').textContent = info.home + '/config.yaml'; $('#cfgmsg').textContent = ''; $('#dlg').showModal(); });
$('#dclose').onclick = () => $('#dlg').close();
$('#cfgsave').onclick = async () => { const m = $('#cfgmsg'); try { await api('PUT', '/config', { text: $('#cfg').value }); m.className = 'msg'; m.textContent = '已保存，下一条消息起生效'; await loadInfo(); settingsBody(); } catch (e) { m.className = 'msg bad'; m.textContent = e.message; } };

guard(async () => { await loadInfo(); draft(); setInterval(list, 10000); })();
