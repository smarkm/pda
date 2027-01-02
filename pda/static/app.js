const $ = s => document.querySelector(s);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const desk = window.desktop;                       // Electron 提供；浏览器里没有
if (desk) { if (/Mac/.test(navigator.platform)) document.body.classList.add('app'); desk.onStatus(t => toast(t)); desk.onFull?.(on => document.body.classList.toggle('full', on)); }
let info, cur = null, es = null, seq = 0, live = null, state = 'idle', draftWs = null, draftSetup = { folders: [], tools: null }, draftProject = null;
let toolEls = {}, askEls = {}, chgEls = {}, chgCount = 0;

// 引擎给的说明文字在这里译一次。只动固定的几项，用户写的内容（对话、待办、技能说明）不碰
function local(d) {
  if (document.documentElement.lang.startsWith('zh') && /Mac/.test(navigator.platform)) return d;      // 其他系统上还要换快捷键的写法
  const tr = (o, ...ks) => { for (const k of ks) if (typeof o?.[k] === 'string') o[k] = $tr(o[k]); }, exact = (o, k) => { if (typeof o?.[k] === 'string') o[k] = $t(o[k]); };
  const panel = p => { const x = p.data; tr(p, 'error'); if (!x || p.type === 'todo' || p.type === 'schedule') return; tr(x, 'warning');
    for (const m of x.metrics || []) { exact(m, 'label'); exact(m, 'unit'); exact(m, 'since'); if (p.type === 'system') tr(m, 'label', 'unit', 'value'); if (p.type === 'market') tr(m, 'unit'); }
    if (p.type === 'system') for (const i of x.items || []) tr(i, 'title', 'note', 'tip'); if (p.type === 'script' && x.markdown) x.markdown = x.markdown.split('\n').map(l => $t(l)).join('\n'); };
  if (Array.isArray(d)) { for (const x of d) { if (x && 'board' in x) panel(x); else if (x && 'kind' in x && 'every' in x) tr(x, 'error'); } return d; }
  if (d.groups && d.app) { for (const g of d.groups) { tr(g, 'name', 'empty', 'error'); for (const a of g.items) { tr(a, 'broken'); if (g.id === 'basic') tr(a, 'name', 'what'); else exact(a, 'what'); a.who = a.who.map(n => $t(n)); } } d.app.forEach(a => tr(a, 'name', 'what', 'where')); }
  if (d.assistants && d.sources) { tr(d, 'config_error'); for (const x of [...d.assistants, ...d.tools, ...d.models, ...d.sources]) exact(x, 'name'); }
  if (d.repos && d.skills) d.repos.forEach(r => tr(r, 'error'));
  if ('downloading' in d) tr(d, 'error'); if ('board' in d && 'type' in d) panel(d); if (typeof d.text === 'string' && Object.keys(d).length === 1) tr(d, 'text');
  return d;
}
async function api(method, path, body) {
  const r = await fetch('/api' + path, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body && JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(typeof d.detail === 'string' ? $tr(d.detail) : $t('请求失败')), { status: r.status });
  return local(d);
}
let tt; const toast = m => { $('#toast').textContent = m; $('#toast').classList.add('on'); clearTimeout(tt); tt = setTimeout(() => $('#toast').classList.remove('on'), 4000); };
window.toast = toast; window.currentFolder = () => cur?.workspace || draftWs;      // 给终端面板用
const guard = f => async (...a) => { try { return await f(...a); } catch (e) { toast(e.message); } };

const titled = s => !s || s === '新对话' ? $t('新对话') : s;      // 没起名的对话，库里存的是「新对话」
// 显示用：家目录写成 ~，真正的路径不变
const tilde = p => { const h = info?.user_home; return h && h !== '/' && (p === h || p.startsWith(h + '/')) ? '~' + p.slice(h.length) : p; };
// 「**“这样”**的」按标准写法不算加粗（星号挨着标点，外面又紧跟着字），中文里却很常见，单独认一下
marked.use({ extensions: [{ name: 'strong2', level: 'inline', start: s => { const i = s.indexOf('**'); return i < 0 ? undefined : i; },
  tokenizer(s) { const m = /^\*\*([^\s*](?:[^*\n]*[^\s*])?)\*\*(?!\*)/.exec(s); if (m && /[\u3000-\u9fff\uff00-\uffef“”‘’…—]/.test(m[1])) return { type: 'strong', raw: m[0], text: m[1], tokens: this.lexer.inlineTokens(m[1]) }; } }] });
const md = t => DOMPurify.sanitize(marked.parse(t), { FORBID_TAGS: ['style', 'form', 'input', 'iframe'], FORBID_ATTR: ['style'] });
document.addEventListener('click', e => { const a = e.target.closest('.ai a'); if (a) { e.preventDefault(); if (/^https?:/i.test(a.href) && a.origin !== location.origin) window.open(a.href, '_blank', 'noopener'); } });

function diffView(d) {
  const w = el('div', 'diff');
  for (const l of d.trimEnd().split('\n')) {
    if (/^(---|\+\+\+) /.test(l)) continue;
    w.append(el('div', l[0] === '+' ? 'a' : l[0] === '-' ? 'd' : l.startsWith('@@') ? 'h' : '', l || ' '));
  }
  if (!w.children.length) w.append(el('div', 'h', $t('（没有内容变化）')));
  return w;
}
const NAMES = { read_file: $t('读取'), list_files: $t('查看文件夹'), search_files: $t('搜索'), write_file: $t('写入'), edit_file: $t('修改'), run_command: $t('执行'), fetch_url: $t('打开网页'), web_search: $t('搜索网页') };
const brief = (n, a) => NAMES[n] ? [NAMES[n], a.path || a.command || a.url || a.query || ''] : [n, Object.keys(a).length ? JSON.stringify(a) : ''];

