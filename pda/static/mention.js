// 输入框里的 @：列出右侧面板那些文件夹里的文件，边打边筛，全程可用键盘。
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
    const m = /(?:^|[^A-Za-z0-9._@-])@([^\s@`]*)$/.exec(input.value.slice(0, input.selectionStart));
    return m && { start: input.selectionStart - m[1].length - 1, q: m[1] };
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
  async function update() {
    const f = find(); if (!f) { dismissed = null; return close(); }
    if (dismissed === f.start) return;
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
    box.replaceChildren(...items.map((x, i) => {
      const o = el('div', 'opt'), cut = x.text.replace(/\/$/, '').lastIndexOf('/') + 1, hit = new Set(x.hit), mark = (s, off) => { const n = el('span'); [...s].length && s.split('').forEach((c, k) => n.append(hit.has(off + k) ? el('mark', '', c) : c)); return n; };
      const name = mark(x.text.slice(cut), cut), dir = mark(x.text.slice(0, cut), 0); name.className = 'fl'; dir.className = 'where';
      o.id = 'opt' + i; o.setAttribute('role', 'option'); o.title = x.text; o.append(name, dir);
      o.onpointerdown = e => { e.preventDefault(); choose(i); }; o.onpointermove = () => { if (at !== i) { at = i; paint(false); } }; return o;
    }), el('div', 'note hint', items.length ? $t`↑↓ 选择　回车插入　Tab 进入文件夹　Esc 关闭${total > items.length ? $t`　共 ${total} 个，继续打字缩小范围` : ''}` : $t('没有匹配的文件')));
    box.hidden = false; input.setAttribute('aria-expanded', 'true'); paint(true);
  }
  function paint(scroll) {
    [...box.querySelectorAll('.opt')].forEach((o, i) => { o.classList.toggle('on', i === at); o.setAttribute('aria-selected', i === at); if (i === at && scroll) o.scrollIntoView({ block: 'nearest' }); });
    if (items.length) input.setAttribute('aria-activedescendant', 'opt' + at); else input.removeAttribute('aria-activedescendant');
  }
  function close() { turn++; box.hidden = true; items = []; token = null; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); }
  function replace(text) { const s = token.start; input.setRangeText(text, s, input.selectionStart, 'end'); close(); input.dispatchEvent(new Event('input')); }
  function choose(i) { const x = items[i]; if (x) replace(window.files.ref(x.root.path, x.path)); }

  input.addEventListener('keydown', e => {
    if (box.hidden || e.isComposing || e.keyCode === 229) return;
    const x = items[at];
    if (e.key === 'Escape') { dismissed = token.start; close(); }
    else if (!x) return;
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { at = (at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length; paint(true); }
    else if (e.key === 'Enter' && !e.shiftKey) choose(at);
    else if (e.key === 'Tab' && !e.shiftKey) { if (x.path.endsWith('/') && !/\s/.test(x.text)) replace('@' + x.text); else choose(at); }
    else return;
    e.preventDefault(); e.stopImmediatePropagation();
  }, true);
  input.addEventListener('input', update);
  input.addEventListener('keyup', e => { if (/^(Arrow(Left|Right)|Home|End)$/.test(e.key)) update(); });
  input.addEventListener('click', update);
  input.addEventListener('blur', close);
  input.addEventListener('focus', warm);
  window.mention = { stale() { for (const c of cache.values()) c.t = 0; warm(); } };
})();
