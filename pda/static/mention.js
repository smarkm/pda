// 输入框里的 @ 和 /：@ 列出右侧面板那些文件夹里的文件，/ 列出技能和外接的工具。边打边筛，全程可用键盘。
(() => {
  const { el, api, setup } = window.pda, input = document.querySelector('#input'), box = document.querySelector('#mention');
  const SHOW = 40, FRESH = 15000;
  const cache = new Map(); let items = [], at = 0, token = null, dismissed = null, turn = 0;

  const base = p => p.split('/').filter(Boolean).pop() || '/';
  function index(root) {
    // 有旧的先用旧的，过期了在后台更新，打字时不用等
    const c = cache.get(root); if (c && Date.now() - c.t < FRESH) return c.p;
    const p = api('GET', '/fs/index?' + new URLSearchParams({ root })).then(d => d.paths, () => []);
    if (!c) { cache.set(root, { t: Date.now(), p }); return p; }
    c.t = Date.now(); p.then(v => { c.p = Promise.resolve(v); }); return c.p;
  }
  const warm = () => { const s = setup(); for (const f of [{ path: s.workspace }, ...s.folders]) index(f.path); };
  // 光标前的 @词。前面紧挨着英文或数字的不算，免得打邮箱时弹出来
  function find() {
    if (input.selectionStart !== input.selectionEnd) return null;
    const before = input.value.slice(0, input.selectionStart), s = /(?:^|\s)\/([^\s\/`]*)$/.exec(before), m = s || /(?:^|[^A-Za-z0-9._@-])@([^\s@`]*)$/.exec(before);
    return m && { start: input.selectionStart - m[1].length - 1, q: m[1], slash: !!s };
  }
  // 分数越小越靠前：文件名开头 → 文件名包含 → 路径包含 → 依次出现的字母（如 mpy → main.py）
  function match(text, q) {
    const t = text.toLowerCase(), cut = t.replace(/\/$/, '').lastIndexOf('/') + 1, name = t.slice(cut), run = i => Array.from(q, (_, k) => i + k);
    let i = name.indexOf(q); if (i >= 0) return { score: (i ? /[^a-z0-9]/.test(name[i - 1]) ? 1 : 2 : 0) * 1000 + t.length, hit: run(cut + i) };
    i = t.indexOf(q); if (i >= 0) return { score: 3000 + t.length, hit: run(i) };
    for (const [from, s] of [[cut, 4000], [0, 6000]]) {
      const hit = []; let j = from; for (const c of q) { j = t.indexOf(c, j); if (j < 0) break; hit.push(j++); }
      if (hit.length === q.length) return { score: s + (hit.at(-1) - hit[0]) * 10 + t.length, hit };
    }
    return null;
  }
  // 能点名用的：开着的技能、工具服务、自己写的工具
  let skills = null, got = 0;
  function callable() {
    if (skills && Date.now() - got < FRESH) return skills;
    got = Date.now(); const tag = { skills: $t('技能'), mcp: $t('工具服务'), custom: $t('自己写的') };
    const p = api('GET', '/abilities').then(d => d.groups.filter(g => tag[g.id]).flatMap(g => g.items.filter(x => x.on).map(x => ({ name: x.name, tag: tag[g.id], what: g.id === 'mcp' ? '' : x.what || '' }))), () => []);
    if (!skills) return skills = p; p.then(() => { skills = p; }); return skills;
  }
  const near = (t, q) => { const m = match(t, q); return m && m.score < 4000 ? m : null; };      // 不用缩写匹配：写路径时容易误中
  async function slash(f) {
    const id = ++turn, all = await callable(); if (id !== turn || document.activeElement !== input) return;
    const now = find(); if (!now || now.start !== f.start) return close();
    const q = f.q.toLowerCase(), out = !q ? all.map(x => ({ ...x })) : all.map(x => ({ ...x, ...(near(x.name, q) || (x.what.toLowerCase().includes(q) ? { score: 9000, hit: [] } : {})) })).filter(x => x.hit).sort((a, b) => a.score - b.score);
    if (q && !out.length) return close();      // 多半是在写路径，不打扰
    token = f; items = out.slice(0, SHOW); at = 0; draw(out.length);
  }
  async function update() {
    const f = find(); if (!f) { dismissed = null; return close(); }
    if (dismissed === f.start) return;
    if (f.slash) return slash(f);
    const id = ++turn, s = setup(), roots = [{ path: s.workspace, main: true }, ...s.folders], q = f.q.toLowerCase();
    const lists = await Promise.all(roots.map(r => index(r.path)));
    if (id !== turn || document.activeElement !== input) return;
    const now = find(); if (!now || now.start !== f.start) return close();
    const opened = new Set(window.files.opened());
    let out = roots.flatMap((r, i) => lists[i].map(p => ({ root: r, path: p, text: (r.main ? '' : base(r.path) + '/') + p, key: r.path + '\0' + p })));
    if (q) out = out.map(x => ({ ...x, ...match(x.text, q) })).filter(x => x.hit).sort((a, b) => a.score - b.score);
    else out = [...out.filter(x => opened.has(x.key)), ...out.filter(x => !opened.has(x.key))];
    token = f; items = out.slice(0, SHOW); at = 0; draw(out.length);
  }
  function draw(total) {
    const sl = token.slash; box.setAttribute('aria-label', sl ? $t('技能和工具') : $t('引用文件'));
    box.replaceChildren(...items.map((x, i) => {
      if (sl) x.text = x.name;
      const o = el('div', 'opt'), cut = x.text.replace(/\/$/, '').lastIndexOf('/') + 1, hit = new Set(x.hit), mark = (s, off) => { const n = el('span'); [...s].length && s.split('').forEach((c, k) => n.append(hit.has(off + k) ? el('mark', '', c) : c)); return n; };
      const name = mark(x.text.slice(cut), cut), dir = mark(x.text.slice(0, cut), 0); name.className = 'fl'; dir.className = 'where'; if (sl) { dir.className = 'where what'; dir.textContent = x.what; name.prepend('/'); }
      o.id = 'opt' + i; o.setAttribute('role', 'option'); o.title = sl ? x.what || x.name : x.text; o.append(name, dir); if (sl) o.append(el('span', 'where tag', x.tag));
      o.onpointerdown = e => { e.preventDefault(); choose(i); }; o.onpointermove = () => { if (at !== i) { at = i; paint(false); } }; return o;
    }), el('div', 'note hint', sl ? (items.length ? $t('↑↓ 选择　回车插入　Esc 关闭') : $t('还没有技能或外接的工具，到「设置 → 能力」里添加')) : items.length ? $t`↑↓ 选择　回车插入　Tab 进入文件夹　Esc 关闭${total > items.length ? $t`　共 ${total} 个，继续打字缩小范围` : ''}` : $t('没有匹配的文件')));
    box.hidden = false; input.setAttribute('aria-expanded', 'true'); paint(true);
  }
  function paint(scroll) {
    [...box.querySelectorAll('.opt')].forEach((o, i) => { o.classList.toggle('on', i === at); o.setAttribute('aria-selected', i === at); if (i === at && scroll) o.scrollIntoView({ block: 'nearest' }); });
    if (items.length) input.setAttribute('aria-activedescendant', 'opt' + at); else input.removeAttribute('aria-activedescendant');
  }
  function close() { turn++; box.hidden = true; items = []; token = null; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); }
  function replace(text) { const s = token.start; input.setRangeText(text, s, input.selectionStart, 'end'); close(); input.dispatchEvent(new Event('input')); }
  function choose(i) { const x = items[i]; if (x && token.slash) replace('/' + x.name + ' '); else if (x) replace(window.files.ref(x.root.path, x.path)); }

  input.addEventListener('keydown', e => {
    if (box.hidden || e.isComposing || e.keyCode === 229) return;
    const x = items[at];
    if (e.key === 'Escape') { dismissed = token.start; close(); }
    else if (!x) return;
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { at = (at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length; paint(true); }
    else if (e.key === 'Enter' && !e.shiftKey) choose(at);
    else if (e.key === 'Tab' && !e.shiftKey) { if (!token.slash && x.path.endsWith('/') && !/\s/.test(x.text)) replace('@' + x.text); else choose(at); }
    else return;
    e.preventDefault(); e.stopImmediatePropagation();
  }, true);
  input.addEventListener('input', update);
  input.addEventListener('keyup', e => { if (/^(Arrow(Left|Right)|Home|End)$/.test(e.key)) update(); });
  input.addEventListener('click', update);
  input.addEventListener('blur', close);
  input.addEventListener('focus', warm);
  window.mention = { stale() { got = 0; for (const c of cache.values()) c.t = 0; warm(); } };
})();