const chat = $('#chat'), logEl = $('#log');
// 新内容出来时要不要跟着滚：人往上滑一点就停住，滑回最底下、点「回到最新」或自己发了消息才接着跟
let follow = true, hid = false, lastTop = 0, lastH = 0, upAt = -1e9, downAt = -1e9; const downBtn = $('#down'), gap = () => chat.scrollHeight - chat.scrollTop - chat.clientHeight;
function look() {      // 先看看人是不是动过滚动条。内容变短时浏览器也会往上挪，那不算
  if (hid || !chat.clientHeight) return; const t = chat.scrollTop, h = chat.scrollHeight, g = gap();
  if (g <= 2) { if (t > lastTop || performance.now() - upAt > 1000) follow = true; } else if (t < lastTop - 1 && h >= lastH && performance.now() - downAt > 800) follow = false; else if (g < 120 && t > lastTop + 1) follow = true;
  lastTop = t; lastH = h;
}
function keep() { if (follow) { chat.scrollTop = chat.scrollHeight; lastTop = chat.scrollTop; lastH = chat.scrollHeight; } paintDownBtn(); }
function paintDownBtn() { const on = !follow && gap() > 40, ask = on && Object.keys(askEls).length > 0; downBtn.hidden = !on; downBtn.classList.toggle('ask', ask); downBtn.lastChild.textContent = ask ? $t('等你确认') : ''; downBtn.title = $t('回到最新'); downBtn.setAttribute('aria-label', ask ? $t('等你确认') : $t('回到最新')); }
chat.addEventListener('scroll', () => { look(); paintDownBtn(); }, { passive: true });
// 手一往上动就停。等滚动条真的动了再停来不及：新字一来，刚开始的滚动就被打断了
const up = () => { if (chat.scrollTop > 0) { follow = false; upAt = performance.now(); } };
chat.addEventListener('wheel', e => {
  if (e.ctrlKey || !e.deltaY) return; const dn = e.deltaY > 0;
  for (let n = e.target; n && n !== chat; n = n.parentElement) if ((dn ? n.scrollHeight - n.scrollTop - n.clientHeight > 1 : n.scrollTop > 0) && /auto|scroll/.test(getComputedStyle(n).overflowY)) return;      // 在命令输出那种小框里滚的不算
  if (!dn) { downAt = -1e9; return up(); }
  downAt = performance.now(); if (gap() <= e.deltaY * (e.deltaMode ? 20 : 1)) { follow = true; upAt = -1e9; }      // 这一下够滚到底，就接着跟
}, { passive: true });
chat.addEventListener('mousedown', e => { if (e.target === chat && e.offsetX > chat.clientWidth) up(); });      // 拖滚动条
document.addEventListener('keydown', e => { if (['PageUp', 'Home', 'ArrowUp'].includes(e.key) && !e.target.closest('input,textarea,select,[contenteditable],.xterm,dialog,aside,nav')) up(); });
downBtn.onclick = () => { follow = true; upAt = -1e9; keep(); $('#input').focus({ preventScroll: true }); };
logEl.addEventListener('click', e => { if (e.target.closest('summary,.shead')) { follow = false; setTimeout(() => { look(); paintDownBtn(); }, 60); } });      // 点开一步看细节时别把它滚走
new ResizeObserver(() => { if (!chat.clientHeight) { hid = true; return; } hid = false; keep(); }).observe(chat);      // 从看板切回来、输入框变高
new ResizeObserver(() => { if (chat.clientHeight) keep(); }).observe(logEl);      // 图片加载完、末尾多出一行
function add(node) {
  look();
  if (node && !node.isConnected) logEl.insertBefore(node, run?.node.isConnected ? run.node : null);      // 状态行始终在最后
  keep();
}
const clearLive = () => { live?.node.remove(); live = null; };

