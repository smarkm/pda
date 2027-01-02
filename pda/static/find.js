// ⌘F：在当前对话里查找。用浏览器的高亮接口，不改动对话内容。
(() => {
  const $ = s => document.querySelector(s), bar = $('#find'), q = $('#findq'), count = $('#findn'), log = $('#log'), chat = $('#chat'), mac = /Mac/.test(navigator.platform), MAX = 2000;
  const BLOCK = 'p,li,td,th,h1,h2,h3,h4,h5,h6,pre,summary,.user,.notice,.err,div', SKIP = '.uacts,.link,.shead,.run,button,textarea,input';
  let hits = [], at = -1, timer, watch, want = false;      // want：对话刚打开，内容到了再跳过去
  // 按段落拼起来再找，这样跨越加粗、链接的词也能找到
  function search(word) {
    const need = word.toLowerCase(), out = [], blocks = new Map(), tw = document.createTreeWalker(log, NodeFilter.SHOW_TEXT, n => n.data && !n.parentElement.closest(SKIP) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP);
    if (!need) return out;
    for (let n; (n = tw.nextNode());) { const b = n.parentElement.closest(BLOCK); blocks.has(b) ? blocks.get(b).push(n) : blocks.set(b, [n]); }
    for (const nodes of blocks.values()) {
      const raw = nodes.map(n => n.data).join(''), low = raw.toLowerCase(), text = low.length === raw.length ? low : raw;
      let k = 0, base = 0;      // 第几个文字节点，和它在整段里的起点
      const put = (r, pos, end) => { while (pos > base + nodes[k].length || (!end && pos === base + nodes[k].length)) base += nodes[k++].length; r[end ? 'setEnd' : 'setStart'](nodes[k], pos - base); };
      for (let i = text.indexOf(need); i >= 0; i = text.indexOf(need, i + need.length)) { const r = document.createRange(); put(r, i, false); put(r, i + need.length, true); out.push(r); if (out.length >= MAX) return out; }
    }
    return out.sort((a, b) => a.compareBoundaryPoints(Range.START_TO_START, b));
  }
  function paint() {
    CSS.highlights.set('find', new Highlight(...hits)); if (hits[at]) { const h = new Highlight(hits[at]); h.priority = 1; CSS.highlights.set('find-on', h); } else CSS.highlights.delete('find-on');
    count.textContent = !q.value ? '' : !hits.length ? $t('没有找到') : `${at + 1} / ${hits.length}${hits.length >= MAX ? '+' : ''}`; $('#findprev').disabled = $('#findnext').disabled = !hits.length;
  }
  function reveal(r) {
    const from = r.startContainer.parentElement;
    for (let e = from; e && e !== log; e = e.parentElement) { if (e.matches('details:not([open])') && !from.closest('summary')) e.open = true; if (e.matches('.slist[hidden]')) e.parentElement.querySelector('.shead').click(); }      // 展开折叠的步骤
    for (let e = from; e && e !== chat.parentElement; e = e.parentElement) {
      if (e.scrollHeight <= e.clientHeight + 1 || !/auto|scroll/.test(getComputedStyle(e).overflowY)) continue;
      const a = r.getBoundingClientRect(), b = e.getBoundingClientRect(), top = e === chat ? 60 : 8; if (a.top < b.top + top || a.bottom > b.bottom - 20) e.scrollTop += a.top - b.top - e.clientHeight / 2;
    }
  }
  const go = step => { if (!hits.length) return; at = (at + step + hits.length) % hits.length; reveal(hits[at]); paint(); };
  function run(jump) {
    if (jump) want = false;
    if (want && !jump) { hits = search(q.value); if (!hits.length) return paint(); want = false; at = hits.length - 1; reveal(hits[at]); return paint(); }
    hits = search(q.value); if (jump) { const top = chat.getBoundingClientRect().top; at = hits.findIndex(r => { const b = r.getBoundingClientRect(); return b.height && b.top >= top; }); if (at < 0) at = hits.length ? 0 : -1; if (at >= 0) reveal(hits[at]); }
    else at = Math.min(Math.max(at, hits.length ? 0 : -1), hits.length - 1); paint();
  }
  function open() {
    const s = getSelection(), picked = s.rangeCount && log.contains(s.anchorNode) ? s.toString().trim() : ''; if (picked && !picked.includes('\n') && picked.length < 80) q.value = picked;
    bar.hidden = false; q.focus(); q.select(); want = false; run(true);
    watching();
  }
  function watching() {
    clearTimeout(timer); watch ||= new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(() => run(false), 250); }); watch.observe(log, { childList: true, subtree: true, characterData: true });      // 正在回答时跟着更新
  }
  // 从 ⌘P 打开对话时：跳到最近一次提到这个词的地方
  window.findWord = w => { q.value = w; bar.hidden = false; q.focus(); want = true; watching(); timer = setTimeout(() => run(false), 250); };
  function close() { bar.hidden = true; want = false; watch?.disconnect(); clearTimeout(timer); hits = []; at = -1; CSS.highlights.delete('find'); CSS.highlights.delete('find-on'); $('#input').focus(); }
  q.addEventListener('input', e => { if (!e.isComposing) run(true); }); q.addEventListener('compositionend', () => run(true));
  bar.addEventListener('keydown', e => { if (e.isComposing || e.keyCode === 229) return; if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } else if (e.key === 'Enter' && e.target === q) { e.preventDefault(); go(e.shiftKey ? -1 : 1); } });
  $('#findprev').onclick = () => go(-1); $('#findnext').onclick = () => go(1); $('#findclose').onclick = close;
  document.addEventListener('keydown', e => {
    if (!(mac ? e.metaKey && !e.ctrlKey : e.ctrlKey) || e.altKey || document.querySelector('dialog[open]') || window.dash?.on()) return;
    if (e.code === 'KeyF' && !e.shiftKey && (mac || !e.target.closest?.('.xterm'))) { e.preventDefault(); open(); }
    else if (e.code === 'KeyG' && !bar.hidden) { e.preventDefault(); go(e.shiftKey ? -1 : 1); }
  });
})();
