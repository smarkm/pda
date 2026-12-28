const $ = s => document.querySelector(s);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const desk = window.desktop;                       // Electron 提供；浏览器里没有
if (desk) { document.body.classList.add('app'); desk.onStatus(t => toast(t)); }
let info, cur = null, es = null, seq = 0, live = null, thinking = null, state = 'idle', draftWs = null, draftSetup = { folders: [], tools: null }, draftProject = null;
let toolEls = {}, askEls = {}, chgEls = {}, chgCount = 0;

async function api(method, path, body) {
  const r = await fetch('/api' + path, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body && JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : '请求失败');
  return d;
}
let tt; const toast = m => { $('#toast').textContent = m; $('#toast').classList.add('on'); clearTimeout(tt); tt = setTimeout(() => $('#toast').classList.remove('on'), 4000); };
window.toast = toast; window.currentFolder = () => cur?.workspace || draftWs;      // 给终端面板用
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
  done() { clearLive(); window.files?.refresh(); },
  state(e) {
    state = e.state; const busy = state !== 'idle';
    if (e.pending) for (const id in askEls) if (!e.pending.includes(id)) handlers.approval_done({ id });   // 上次退出时没处理的确认
    $('#send').hidden = busy; $('#stop').hidden = !busy;
    if (state === 'running') handlers.thinking(); else { thinking?.remove(); thinking = null; }
    list();
  }
};
function count(n) { chgCount += n; $('#nchg').textContent = chgCount || ''; $('#showchanges').hidden = !chgCount; window.files?.drawTabs(); }

function reset() {
  es?.close(); es = null; seq = 0; live = thinking = null; toolEls = {}; askEls = {}; chgEls = {}; chgCount = 0; state = 'idle';
  logEl.replaceChildren(); $('#chglist').replaceChildren(); count(0); $('#send').hidden = false; $('#stop').hidden = true;
}
function heading() {
  $('#title').textContent = cur?.title || '新对话'; const w = cur?.workspace || draftWs;
  $('#ws').textContent = w; $('#ws').title = w + (cur || draftProject ? '\n点击浏览' : '\n点击更换');
}
function draft(p) {
  // 项目里的新对话：沿用项目的文件夹、工具、助手和模型
  cur = null; draftSetup = { folders: p?.folders || [], tools: p?.tools || null, project: p?.id || null }; reset(); draftWs = p ? p.workspace : draftProject ? info.default_workspace : draftWs || info.default_workspace; draftProject = p || null; history.replaceState(null, '', location.pathname); heading();
  const a = info.assistants.some(x => x.id === p?.assistant) ? p.assistant : info.default_assistant;
  $('#assistant').value = a; pickModel(a); if (p?.model && [...$('#model').options].some(o => o.value === p.model)) $('#model').value = p.model; window.files?.setupChanged();
  const e = el('div', 'empty'); e.append(el('h1', '', p ? `在「${p.name}」里做点什么？` : '想做点什么？'), el('p', 'note', '助手只能读写上方选的文件夹。改文件、跑命令之前会先问你。')); logEl.append(e);
  list(); $('#input').focus();
}
async function setModel() {
  const id = $('#model').value; await api('PUT', '/last-model', { id }); info.default_model = id;
  if (cur) { cur = await api('PATCH', '/sessions/' + cur.id, { model: id }); if (state !== 'idle') toast('下一条消息起用新模型'); }
}
function pickModel(aid) { $('#model').value = info.assistants.find(a => a.id === aid)?.model || info.default_model; }
function open(s) {
  reset(); cur = s; heading(); history.replaceState(null, '', '#' + s.id); $('#assistant').value = s.assistant; $('#model').value = s.model;
  if (!$('#assistant').value) $('#assistant').value = info.default_assistant; if (!$('#model').value) $('#model').value = info.default_model;
  window.files?.setupChanged();
  es = new EventSource(`/api/sessions/${s.id}/events`);
  es.onmessage = m => { const e = JSON.parse(m.data); if (e.seq) { if (e.seq <= seq) return; seq = e.seq; } handlers[e.type]?.(e); };
}
const list = () => window.sidebar?.refresh();