// 对话末尾的状态行：正在做什么、多久了、第几步。结束后换成一行小结
let run = null, unfinished = false;
const took = s => s < 60 ? $t`${s} 秒` : s < 3600 ? $t`${Math.floor(s / 60)} 分 ${s % 60} 秒` : $t`${Math.floor(s / 3600)} 小时 ${Math.floor(s % 3600 / 60)} 分`;
const facts = (secs, steps) => took(Math.max(0, Math.round(secs))) + (steps ? $t` · ${steps} 步` : '');
// 干活时的 PDA 笑脸：想的时候眼睛四处看，回答时嘴在动，等你确认时歪头看着你。动作都在 style.css 的 .pface
function pface() {
  const n = el('span', 'pface'); n.setAttribute('aria-hidden', 'true');
  n.innerHTML = '<svg viewBox="230 240 580 590"><g class="look"><path class="eye" d="M294 514V306H374A72 72 0 0 1 374 450H294"/></g><g class="look"><path class="eye" d="M590 514L664 306L738 514"/></g><path class="mouth" d="M374 628H650A138 138 0 0 1 374 628Z"/></svg>'; return n;
}
// 新对话里的大笑脸：眼睛跟着鼠标，打字时看着输入框，点一下会笑
function hello() {
  const n = pface(); n.classList.add('big'); n.dataset.mood = 'idle'; let t;
  n.onclick = () => { clearTimeout(t); n.dataset.mood = 'grin'; t = setTimeout(() => n.dataset.mood = 'idle', 900); }; return n;
}
let lookAt = 0;
function look(x, y) {
  cancelAnimationFrame(lookAt); lookAt = requestAnimationFrame(() => {
    const n = $('.pface.big'); if (!n || !n.offsetWidth || matchMedia('(prefers-reduced-motion:reduce)').matches) return;
    const r = n.getBoundingClientRect(), dx = x - r.left - r.width / 2, dy = y - r.top - r.height / 2, d = Math.hypot(dx, dy) || 1, k = Math.min(1, d / 220) * 40;
    for (const g of n.querySelectorAll('.look')) g.style.transform = `translate(${dx / d * k}px,${dy / d * k}px)`;
  });
}
document.addEventListener('pointermove', e => look(e.clientX, e.clientY), { passive: true });
document.addEventListener('input', e => { if (e.target.id === 'input') { const r = e.target.getBoundingClientRect(); look(r.left + Math.min(r.width, 20 + e.target.value.length * 9), r.top + r.height / 2); } });
// 状态图标，到处都用这一套；旁边总有文字，所以读屏跳过
const STATES = {
  running: '<circle cx="8" cy="8" r="6" opacity=".25"/><path d="M8 2a6 6 0 0 1 6 6"/>', waiting: '<circle cx="8" cy="8" r="7" class="f"/><path d="M8 4.5v4M8 11.2v.1"/>',
  team: '<path d="M4 2.5h8M4 13.5h8M5 2.5c0 3 6 4 6 5.5s-6 2.5-6 5.500M11 2.500c0 3-6 4-6 5.500s6 2.5 6 5.5"/>', queued: '<circle cx="8" cy="8" r="6"/><path d="M8 4.700V8l2.3 1.5"/>',
  ok: '<circle cx="8" cy="8" r="7" class="f"/><path d="M4.9 8.300l2.1 2.1 4-4.5"/>', stopped: '<circle cx="8" cy="8" r="6"/><path d="M6.2 6.200h3.600v3.600H6.200z"/>',
  error: '<circle cx="8" cy="8" r="7" class="f"/><path d="M5.7 5.700l4.6 4.600M10.3 5.700l-4.6 4.6"/>', idle: '<circle cx="8" cy="8" r="6" stroke-dasharray="1.5 2.270"/>',
};
function stateIcon(st, n = el('span')) { if (n.dataset.st !== st) { n.dataset.st = st; n.className = 'si i-' + st; n.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${STATES[st]}</svg>`; } return n; }
function busy(label, wait) {
  if (!run) {
    const n = el('div', 'run'), text = el('span'), time = el('span', 'time'); text.setAttribute('role', 'status'); time.setAttribute('aria-live', 'off'); const face = pface(), team = el('button', 'ghost tsee', $t('看团队')); team.type = 'button'; team.hidden = true; n.append(face, text, time, team); window.orgs.opener(team);
    run = { node: n, face, text, time, team, started: Date.now() / 1000, steps: 0 }; run.timer = setInterval(tick, 1000);
  }
  if (label && run.text.textContent !== label) run.text.textContent = label;
  const mood = wait ? 'ask' : live ? 'talk' : 'think'; if (run.face.dataset.mood !== mood) run.face.dataset.mood = mood;      // 不重复设，免得动画从头来
  run.node.classList.toggle('wait', !!wait); tick(); add(run.node);
}
function tick() { if (run) run.team.hidden = !goingCrew().length; if (run) run.time.textContent = facts(Date.now() / 1000 - run.started, run.steps); crewTick(); }
function idle() { if (!run) return; clearInterval(run.timer); run.node.remove(); run = null; }

// 连续的步骤合成一行，默认收起；只有一步时直接显示那一步
let group = null;
function addStep(d) {
  if (!group) {
    const n = el('div', 'steps'), b = el('button', 'shead'), list = el('div', 'slist'); b.hidden = true; b.setAttribute('aria-expanded', false);
    b.onclick = () => { list.hidden = !list.hidden; b.setAttribute('aria-expanded', !list.hidden); }; n.append(b, list); group = { n, b, list }; add(n);
  }
  group.list.append(d); if (group.list.children.length === 2) { group.b.hidden = false; group.list.hidden = true; } d.group = group; summarize(group); add();
}
function summarize(g) {
  const all = [...g.list.children], of = (...names) => all.filter(d => names.includes(d.tool.name)), files = ds => new Set(ds.map(d => d.tool.args.path)).size, bad = all.filter(d => d.classList.contains('bad')).length, known = Object.keys(NAMES), other = all.filter(d => !known.includes(d.tool.name)).length;
  const say = [[files(of('read_file')), n => $t`读取 ${n} 个文件`], [of('list_files').length, () => $t('查看文件夹')], [of('search_files').length, n => $t`搜索 ${n} 次`], [files(of('write_file', 'edit_file')), n => $t`写了 ${n} 个文件`], [of('run_command').length, n => $t`执行 ${n} 条命令`], [of('web_search').length, n => $t`搜网页 ${n} 次`], [of('fetch_url').length, n => $t`打开 ${n} 个网页`], [other, n => $t`用其他工具 ${n} 次`]];
  g.b.replaceChildren(el('span', 'tw', '›'), el('span', '', say.filter(([n]) => n).map(([n, f]) => f(n)).join($t('，'))), el('span', 'time', bad ? $t` · ${bad} 个没成功` : ''));
}

// ---- 重试和编辑：回到某条消息之前重新来 ----
function addUser(e) {
  const w = el('div', 'uwrap'), acts = el('div', 'uacts'), b = el('div', 'user', e.text); w.seq = e.seq; w.text = e.text; w.images = e.images || [];
  if (w.images.length) { const s = el('div', 'ushots'); s.append(...w.images.map(n => thumb(`/api/sessions/${cur.id}/images/${n}`))); w.append(s); b.hidden = !e.text; }
  const btn = (t, label, f) => { const x = el('button', 'ghost', t); x.title = label; x.setAttribute('aria-label', label); x.onclick = f; return x; };
  acts.append(btn($t('编辑'), $t('改一下这条消息，从这里重新来'), () => editUser(w)), btn($t('重试'), $t('用同样的内容重新来'), () => redo(w, w.text))); w.append(b, acts); add(w);
}
function addEnd(cls, text) {
  const n = el('div', 'end ' + cls), b = el('button', 'link', $t('重试')), last = [...logEl.querySelectorAll('.uwrap')].pop(); n.append(el('span', '', text));
  if (last) { b.title = $t('重新回答；可以先换个模型'); b.onclick = () => redo(last, last.text); n.append(b); } add(n);
}
function editUser(w) {
  if (state !== 'idle') return; const t = el('textarea', 'field'), row = el('div', 'row'), no = el('button', '', $t('取消')), yes = el('button', 'pri', $t('重新发送')), b = w.querySelector('.user'), old = [...w.children];
  const fit = () => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; }, back = () => { w.classList.remove('editing'); w.replaceChildren(...old); };
  t.value = w.text; t.setAttribute('aria-label', $t('编辑消息')); t.oninput = fit; no.onclick = back;
  yes.onclick = async () => { if (!t.value.trim() && !w.images.length) return; yes.disabled = true; try { await redo(w, t.value.trim()); } finally { yes.disabled = false; } };
  t.onkeydown = e => { if (e.isComposing || e.keyCode === 229) return; if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); yes.click(); } else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); back(); } };
  row.append(el('span', 'note', $t('回车重新发送，⇧ 回车换行')), el('span', 'sp'), no, yes); w.classList.add('editing'); w.replaceChildren(...w.querySelectorAll('.ushots'), t, row); fit(); t.focus(); t.setSelectionRange(t.value.length, t.value.length);
}
// 会丢掉后面的消息、或者之后改过文件时，先问
function askRedo(later, files) {
  if (!later && !files.length) return Promise.resolve('go');
  const d = $('#redo'), names = [...new Set(files.map(c => c.querySelector('code').textContent.replace(/^新增 /, '')))]; let out = '';
  $('#redot').textContent = later ? $t('从这条消息重新来？') : $t('重新来之前，要撤销刚才的改动吗？');
  $('#redon').textContent = [later && $t`后面的 ${later} 条消息和回答会删掉，找不回来。`, names.length && $t`这之后改过 ${names.length} 个文件：${names.slice(0, 4).join($t('、'))}${names.length > 4 ? $t(' 等') : ''}。`].filter(Boolean).join('\n');
  $('#redoundo').hidden = !names.length; $('#redogo').textContent = names.length ? $t('保留改动，重新来') : $t('重新来'); $('#redogo').className = names.length ? '' : 'pri';
  return new Promise(done => { $('#redoundo').onclick = () => { out = 'undo'; d.close(); }; $('#redogo').onclick = () => { out = 'go'; d.close(); }; $('#redono').onclick = () => d.close(); d.onclose = () => done(out); d.showModal(); });
}
const redo = guard(async (w, text) => {
  if (state !== 'idle' || !cur) return; const sid = cur.id, all = [...logEl.querySelectorAll('.uwrap')];
  const files = Object.values(chgEls).filter(c => c.seq > w.seq && !c.classList.contains('rev')).sort((a, b) => b.seq - a.seq), how = await askRedo(all.length - 1 - all.indexOf(w), files);
  if (!how || cur?.id !== sid) return;
  if (how === 'undo') for (const c of files) await api('POST', `/changes/${c.change}/revert`);      // 从最近的开始撤销
  follow = true; await api('POST', `/sessions/${sid}/redo`, { seq: w.seq, text });
});

// 输入框旁的 token 用量
const short = n => n < 1000 ? String(n) : n < 999500 ? (n / 1000).toFixed(n < 99950 ? 1 : 0).replace(/\.0$/, '') + 'k' : (n / 1e6).toFixed(n < 99.95e6 ? 2 : 0).replace(/\.?0+$/, '') + 'M';
function showUsage(u) {
  const b = $('#usage'), n = x => x.toLocaleString('en-US'); b.hidden = !u?.sent && !u?.got; if (b.hidden) return;
  b.replaceChildren(el('span', '', '↑ ' + short(u.sent)), el('span', '', '↓ ' + short(u.got)));
  b.title = [$t('这个对话一共用掉的 token'), $t`输入 ${n(u.sent)}` + (u.cached ? $t`（其中 ${n(u.cached)} 命中缓存，云端一般更便宜）` : ''), $t`输出 ${n(u.got)}`, $t`最近一次请求发了 ${n(u.last)}，占模型上下文的 ${Math.round(u.last / u.size * 100)}%`, ...(u.parts ? [$t`　之前的对话和这条消息约 ${n(u.parts.history)}`, $t`　工具说明约 ${n(u.parts.tools)}`, $t`　助手、项目和技能说明约 ${n(u.parts.system)}`] : [])].join('\n'); b.setAttribute('aria-label', b.title);
}

// ---- 团队：派出去的每个人一行，点开看任务和结果 ----
let crewEls = {}, crewBox = null;
const goingCrew = () => Object.values(crewEls).filter(r => r.status === 'going');
const openKid = guard(async sid => openSession(await api('GET', '/sessions/' + sid)));
function crewRow(e) {
  const d = el('details', 'mate'), s = el('summary'), body = el('div', 'mbody'), acts = el('div', 'row'), see = el('button', '', $t('看过程')), halt = el('button', '', $t('停掉他'));
  d.dot = stateIcon('running'); d.now = el('span', 'now'); d.facts = el('span', 'time'); d.job = el('div', 'mjob'); d.out = el('div', 'ai');
  const model = el('span', 'tag', ''); d.model = model; s.append(d.dot, el('b', '', e.who.split('/').pop()), model, d.now, d.facts); s.title = e.who;
  see.onclick = () => openKid(d.sid); halt.onclick = guard(() => api('POST', `/sessions/${d.sid}/stop`)); d.halt = halt; acts.append(see, halt); body.append(d.job, d.out, acts); d.append(s, body); return d;
}
function paintTeam() {      // 输入框旁的团队按钮：用团队时才有，数字是在忙的人数
  const id = cur ? cur.assistant : $('#assistant').value, b = $('#teambtn'), n = goingCrew().length; b.hidden = !id?.startsWith('org:'); b.querySelector('i').textContent = n || ''; const t = n ? $t`团队状态：${n} 个人在忙` : $t('团队状态'); b.title = t; b.setAttribute('aria-label', t);
}
function crewTick() { paintTeam(); for (const r of goingCrew()) r.facts.textContent = took(Math.max(0, Math.round(Date.now() / 1000 - r.at))); }
function crewEnd(r, status, e = {}) {
  stateIcon(status, r.dot); r.status = status; r.className = 'mate ' + status + (r.deep ? ' deep' : ''); r.halt.hidden = true;
  r.now.textContent = status === 'ok' ? (e.answer || '').replace(/[#*`>|]/g, '').split('\n').find(x => x.trim())?.trim().slice(0, 120) || $t('做完了') : status === 'stopped' ? $tr(e.why || '') || $t('已停止') : $t('没做成：') + $tr(e.answer || '');
  r.facts.textContent = e.secs == null ? '' : facts(e.secs, e.steps) + (e.sent ? ` · ↑ ${short(e.sent)} ↓ ${short(e.got)}` : ''); r.out.innerHTML = status === 'ok' ? md(e.answer || '') : '';
}

