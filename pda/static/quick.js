// ⌘P：搜对话，快速打开。标题和聊天内容一起搜；没输入时列出最近的。全程可用键盘。
(() => {
  const { el, api, guard, titled, tilde } = window.pda, $ = s => document.querySelector(s), dlg = $('#quick'), q = $('#quickq'), box = $('#quicklist'), mac = /Mac/.test(navigator.platform);
  let items = [], at = 0, turn = 0, timer, ready = Promise.resolve(), asked = null;
  const words = () => q.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  function when(t) {
    const d = new Date(t * 1000), now = new Date(), days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5), two = n => String(n).padStart(2, '0');
    return days <= 0 ? `${two(d.getHours())}:${two(d.getMinutes())}` : days === 1 ? $t('昨天') : (d.getFullYear() === now.getFullYear() ? '' : d.getFullYear() + '-') + `${two(d.getMonth() + 1)}-${two(d.getDate())}`;
  }
  function marked(cls, text, ws) {
    const n = el('span', cls), low = text.toLowerCase(); if (low.length !== text.length) { n.textContent = text; return n; }
    for (let i = 0; i < text.length;) {
      let p = -1, len = 0; for (const w of ws) { const k = low.indexOf(w, i); if (k >= 0 && (p < 0 || k < p || (k === p && w.length > len))) { p = k; len = w.length; } }
      if (p < 0) { n.append(text.slice(i)); break; } n.append(text.slice(i, p), el('mark', '', text.slice(p, p + len))); i = p + len;
    }
    return n;
  }
  function choose(i) {
    at = i; box.querySelectorAll('.qi').forEach((r, k) => r.setAttribute('aria-selected', k === at)); const r = box.children[at];
    if (r?.id) { q.setAttribute('aria-activedescendant', r.id); r.scrollIntoView({ block: 'nearest' }); } else q.removeAttribute('aria-activedescendant');
  }
  function draw(ws) {
    box.replaceChildren(...items.map((s, i) => {
      const r = el('div', 'qi'), top = el('div', 'qt'); r.id = 'qi' + i; r.setAttribute('role', 'option');
      top.append(marked('qn', titled(s.title), ws), el('span', 'note', s.project_name || tilde(s.workspace).split('/').pop()), el('span', 'note qw', when(s.updated))); r.append(top); if (s.text) r.append(marked('note qx', s.text, ws));
      r.onmousemove = () => { if (at !== i) choose(i); }; r.onclick = () => go(i); return r;
    }));
    if (!items.length) box.append(el('p', 'note', ws.length ? $t('没有找到') : $t('还没有对话'))); choose(0);
  }
  // 连着打字时，只认最后一次的结果
  async function search() {
    clearTimeout(timer); const id = ++turn, text = q.value.trim(); asked = text;
    const got = await api('GET', '/find?' + new URLSearchParams({ q: text })); if (id !== turn || !dlg.open) return; items = got; draw(words());
  }
  const run = () => { ready = guard(search)(); };
  const go = guard(async i => {
    if (q.value.trim() !== asked) run(); await ready; const s = items[i]; if (!s || !dlg.open) return; const w = s.text && s.word;
    dlg.close(); window.unmaxTerm?.(); window.dash?.hide();
    if (window.pda.current()?.id !== s.id) { window.pda.open(await api('GET', '/sessions/' + s.id)); window.sidebar?.refresh(); }
    if (w) window.findWord(w); else $('#input').focus();
  });
  q.addEventListener('input', e => { if (!e.isComposing) { clearTimeout(timer); timer = setTimeout(run, 120); } }); q.addEventListener('compositionend', run);
  q.addEventListener('keydown', e => {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (items.length) choose((at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length); } else if (e.key === 'Enter') { e.preventDefault(); go(at); }
  });
  dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
  document.addEventListener('keydown', e => {
    if (!(mac ? e.metaKey && !e.ctrlKey : e.ctrlKey) || e.altKey || e.shiftKey || e.code !== 'KeyP' || (!mac && e.target.closest?.('.xterm'))) return;      // 其他系统的终端里 Ctrl+P 是上一条命令
    e.preventDefault(); if (dlg.open) return dlg.close(); if (document.querySelector('dialog[open]')) return;
    q.value = ''; items = []; box.replaceChildren(); dlg.showModal(); q.focus(); run();
  });
})();