const input = $('#input'), grow = () => { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; };
input.oninput = () => { sessionStorage.input = input.value; grow(); };
const send = guard(async () => {
  const text = input.value.trim(); if (!text || state !== 'idle') return;
  if (!cur) open(await api('POST', '/sessions', { workspace: draftWs, assistant: $('#assistant').value, model: $('#model').value, ...draftSetup }));
  await api('POST', `/sessions/${cur.id}/messages`, { text }); input.value = sessionStorage.input = ''; grow();
});
input.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(); } };
$('#send').onclick = send; $('#stop').onclick = guard(() => api('POST', `/sessions/${cur.id}/stop`));
$('#new').onclick = () => draft(); $('#menu').onclick = () => document.body.classList.toggle('noside');
document.addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.code === 'KeyE') { e.preventDefault(); $('#showpanel').click(); } if ((e.metaKey || (e.ctrlKey && !/Mac/.test(navigator.platform))) && e.key === 'n') { e.preventDefault(); draft(); } });
$('#showchanges').onclick = () => window.files.show('changes');
$('#model').onchange = guard(setModel);
$('#assistant').onchange = guard(async () => { pickModel($('#assistant').value); if (cur) cur = await api('PATCH', '/sessions/' + cur.id, { assistant: $('#assistant').value, model: $('#model').value, tools: null }); else draftSetup.tools = null; window.files.setupChanged(); });

const setWs = w => { draftWs = w; draftSetup.folders = draftSetup.folders.filter(f => f.path !== w); heading(); window.files.setupChanged(); };
// 桌面版用系统的选择窗口；浏览器里手动填路径
const pickFolder = title => desk ? desk.pickFolder(cur?.workspace || draftWs) : new Promise(done => {
  const d = $('#pick'); $('#pickt').textContent = title; $('#pickv').value = cur?.workspace || draftWs; let out = null;
  $('#pickok').onclick = () => { out = $('#pickv').value.trim() || null; d.close(); }; $('#pickno').onclick = () => d.close(); d.onclose = () => done(out); d.showModal();
});
$('#ws').onclick = guard(async () => { if (cur || draftProject) return window.files.show('files'); const p = await pickFolder('用哪个文件夹？'); if (p) setWs(p); });

// 给 files.js 用：当前对话（或还没发出的新对话）的文件夹和工具
window.pda = {
  el, api, guard, toast, md, desk, pickFolder, changeCount: () => chgCount,
  setup: () => { const s = cur || { workspace: draftWs || info?.default_workspace || '/', ...draftSetup }; return { workspace: s.workspace, folders: s.folders, tools: s.tools, all: info.tools, defaults: info.assistants.find(a => a.id === $('#assistant').value)?.tools || [] }; },
  // 下拉框：第一项是「跟随默认」
  options(sel, xs, none, value) { sel.replaceChildren(...[{ id: '', name: none }, ...xs].map(x => { const o = el('option', '', x.name); o.value = x.id; return o; })); sel.value = value || ''; if (sel.selectedIndex < 0) sel.value = ''; },
  modelOptions(sel, none, value) { const o = el('option', '', none); o.value = ''; sel.replaceChildren(o, ...[...$('#model').children].map(n => n.cloneNode(true))); if (value && ![...sel.options].some(x => x.value === value)) { const e = el('option', '', value.split('::').pop()); e.value = value; sel.append(e); } sel.value = value || ''; },
  open, draft, heading, current: () => cur, draftProject: () => draftProject, info: () => info,
  renamed(s) { if (cur?.id === s.id) { cur = { ...cur, title: s.title, project: s.project }; heading(); } },
  async saveSetup(p) {
    if (cur) { cur = await api('PATCH', '/sessions/' + cur.id, p); if (state !== 'idle') toast('下一条消息起生效'); } else Object.assign(draftSetup, p);
    window.files.setupChanged();
  },
};