// 忙的时候说的话：排队的先显示在最后
let queue = [], free = true, grants = []; const qbox = el('div', 'queue');
function paintQueue() { qbox.replaceChildren(...queue.map(t => el('div', 'user', t)), el('div', 'note', $t('做完这一条就接着做'))); if (queue.length) { look(); logEl.append(qbox); keep(); } else qbox.remove(); }
function paintSend() { const on = state !== 'idle'; $('#stop').hidden = !on; $('#send').hidden = on && !free && !$('#input').value.trim() && !shots.length; $('#stop').title = on && goingCrew().length ? $t('停掉总管和所有在干活的人') : ''; }
const crewText = () => $t`${goingCrew().length} 个人在干活，你可以接着说话`;

const handlers = {
  aside(e) { clearLive(); group = null; const w = el('div', 'uwrap2'); w.append(el('div', 'user', e.text)); add(w); },
  back(e) { unfinished = true; group = null; add(el('div', 'note back', e.stopped ? $t`你停掉了 ${e.stopped}，总管在重新安排` : $t`${e.who} 交回了结果`)); },
  resume(e) { unfinished = true; group = null; add(el('div', 'note back', e.more ? $t`还有 ${e.n} 件断掉的活没安排，已经提醒总管` : e.n ? $t`程序重启过，总管接着安排没做完的 ${e.n} 件活` : $t('程序重启过，总管接着做没做完的'))); },
  crew(e) {
    clearLive(); let r = crewEls[e.id];
    if (!r) {
      r = crewEls[e.id] = crewRow(e); const boss = e.by && crewEls[e.by];
      if (boss) { r.deep = true; let at = boss; while (at.nextElementSibling?.deep) at = at.nextElementSibling; at.after(r); }
      else { if (!crewBox?.isConnected || crewBox !== [...logEl.children].filter(x => x !== run?.node).pop()) { crewBox = el('div', 'crew'); group = null; add(crewBox); } crewBox.append(r); }
    }
    r.sid = e.sid; r.at = e.at || Date.now() / 1000; r.status = 'going'; stateIcon('queued', r.dot); r.className = 'mate going' + (r.deep ? ' deep' : ''); r.model.textContent = e.model; r.job.textContent = e.task; r.now.textContent = (e.again ? $t('接着改：') : '') + e.task.replace(/\s+/g, ' ').slice(0, 120); r.out.textContent = ''; r.halt.hidden = false;
    crewTick(); add(); if (run) busy(crewText());
  },
  crew_on(e) { const r = crewEls[e.id]; if (r?.status === 'going') stateIcon('running', r.dot); },
  crew_now(e) { const r = crewEls[e.id]; if (r?.status === 'going') { if (r.dot.dataset.st === 'queued') stateIcon('running', r.dot); const [name, what] = brief(e.name, e.args); r.now.textContent = name + ' ' + what.slice(0, 100); } },
  crew_done(e) { const r = crewEls[e.id]; if (!r) return; crewEnd(r, e.status, e); if (run) { const n = goingCrew().length; busy(n ? crewText() : $t('正在看结果…')); } },
  user(e) { unfinished = true; group = null; logEl.querySelector('.empty')?.remove(); look(); addUser(e); keep(); },
  thinking() { if (run && !live) busy($t('正在想…')); },
  delta(e) {
    if (run) busy($t('正在回答…'));
    if (!live) { live = { node: el('div', 'ai'), text: '', raf: 0 }; add(live.node); }
    live.text += e.text;
    const l = live; l.raf ||= requestAnimationFrame(() => { l.raf = 0; l.node.innerHTML = md(l.text); add(); });
  },
  assistant(e) { const n = live?.node || el('div', 'ai'); if (live) cancelAnimationFrame(live.raf); live = null; group = null; look(); n.innerHTML = md(e.text); n.title = $t(e.model || ''); add(n); },
  tool(e) {
    clearLive();
    const d = el('details', 'tool'), s = el('summary'), [name, what] = brief(e.name, e.args);
    s.append(name + ' ', el('code', '', what)); d.append(s); d.classList.add('going'); toolEls[e.id] = d; d.tool = e; addStep(d);
    d.doing = NAMES[e.name] ? $t`正在${NAMES[e.name]}${e.name === 'run_command' ? $t('命令') : what ? ' ' + what.slice(0, 60) : ''}…` : $t`正在用 ${e.name}…`;
    if (run) { run.steps++; busy(d.doing); }
  },
  kit() { if (run) busy($t('正在准备工具…')); },
  tool_done(e) { const d = toolEls[e.id]; if (!d) return; d.classList.remove('going'); d.classList.add('ok'); if (!e.ok) d.classList.replace('ok', 'bad'); d.append(el('pre', 'out', e.result || $t('（没有输出）')));
    if (!e.ok) { const why = String(e.result || '').replace(/^\s*\{\s*"error":\s*"|"\s*\}\s*$/g, '').split(/。先把这个原因|\n/)[0].slice(0, 220); if (why) d.firstChild.append(el('span', 'why', $tr(why))); }
    summarize(d.group); add(); if (run && !logEl.querySelector('.tool.going')) busy($t('正在想下一步…')); },
  approval(e) { if (document.querySelector('#term.max:not([hidden])')) toast($t('助手在等你确认，还原终端就能看到'));
    clearLive();
    const c = el('div', 'ask'), sid = e.sid || cur.id, k = e.detail.kind;
    for (const r of goingCrew()) if (r.sid === e.sid) { r.ask = e.id; stateIcon('waiting', r.dot); }
    if (e.who) c.append(el('div', 'note', $t`${e.who} 想做这一步`));
    c.append(el('b', '', k === 'command' ? $t('要执行这条命令吗？') : k === 'diff' ? $t`要改 ${e.detail.path} 吗？` : e.tool === 'fetch_url' ? $t('要打开这个网页吗？') : e.tool === 'read_file' ? $t('这个文件可能有密钥，要读取吗？') : $t`要使用 ${e.tool} 吗？`));
    c.append(k === 'diff' ? diffView(e.detail.diff) : el('pre', 'out', k === 'command' ? e.detail.command : e.detail.args.url || e.detail.args.path || JSON.stringify(e.detail.args, null, 2)));
    if (e.detail.guess) c.append(el('div', 'guess', $t('这个网址不是你给的，也不在搜索结果里，可能是助手猜的。看清楚域名再决定。')));
    if (e.detail.why) c.append(el('div', 'note', $tr(e.detail.why)));
    const files = e.detail.scripts || [], code = files.filter(x => !x.data);
    for (const x of files) { const d = el('details', 'script'); d.open = !x.data && code.length === 1; d.append(el('summary', '', (x.data ? $t('用到的临时数据 ') : $t('会运行的临时脚本 ')) + x.path), el('pre', 'out', x.content)); c.append(d); }
    const row = el('div', 'row'), why = el('input'); why.placeholder = $t('拒绝的话，可以写原因'); why.setAttribute('aria-label', $t('拒绝原因'));
    const btn = (t, choice, cls) => { const b = el('button', cls, t); b.onclick = guard(() => api('POST', `/sessions/${sid}/approvals/${e.id}`, { choice, reason: why.value })); return b; };
    row.append(btn($t('允许'), 'once', 'pri')); if (e.session_label) { const b = btn($tr(e.session_label), 'session'); if (e.tool === 'run_command') b.title = $t('只对一字不差的这条命令有效'); row.append(b); }
    if (e.all_label) { const b = btn($tr(e.all_label), 'all'); b.title = e.tool === 'run_command' ? $t('只限这个对话的文件夹，包括改和删；要联网、动别处或动 .git 的仍会问你') : $t('外面的网站都直接打开；本机和局域网地址仍会问你。只对这个对话有效'); row.append(b); }
    if (e.tool === 'write_file' && e.detail.new) { const t = btn($t('放到 .tmp'), 'scratch'); t.title = $t('只是临时用的文件，别放进我的文件夹'); row.append(t); }
    row.append(why, btn($t('拒绝'), 'deny')); c.append(row); askEls[e.id] = c; add(c);
  },
  approval_done(e) { askEls[e.id]?.remove(); delete askEls[e.id]; paintDownBtn(); for (const r of goingCrew()) if (r.ask === e.id) { r.ask = null; stateIcon('running', r.dot); } },
  change(e) {
    const c = el('div', 'chg'), r = el('div', 'row'), b = el('button', '', $t('撤销'));
    r.append(el('code', '', (e.new ? $t('新增 ') : '') + e.path), b); c.append(r, diffView(e.diff));
    b.onclick = guard(async () => { await api('POST', `/changes/${e.id}/revert`); toast($t('已撤销')); });
    c.seq = e.seq; c.change = e.id; chgEls[e.id] = c; $('#chglist').prepend(c); count(1);
  },
  reverted(e) { const c = chgEls[e.id]; if (!c) return; c.classList.add('rev'); c.querySelector('button').replaceWith(el('span', 'note', $t('已撤销'))); count(-1); },
  notice(e) { clearLive(); group = null; add(el('div', 'notice', $tr(e.text))); },
  error(e) { clearLive(); add(el('div', 'error', $t('出错了：') + $tr(e.text))); },
  done(e) {
    clearLive(); idle(); unfinished = false; window.files?.refresh(); if (!e.crew) for (const r of goingCrew()) crewEnd(r, 'stopped');
    if (e.status === 'stopped' && queue.length) { const i = $('#input'); if (!i.value.trim()) { i.value = queue.join('\n'); i.oninput(); } queue = []; paintQueue(); }      // 没发出去的放回输入框
    for (const d of logEl.querySelectorAll('.tool.going')) d.classList.remove('going');
    if (e.status) addEnd(e.status, { ok: e.crew ? $t('已回复') : $t('已结束'), stopped: $t('已停止'), error: $t('出错了，没做完') }[e.status] + ' · ' + facts(e.secs, e.steps) + (e.sent ? ` · ↑ ${short(e.sent)} ↓ ${short(e.got)}` : ''));
    const x = logEl.lastElementChild?.firstChild; if (e.status && e.sent && x) x.title = $t`这次回复用的 token：输入 ${e.sent.toLocaleString('en-US')}，输出 ${e.got.toLocaleString('en-US')}。每一步都要把前面的内容重新发一遍，所以步数越多越大`;
    keep();
  },
  usage(e) { showUsage(e); keep(); },
  reset() { if (cur) connect(); },      // 有人从某条消息重新来了：整个对话重新载入
  state(e) {
    showUsage(e.usage);
    state = e.state; const on = state !== 'idle'; document.body.classList.toggle('working', on);
    if (e.pending) for (const id in askEls) if (!e.pending.includes(id)) handlers.approval_done({ id });   // 上次退出时没处理的确认
    if (JSON.stringify(grants) !== JSON.stringify(e.grants || [])) { grants = e.grants || []; window.files?.chips(); }
    free = e.free !== false; queue = e.queue || []; paintQueue(); paintSend();
    if (on) {
      busy(state === 'waiting' ? $t('等你确认') : run && !run.node.classList.contains('wait') ? '' : [...logEl.querySelectorAll('.tool.going')].pop()?.doing || (goingCrew().length ? crewText() : $t('正在想…')), state === 'waiting');
      if (free && goingCrew().length) { busy(state === 'waiting' ? $t('等你确认') : crewText(), state === 'waiting'); run.started = Math.min(...goingCrew().map(r => r.at)); run.steps = 0; tick(); }
      if (e.started) { run.started = e.started; run.steps = e.steps; tick(); }
    } else {
      idle(); for (const r of goingCrew()) crewEnd(r, 'stopped');
      if (unfinished) { unfinished = false; for (const d of logEl.querySelectorAll('.tool.going')) d.classList.remove('going'); addEnd('error', $t('中途断开了，没做完。发「继续」可以接着做')); }
    }
    list();
  }
};
function count(n) { chgCount += n; $('#nchg').textContent = chgCount || ''; $('#showchanges').hidden = !chgCount; window.files?.drawTabs(); }

