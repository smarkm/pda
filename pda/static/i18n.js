// 界面语言。代码里直接写中文原文：$t('保存')、$t`还有 ${n} 个`，译文在 lang/<语言>.json 里按原文查；查不到就显示中文。
// 引擎发来的文字用 $tr(文字)，会按「连不上 {0}」这样的句式去配。译文里 {0|file|files} 按第 0 个数选单复数。
(root => {
  // 不是 macOS 时换一种说法的句子，和快捷键的写法。译文照样按换过的句子去查
  const OTHER = {
    '在访达中显示': '打开所在文件夹', '这类文件一打开就会运行，所以只在访达里显示了': '这类文件一打开就会运行，所以只打开了所在文件夹', '用访达选…': '用系统窗口选…', '已保存到钥匙串': '已保存到密钥环', '存在系统钥匙串里，不会写进配置文件。': '存在系统的密钥环里，不会写进配置文件。',
    '更自然的声音可以在「系统设置 → 辅助功能 → 朗读内容 → 系统声音」里下载': '声音来自系统的语音引擎',
    '没找到这种语言的声音': '没找到这种语言的声音。朗读需要安装 speech-dispatcher 和 espeak-ng',
    '没弹出来：{0}。到「系统设置 → 通知 → PDA」里打开': '没弹出来：{0}。检查一下系统的通知设置',
    '已经弹出。没看到的话，检查「系统设置 → 通知 → PDA」和专注模式': '已经弹出。没看到的话，检查系统的通知设置和勿扰模式',
    '不能用麦克风。到「系统设置 → 隐私与安全性 → 麦克风」里打开 PDA，再重新打开 PDA': '不能用麦克风。检查系统的麦克风权限和输入设备',
    '请按 ⌘Q 退出后重新打开。如果刚改过 ~/.pda/config.yaml，先检查一下。': '请关掉窗口后重新打开。如果刚改过 ~/.pda/config.yaml，先检查一下。',
    'PDA 开着时才会运行，关掉窗口不影响，⌘Q 退出后不会。错过的会在下次打开或电脑唤醒后补跑一次。': 'PDA 开着时才会运行，关掉窗口就停了。错过的会在下次打开或电脑唤醒后补跑一次。',
  };
  const NAMES = { '⌘': 'Ctrl', '⌃': 'Ctrl', '⌥': 'Alt', '⇧': 'Shift' };
  const keys = s => s.replace('⌘D / ⇧⌘D', 'Ctrl+Alt+D / Ctrl+Alt+Shift+D').replace(/([⌘⌃⌥⇧]+) ?/g, (_, k) => ['⌘', '⌃', '⌥', '⇧'].filter(x => k.includes(x)).map(x => NAMES[x]).join('+') + '+');
  function make(dict, mac = true) {
    const alt = s => mac ? s : OTHER[s] ?? s, show = s => mac || !/[⌘⌃⌥⇧]/.test(s) ? s : keys(s);
    const has = Object.keys(dict).length > 0, put = (s, v) => s.replace(/\{(\d+)(?:\|([^|}]*)\|([^}]*))?\}/g, (_, i, one, many) => one === undefined ? v[i] : +v[i] === 1 ? one : many);
    function $t(s, ...v) {
      if (typeof s === 'string') { s = alt(s); return show(dict[s] ?? s); }
      const key = alt(s.length === 1 ? s[0] : s.reduce((a, x, i) => a + `{${i - 1}}` + x));
      return put(show(dict[key] ?? key), v);
    }
    // 引擎的一段话常由几个固定句式接起来（「连不上 甲（超时）。先看…」），所以先整段配，再从头一截一截地配
    let forms;
    const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), han = s => (s.match(/[\u4e00-\u9fff]/g) || []).length, bare = k => k.replace(/\{\d+\}/g, '').length;
    function $tr(s, deep = 0) {
      if (!mac && !deep && typeof s === 'string') { const o = tr(s, 0); return OTHER[s] ? $t(s) : show(o); }
      return tr(s, deep);
    }
    function tr(s, deep) {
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
  Object.assign(root, make(root.DICT || {}, /Mac/.test(navigator.platform)));
  // 页面里写死的文字
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT), swap = s => { const k = s.trim(), v = k && root.$t(k); return k && v !== k ? s.replace(k, () => v) : s; };
  for (let n = walk.currentNode; n; n = walk.nextNode()) {
    if (n.nodeType === 3) { const v = swap(n.data); if (v !== n.data) n.data = v; }
    else for (const a of ['title', 'placeholder', 'aria-label']) if (n.hasAttribute(a)) n.setAttribute(a, swap(n.getAttribute(a)));
  }
  document.documentElement.classList.add('ready');
})(globalThis);
