// 界面语言。代码里直接写中文原文：$t('保存')、$t`还有 ${n} 个`，译文在 lang/<语言>.json 里按原文查；查不到就显示中文。
// 引擎发来的文字用 $tr(文字)，会按「连不上 {0}」这样的句式去配。译文里 {0|file|files} 按第 0 个数选单复数。
(root => {
  function make(dict) {
    const has = Object.keys(dict).length > 0, put = (s, v) => s.replace(/\{(\d+)(?:\|([^|}]*)\|([^}]*))?\}/g, (_, i, one, many) => one === undefined ? v[i] : +v[i] === 1 ? one : many);
    function $t(s, ...v) {
      if (typeof s === 'string') return dict[s] ?? s;
      const key = s.length === 1 ? s[0] : s.reduce((a, x, i) => a + `{${i - 1}}` + x), to = dict[key];
      return to === undefined ? s.reduce((a, x, i) => a + v[i - 1] + x) : put(to, v);
    }
    // 引擎的一段话常由几个固定句式接起来（「连不上 甲（超时）。先看…」），所以先整段配，再从头一截一截地配
    let forms;
    const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), han = s => (s.match(/[\u4e00-\u9fff]/g) || []).length, bare = k => k.replace(/\{\d+\}/g, '').length;
    function $tr(s, deep = 0) {
      if (!has || typeof s !== 'string' || deep > 8 || !/[\u4e00-\u9fff（），。]/.test(s)) return s;
      if (dict[s] !== undefined) return dict[s];
      const big = /^([\d.]+) 万$/.exec(s); if (big && dict['{0} 万']) return put(dict['{0} 万'], [+(big[1] * 10).toFixed(1)]);
      const lead = /^[\s　]+/.exec(s)?.[0]; if (lead) return lead + $tr(s.slice(lead.length), deep);
      // 只用字够多的句式，免得把别的话认错
      forms ??= Object.keys(dict).filter(k => /\{\d+\}/.test(k) ? han(k) > 1 || /^[\u4e00-\u9fff]/.test(k) : k.length > 3 && han(k) > 2).sort((a, b) => bare(b) - bare(a)).map(k => {
        const order = [], body = k.trimStart().split(/(\{\d+\})/).map(p => { const m = /^\{(\d+)\}$/.exec(p); if (m) { order.push(+m[1]); return '([\\s\\S]*?)'; } return esc(p); }).join('');
        return { k, order, all: new RegExp('^' + body + '$'), head: han(k) > 2 && !/^\{|\}$/.test(k) && new RegExp('^' + body) };
      });
      const fill = (f, m) => { const v = []; f.order.forEach((n, i) => { v[n] = $tr(m[i + 1], deep + 1); }); return put(dict[f.k].trimStart(), v); };
      for (const f of forms) { const m = f.order.length && f.all.exec(s); if (m && !(f.head && m.slice(1).some(x => x.includes('。')))) return fill(f, m); }
            for (const f of forms) { const m = f.head && f.head.exec(s); if (m) return fill(f, m) + $tr(s.slice(m[0].length), deep + 1); }
      for (const by of [/(\n+)/, /(?<=[。；])/]) { const p = s.split(by); if (p.length > 1) return p.map(x => $tr(x, deep + 1)).join(''); }
      return s;
    }
    return { $t, $tr };
  }
  if (typeof module !== 'undefined') { module.exports = make; return; }
  Object.assign(root, make(root.DICT || {}));
  // 页面里写死的文字
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT), swap = s => { const k = s.trim(); return k && root.$t(k) !== k ? s.replace(k, () => root.$t(k)) : s; };
  for (let n = walk.currentNode; n; n = walk.nextNode()) {
    if (n.nodeType === 3) { const v = swap(n.data); if (v !== n.data) n.data = v; }
    else for (const a of ['title', 'placeholder', 'aria-label']) if (n.hasAttribute(a)) n.setAttribute(a, swap(n.getAttribute(a)));
  }
  document.documentElement.classList.add('ready');
})(globalThis);