function reset() { follow = true; lastTop = lastH = 0;
  es?.close(); es = null; seq = 0; live = null; group = null; idle(); unfinished = false; toolEls = {}; crewEls = {}; crewBox = null; askEls = {}; chgEls = {}; chgCount = 0; showUsage(); state = 'idle'; document.body.classList.remove('working');
  logEl.replaceChildren(); $('#chglist').replaceChildren(); count(0); queue = []; free = true; grants = []; $('#send').hidden = false; $('#stop').hidden = true;
}
function heading() {
  const up = cur?.parent; $('#upbtn').hidden = !up || !!window.dash?.on(); $('#assistant').hidden = !!up; paintTeam();
  if (window.dash?.on()) return;
  $('#title').textContent = titled(cur?.title); const w = cur?.workspace || draftWs;
  $('#ws').textContent = tilde(w || ''); $('#ws').title = w + (cur || draftProject ? $t('\n点击浏览') : $t('\n点击更换'));
}
// 从访达打开文件时临时用它所在的文件夹
function visit(folder) { draft(); draftWs = folder; draftSetup.folders = []; heading(); window.files.setupChanged(); }
function draft(p) { window.voice?.moved(undefined);
  window.dash?.hide();
  // 项目里的新对话：沿用项目的文件夹、工具、助手和模型
  cur = null; draftSetup = { folders: p?.folders || [], tools: p?.tools || null, project: p?.id || null }; reset(); draftWs = p ? p.workspace : info.default_workspace; draftProject = p || null;      // 不在项目里的新对话总是从默认文件夹开始，不沿用上一个的
  history.replaceState(null, '', location.pathname); heading();
  const a = info.assistants.some(x => x.id === p?.assistant) ? p.assistant : info.default_assistant;
  $('#assistant').value = a; pickModel(a); if (p?.model && [...$('#model').options].some(o => o.value === p.model)) $('#model').value = p.model; window.files?.setupChanged();
  const e = el('div', 'empty'); e.append(hello(), el('h1', '', p ? $t`在「${p.name}」里做点什么？` : $t('想做点什么？')), el('p', 'note', $t('助手只能读写上方选的文件夹。改文件、跑命令之前会先问你。'))); logEl.append(e);
  list(); $('#input').focus();
}
async function setModel() {
  const id = $('#model').value; await api('PUT', '/last-model', { id }); info.default_model = id;
  if (cur) { cur = await api('PATCH', '/sessions/' + cur.id, { model: id }); if (state !== 'idle') toast($t('下一条消息起用新模型')); }
}
function pickModel(aid) { $('#model').value = info.assistants.find(a => a.id === aid)?.model || info.default_model; paintDown(); }
function openSession(s) {
  window.dash?.hide(); window.voice?.moved(s.id);
  reset(); cur = s; heading(); history.replaceState(null, '', '#' + s.id); $('#assistant').value = s.assistant; $('#model').value = s.model;
  const m = !$('#model').value && info.models.find(x => x.id === s.model);      // 这个对话用的模型没列在菜单里（缺密钥），也要如实显示
  if (m) { const o = el('option', '', m.name + $t('（缺密钥）')); o.value = m.id; $('#model').append(o); $('#model').value = m.id; }
  if (!$('#assistant').value) $('#assistant').value = info.default_assistant; if (!$('#model').value) $('#model').value = info.default_model; paintDown();
  window.files?.setupChanged(); connect();
}
function connect() {
  const s = cur; reset(); desk?.seen?.(s.id);
  es = new EventSource(`/api/sessions/${s.id}/events`);
  es.onmessage = m => { const e = JSON.parse(m.data); if (e.seq) { if (e.seq <= seq) return; seq = e.seq; } handlers[e.type]?.(e); window.voice?.event(e); };
}
const list = () => window.sidebar?.refresh();