async function loadInfo() {
  info = await api('GET', '/info');
  const fill = (s, xs, label) => { const v = s.value; s.replaceChildren(...xs.map(x => { const o = el('option', '', label(x)); o.value = x.id; return o; })); if (xs.some(x => x.id === v)) s.value = v; };
  fill($('#assistant'), info.assistants, a => a.name);
  const s = $('#model'), v = s.value, opt = (m, t) => { const o = el('option', '', t + (m.ready ? '' : '（缺密钥）')); o.value = m.id; return o; };
  s.replaceChildren(...info.sources.map(src => {
    const ms = info.models.filter(m => m.source === src.id);
    if (ms.length === 1) return opt(ms[0], src.name);
    const g = el('optgroup'); g.label = src.name; g.append(...ms.map(m => opt(m, m.model || m.name))); return g;
  }));
  // 正在用的模型即使没勾选，也要留在菜单里
  for (const id of [cur?.model, info.default_model]) if (id && ![...s.options].some(o => o.value === id) && id.includes('::') && info.sources.some(x => x.id === id.split('::')[0])) s.append(opt({ id, ready: true }, id.split('::')[1]));
  if ([...s.options].some(o => o.value === v)) s.value = v;
}
function settingsBody() {
  $('#keys').replaceChildren(...Object.entries(info.keys).map(([k, ok]) => {
    const l = el('div', 'line'), i = el('input'), b = el('button', '', '保存'); i.type = 'password'; i.placeholder = ok ? '已保存，填新的可替换' : '还没填'; i.setAttribute('aria-label', k + ' 密钥');
    b.onclick = guard(async () => { if (!i.value) return; await api('POST', '/keys', { name: k, value: i.value }); toast('已保存到钥匙串'); await loadInfo(); settingsBody(); });
    l.append(el('span', '', k), i, b); return l;
  }));
  $('#sources').replaceChildren(...info.sources.map(sourceRow));
  if (!info.mcp.length) $('#checks').textContent = '没有配置';
  const check = (name, path, good) => {
    const l = el('div', 'line'), m = el('span', 'msg'), b = el('button', '', '检查');
    b.onclick = async () => { b.disabled = true; m.className = 'msg'; m.textContent = '检查中…'; try { m.textContent = good(await api('POST', path)); } catch (e) { m.className = 'msg bad'; m.textContent = e.message; } b.disabled = false; };
    l.append(el('span', '', name), b, m); return l;
  };
  $('#checks').replaceChildren(...info.mcp.map(n => check(n, `/mcp/${encodeURIComponent(n)}/test`, d => `已连接，${d.tools.length} 个工具`)));
}
function sourceRow(src) {
  const box = el('div', 'src'), l = el('div', 'line'), m = el('span', 'msg', '检测中…'), more = el('div', 'found'), again = el('button', '', '重新检测'), url = `/models/${encodeURIComponent(src.id)}`;
  const main = info.models.find(x => x.id === src.id);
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
$('#settings').onclick = guard(async () => { await loadInfo(); settingsBody(); $('#cfg').value = (await api('GET', '/config')).text; $('#cfgpath').textContent = info.home + '/config.yaml'; $('#cfgmsg').textContent = ''; $('#dlg').showModal(); });
$('#dclose').onclick = () => $('#dlg').close();
$('#cfgsave').onclick = async () => { const m = $('#cfgmsg'); try { await api('PUT', '/config', { text: $('#cfg').value }); m.className = 'msg'; m.textContent = '已保存，下一条消息起生效'; await loadInfo(); settingsBody(); } catch (e) { m.className = 'msg bad'; m.textContent = e.message; } };

guard(async () => { await loadInfo();
  const id = location.hash.slice(1), old = id && (await api('GET', '/sessions')).find(s => s.id === id);   // 重启后回到原来的对话
  if (old) { open(old); list(); } else draft();
  window.restoreFocus?.();
  input.value = sessionStorage.input || ''; grow(); setInterval(list, 10000);
  await api('POST', '/detect-local'); await loadInfo(); })();