const input = $('#input'), grow = () => { input.style.height = 'auto'; if (input.scrollHeight) input.style.height = input.scrollHeight + 'px'; };
let inputW = 0; new ResizeObserver(() => { if (input.clientWidth !== inputW) { inputW = input.clientWidth; grow(); } }).observe(input);      // 从看板切回来、拖动面板时宽度会变，要重算高度
input.oninput = () => { sessionStorage.input = input.value; grow(); paintSend(); };
// ---- 贴图片：粘贴、拖进来或从「＋」里选。发之前缩小到 1568 像素以内，文字看得清，也不浪费上下文 ----
let shots = []; const SHOTS = 6;
function thumb(src) { const b = el('button', 'shot'), i = el('img'); i.src = src; i.alt = $t('图片'); b.type = 'button'; b.title = $t('放大'); b.append(i); b.onclick = () => { const d = $('#bigshot'); d.firstChild.src = src; d.showModal(); }; return b; }
$('#bigshot').onclick = e => e.currentTarget.close();
function paintShots() {
  const box = $('#shots'); box.hidden = !shots.length;
  box.replaceChildren(...shots.map((u, i) => { const w = el('div', 'shotw'), x = el('button', 'x', '✕'); x.type = 'button'; x.title = $t('去掉这张'); x.setAttribute('aria-label', $t('去掉这张')); x.onclick = () => { shots.splice(i, 1); paintShots(); input.focus(); }; w.append(thumb(u), x); return w; })); paintSend();
}
const readShot = file => new Promise((ok, no) => {
  const r = new FileReader(), i = new Image(), bad = () => no(new Error($t('这张图片读不出来，换一张试试')));
  r.onerror = i.onerror = bad; r.onload = () => i.src = r.result;
  i.onload = () => {
    const k = Math.min(1, 1568 / Math.max(i.naturalWidth, i.naturalHeight)), c = el('canvas'); c.width = Math.max(1, Math.round(i.naturalWidth * k)); c.height = Math.max(1, Math.round(i.naturalHeight * k)); if (!i.naturalWidth) return bad();
    const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.imageSmoothingQuality = 'high'; g.drawImage(i, 0, 0, c.width, c.height);
    const png = c.toDataURL('image/png'); ok(png.length < 1_400_000 ? png : c.toDataURL('image/jpeg', .9));
  };
  r.readAsDataURL(file);
});
const addShots = guard(async files => {
  const pics = [...files].filter(f => f.type.startsWith('image/')); if (!pics.length) return;
  if (shots.length + pics.length > SHOTS) toast($t`一条消息最多 ${SHOTS} 张图片`);
  for (const f of pics.slice(0, SHOTS - shots.length)) { const u = await readShot(f); if (shots.length < SHOTS && !shots.includes(u)) shots.push(u); } paintShots(); input.focus();
});
input.addEventListener('paste', e => { const f = [...e.clipboardData.files]; if (f.some(x => x.type.startsWith('image/')) && !e.clipboardData.getData('text/plain').trim()) { e.preventDefault(); addShots(f); } });      // 从表格、网页里复制的文字常带一张图，以文字为准
{ const box = document.querySelector('.box'), has = e => [...e.dataTransfer?.items || []].some(x => x.kind === 'file' && x.type.startsWith('image/'));
  box.addEventListener('dragover', e => { if (has(e)) { e.preventDefault(); box.classList.add('dropping'); } }); box.addEventListener('dragleave', e => { if (!box.contains(e.relatedTarget)) box.classList.remove('dropping'); });
  box.addEventListener('drop', e => { box.classList.remove('dropping'); if (has(e)) { e.preventDefault(); addShots(e.dataTransfer.files); } }); }
$('#shotfile').onchange = e => { addShots(e.target.files); e.target.value = ''; };
async function sendText(text, voice = false, images = []) {
  follow = true; upAt = -1e9;
  if (!cur) openSession(await api('POST', '/sessions', { workspace: draftWs, assistant: $('#assistant').value, model: $('#model').value, ...draftSetup }));
  await api('POST', `/sessions/${cur.id}/messages`, { text, voice, images });
}
let sending = false;
const send = guard(async () => {
  const text = input.value.trim(), pics = [...shots]; if (!text && !pics.length || sending) return; sending = true;
  try { await sendText(text, false, pics); } finally { sending = false; }
  input.value = sessionStorage.input = ''; shots = shots.filter(x => !pics.includes(x)); paintShots(); grow();
});
input.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(); } };
$('#send').onclick = send; $('#stop').onclick = guard(() => api('POST', `/sessions/${cur.id}/stop`));
$('#upbtn').onclick = () => openKid(cur.parent);
for (const b of [$('#home'), $('#home2')]) { b.append(pface()); b.onclick = () => window.dash.show(); }
$('#new').onclick = () => draft(); $('#menu').onclick = () => document.body.classList.toggle('noside');
document.addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.code === 'KeyE') { e.preventDefault(); $('#showpanel').click(); } if ((e.metaKey || (e.ctrlKey && !/Mac/.test(navigator.platform))) && e.key === 'n') { e.preventDefault(); draft(); } });
$('#showchanges').onclick = () => window.files.show('changes');
$('#model').onchange = guard(async () => { paintDown(); await setModel(); });
$('#assistant').onchange = guard(async () => { pickModel($('#assistant').value); if (cur) cur = await api('PATCH', '/sessions/' + cur.id, { assistant: $('#assistant').value, model: $('#model').value, tools: null }); else draftSetup.tools = null; window.files.setupChanged(); paintTeam(); });

const setWs = w => { draftWs = w; draftSetup.folders = draftSetup.folders.filter(f => f.path !== w); heading(); window.files.setupChanged(); };
// 选文件夹。用自己的窗口，不直接弹系统的：系统那个是另一个程序，偶尔会卡住，整个 PDA 跟着没反应
const pickFolder = title => new Promise(done => {
  const d = $('#pick'), v = $('#pickv'), box = $('#picklist'), msg = $('#pickmsg'); let out = null, n = 0, at = '';
  const say = (t, bad) => { msg.className = 'msg' + (bad ? ' bad' : ''); msg.textContent = t; };
  const row = (name, path, cls) => { const b = el('button', 'pdir ' + (cls || ''), name); b.type = 'button'; b.title = path; b.onclick = () => go(path); return b; };
  async function go(path) {
    const me = ++n, before = v.value; say('');
    try {
      const r = await api('GET', '/dirs?path=' + encodeURIComponent(path)); if (me !== n || !d.open) return null; at = r.path; if (v.value === before) v.value = r.path;      // 等结果时又在填别的，就不要盖掉
     
      box.replaceChildren(...(r.parent ? [row($t('上一级'), r.parent, 'up')] : []), ...r.dirs.map(x => row(x, (r.path === '/' ? '' : r.path) + '/' + x))); if (!r.dirs.length) box.append(el('p', 'note', $t('里面没有文件夹'))); box.scrollTop = 0;
      $('#pickquick').replaceChildren(...[[r.home, $t('个人文件夹')], ...r.recent.filter(p => p !== r.home).map(p => [p, p.split('/').pop()])].map(([p, t]) => { const b = row(t, p, 'chip'); b.classList.toggle('on', p === r.path); return b; })); return true;
    } catch (e) { if (me !== n) return null; say(e.message, true); return false; }      // null：已经去别处了
  }
  $('#pickt').textContent = title; v.value = cur?.workspace || draftWs; box.replaceChildren(); $('#pickquick').replaceChildren(); $('#picksys').hidden = !desk;
  const ok = async () => { if (v.value.trim() !== at && !await go(v.value)) return; out = at; d.close(); };
  d.querySelector('form').onsubmit = e => { e.preventDefault(); go(v.value); };      // 路径里按回车：去那里看看
  $('#pickok').onclick = ok; $('#pickno').onclick = () => d.close(); d.onclose = () => { n++; done(out); };
  $('#picknew').onclick = () => window.sidebar.ask($t('新文件夹的名字'), '', async name => { try { await go((await api('POST', '/dirs', { path: at, name })).path); } catch (e) { say(e.message, true); } });
  $('#picksys').onclick = async () => { say($t('在等系统的窗口…')); const p = await desk.pickFolder(at).catch(e => { say(e.message, true); }); if (p) go(p); else if (p === null) say(''); };
  d.showModal(); v.focus(); go(v.value).then(x => { if (x === false) go(''); });
});
$('#ws').onclick = guard(async () => { if (cur || draftProject) return window.files.show('files'); const p = await pickFolder($t('用哪个文件夹？')); if (p) setWs(p); });

// 给 files.js 用：当前对话（或还没发出的新对话）的文件夹和工具
window.pda = {
  stateIcon, teamId: () => (cur ? cur.assistant : $('#assistant').value).split('/')[0].slice(4),
  el, api, guard, toast, md, tilde, titled, desk, pickFolder, changeCount: () => chgCount, loadInfo,
  setup: () => { const s = cur || { workspace: draftWs || info?.default_workspace || '/', ...draftSetup }; return { workspace: s.workspace, folders: s.folders, tools: s.tools, all: info.tools, defaults: info.assistants.find(a => a.id === $('#assistant').value)?.tools || [] }; },
  // 下拉框：第一项是「跟随默认」
  options(sel, xs, none, value) { sel.replaceChildren(...[{ id: '', name: none }, ...xs].map(x => { const o = el('option', '', x.name); o.value = x.id; return o; })); sel.value = value || ''; if (sel.selectedIndex < 0) sel.value = ''; },
  modelOptions(sel, none, value) { const o = el('option', '', none); o.value = ''; sel.replaceChildren(o, ...[...$('#model').children].map(n => { const c = n.cloneNode(true); if (c.dataset.src) c.label = c.dataset.label; for (const o of c.matches('option') ? [c] : c.children) { o.disabled = false; o.textContent = o.dataset.label ?? o.textContent; } return c; })); if (value && ![...sel.options].some(x => x.value === value)) { const e = el('option', '', value.split('::').pop()); e.value = value; sel.append(e); } sel.value = value || ''; },
  useAssistant(id) { if (cur || window.dash?.on()) draft(); $('#assistant').value = id; $('#assistant').onchange(); },
  doing(t) { const i = t.indexOf(' '), n = t.slice(0, i); return (NAMES[n] || n) + ' ' + t.slice(i + 1); },
  grants: () => cur ? grants : [],
  sendText, state: () => state, open: openSession, draft, visit, heading, current: () => cur, draftProject: () => draftProject, info: () => info,
  renamed(s) { if (cur?.id === s.id) { cur = { ...cur, title: s.title, project: s.project }; heading(); } },
  async saveSetup(p) {
    if (cur) { cur = await api('PATCH', '/sessions/' + cur.id, p); if (state !== 'idle') toast($t('下一条消息起生效')); } else Object.assign(draftSetup, p);
    window.files.setupChanged();
    keep();
  },
};

// 连不上的模型服务在菜单里变灰，恢复后自动变回来
let down = {}, checking = false;
function paintDown() {
  const s = $('#model'), why = id => down[id.split('::')[0]];
  for (const o of s.options) { const bad = why(o.value), solo = o.parentNode === s; o.dataset.label ??= o.textContent; o.disabled = !!bad; const t = o.dataset.label + (bad && solo ? $t('（连不上）') : ''); if (o.textContent !== t) o.textContent = t; }
  for (const g of s.querySelectorAll('optgroup')) { const t = g.dataset.label + (down[g.dataset.src] ? $t('（连不上）') : ''); if (g.label !== t) g.label = t; }
  const bad = why(s.value || ''); s.classList.toggle('off', !!bad); s.title = bad ? $t`这个模型现在用不了。${bad}` : '';
}
async function checkDown() {
  if (checking || document.hidden) return; checking = true;
  try { down = await api('GET', '/unreachable'); paintDown(); } catch { /* 引擎正在重启，下次再查 */ } finally { checking = false; }
}
setInterval(checkDown, 20000); addEventListener('focus', checkDown); $('#model').addEventListener('focus', checkDown);
async function loadInfo() {
  info = await api('GET', '/info');
  const fill = (s, xs, label) => { const v = s.value; s.replaceChildren(...xs.map(x => { const o = el('option', '', label(x)); o.value = x.id; return o; })); if (xs.some(x => x.id === v)) s.value = v; };
  fill($('#assistant'), info.assistants, a => a.name);
  const orgs = [...$('#assistant').options].filter(o => o.value.startsWith('org:')); if (orgs.length) { const g = el('optgroup'), v = $('#assistant').value; g.label = $t('团队'); g.append(...orgs); $('#assistant').append(g); $('#assistant').value = v; }
  const s = $('#model'), v = s.value, opt = (m, t) => { const o = el('option', '', t + (m.ready ? '' : $t('（缺密钥）'))); o.value = m.id; return o; };
  s.replaceChildren(...info.sources.map(src => {
    const ms = info.models.filter(m => m.source === src.id && (m.ready || m.id === cur?.model || m.id === info.default_model));   // 没填密钥的用不了，不列出来
    if (!ms.length) return null;
    if (ms.length === 1) return opt(ms[0], src.name);
    const g = el('optgroup'); g.label = g.dataset.label = src.name; g.dataset.src = src.id; g.append(...ms.map(m => { const n = m.model || m.name, o = opt(m, n.split('/').pop()); o.title = n; return o; }).filter(Boolean)); return g;
  }).filter(Boolean));
  // 正在用的模型即使没勾选，也要留在菜单里
  for (const id of [cur?.model, info.default_model]) if (id && ![...s.options].some(o => o.value === id) && id.includes('::') && info.sources.some(x => x.id === id.split('::')[0])) s.append(opt({ id, ready: true }, id.split('::')[1].split('/').pop()));
  if ([...s.options].some(o => o.value === v)) s.value = v;
  paintDown(); checkDown();
}
guard(async () => {
  if (document.readyState !== 'complete') await new Promise(r => addEventListener('load', r, { once: true }));      // 等其他脚本都就位，不然数据先到时会用到还没有的东西
  await loadInfo();
  const id = location.hash.slice(1), old = id && id !== 'dash' && await api('GET', '/sessions/' + encodeURIComponent(id)).catch(() => null);   // 重启后回到原来的对话
  if (old) { openSession(old); list(); } else {
    const fresh = !id && !sessionStorage.started && (await api('GET', '/panels').catch(() => ({}))); draft();      // 刚打开应用：有面板就先看看板。界面刷新、引擎重启不算
    if (id === 'dash' || (Array.isArray(fresh) ? fresh : fresh?.panels || []).length) window.dash.show();
  }
  sessionStorage.started = '1';
  if (!window.dash?.on()) window.restoreFocus?.();
  input.value = sessionStorage.input || ''; grow(); setInterval(list, 10000);
  if (info.config_error) window.settings.open('config');
  desk?.onOpenSession?.(guard(async id => { window.unmaxTerm?.(); if (cur?.id === id && !window.dash?.on()) return; const s = (await api('GET', '/sessions')).find(x => x.id === id); if (s) { openSession(s); list(); } }));
  desk?.onOpenFile?.(guard(f => { window.unmaxTerm?.(); return window.files.arrive(f.path, f.dir); }));
  await api('POST', '/detect-local'); await loadInfo(); })();
