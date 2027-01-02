// 语音：听写（说的话变成文字放进输入框）和语音聊天（说完自动发，回答念出来，再接着听）。
(() => {
  const { el, api, guard, toast, desk } = window.pda, $ = s => document.querySelector(s), input = $('#input'), dict = $('#dictate'), talk = $('#talk'), bar = $('#vbar');
  let mic = null, cfg = null;

  // ---- 麦克风 ----
  async function openMic(mode, on) {
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: { ideal: 'all' }, noiseSuppression: true, autoGainControl: true, channelCount: 1 } }); }
    catch (e) { throw new Error(e.name === 'NotFoundError' ? $t('没找到麦克风') : $t('不能用麦克风。到「系统设置 → 隐私与安全性 → 麦克风」里打开 PDA，再重新打开 PDA')); }
    let ctx, id;
    try {
      ctx = new AudioContext({ sampleRate: 16000 }); await ctx.audioWorklet.addModule('mic.js'); await ctx.resume();
      id = (await api('POST', '/voice/start', { mode })).id;
    } catch (e) { stream.getTracks().forEach(t => t.stop()); ctx?.close(); throw e; }
    const node = new AudioWorkletNode(ctx, 'mic', { numberOfOutputs: 0 }), m = { muted: false, dead: false }; let wait = [], busy = null;
    const post = async (what, body) => { const r = await fetch(`/api/voice/${id}/${what}`, { method: 'POST', body }); const d = await r.json(); if (!r.ok) throw new Error(d.detail); return d; };
    // 一段一段按顺序送；上一段没回来就攒着一起送
    const pump = () => busy ||= (async () => { try { while (wait.length && !m.dead) { const b = new Blob(wait); wait = []; const d = await post('audio', b); if (!m.dead) on.result(d); } } catch (e) { if (!m.dead) { m.close(); on.fail(e); } } finally { busy = null; } })();
    node.port.onmessage = ({ data }) => { if (m.dead || m.muted) return; wait.push(data.pcm); on.level?.(data.level); pump(); };
    stream.getTracks()[0].onended = () => { if (!m.dead) { m.close(); on.fail(new Error($t('麦克风断开了'))); } };
    const release = () => { stream.getTracks().forEach(t => t.stop()); node.port.onmessage = null; ctx.close(); };
    m.finish = async () => { if (m.dead) return []; release(); await pump(); if (m.dead) return []; m.dead = true; return (await post('end', new Blob([]))).texts; };      // 停下，把没说完的也识别出来
    m.close = () => { if (m.dead) return; m.dead = true; release(); post('end', new Blob([])).catch(() => {}); };
    createSource(ctx, stream).connect(node); return m;
  }
  const createSource = (ctx, stream) => ctx.createMediaStreamSource(stream);
  async function prepared() {
    cfg = await api('GET', '/voice'); if (cfg.ready) return true;
    toast(cfg.downloading ? $t('识别模型还在下载') : $t('第一次用，先下载识别模型')); window.settings.open('voice'); return false;
  }

  // ---- 听写 ----
  const put = texts => { for (const t of texts) { const at = input.selectionStart ?? input.value.length, before = input.value.slice(0, at), gap = /[A-Za-z0-9,.!?]$/.test(before) && /^[A-Za-z0-9]/.test(t) ? ' ' : ''; input.setRangeText(gap + t, at, input.selectionEnd ?? at, 'end'); } if (texts.length) { input.dispatchEvent(new Event('input')); input.scrollTop = input.scrollHeight; } };
  const lit = on => { dict.classList.toggle('live', on); dict.setAttribute('aria-pressed', String(on)); dict.title = on ? $t('停止听写（Esc）') : $t('听写：说的话变成文字（⌘⇧M）'); if (!on) dict.style.removeProperty('--lv'); };
  let opening = false;
  async function dictate() {
    if (opening || chat) return; if (mic) return stopDictate(); opening = true;
    try { if (!await prepared()) return; lit(true); mic = await openMic('dictate', { result: d => put(d.texts), level: v => dict.style.setProperty('--lv', Math.min(1, v * 9)), fail: e => { mic = null; lit(false); toast(e.message); } }); input.focus(); }
    catch (e) { lit(false); throw e; } finally { opening = false; }
  }
  async function stopDictate() { const m = mic; mic = null; lit(false); if (m) put(await m.finish()); input.focus(); }
  dict.onclick = guard(dictate);
  // 听写时直接按回车：先收尾再发
  input.addEventListener('keydown', e => { if (!mic || e.isComposing) return; if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.stopImmediatePropagation(); guard(async () => { await stopDictate(); $('#send').click(); })(); } else if (e.key === 'Escape') { e.preventDefault(); guard(stopDictate)(); } }, true);
  $('#send').addEventListener('click', e => { if (mic) { e.stopImmediatePropagation(); guard(async () => { await stopDictate(); $('#send').click(); })(); } }, true);

  // ---- 念出来 ----
  const synth = window.speechSynthesis, han = /[\u3400-\u9fff\u3040-\u30ff]/, list = () => synth?.getVoices() || [];
  const pick = zh => { const vs = list().filter(v => zh ? /^zh|^cmn/i.test(v.lang) : /^en/i.test(v.lang)), want = cfg?.settings?.[zh ? 'zh' : 'en']; return vs.find(v => v.name === want) || vs.find(v => v.default) || vs.find(v => zh ? /CN/i.test(v.lang) : /US/i.test(v.lang)) || vs[0]; };
  // 表格、代码、链接这些念出来没法听，去掉或换个说法
  const plain = t => t.replace(/```[\s\S]*?(```|$)/g, $t('。代码在屏幕上。')).replace(/^\s*\|.*\|\s*$/gm, '').replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/https?:\/\/\S+/g, $t('链接')).replace(/^\s*(#{1,6}|[-*+]|>)\s+/gm, '').replace(/[*_`~]{1,3}/g, '').replace(/\p{Extended_Pictographic}/gu, '').trim();
  // 最近念出来的话，用来认出麦克风里录到的是不是自己的声音
  let aloud = [], quietAt = 0;
  const bits = t => { const w = t.toLowerCase().match(/[\u3400-\u9fff\u3040-\u30ff]|[\p{L}\p{N}']+/gu) || []; return w.length < 2 ? w : w.slice(1).map((x, i) => w[i] + ' ' + x); };
  const echo = t => { if (!synth?.speaking && Date.now() - quietAt > 4000) return false; const mine = new Set(aloud.slice(-4).flatMap(bits)), xs = bits(t); return xs.length > 0 && xs.filter(x => mine.has(x)).length / xs.length >= .4; };
  function speaker(idle) {
    let left = 0, dead = false, timer; const keep = new Set();
    const s = {
      get busy() { return left > 0; },
      say(raw) {
        const t = plain(raw); if (dead || !/[\p{L}\p{N}]/u.test(t)) return; const zh = han.test(t), v = pick(zh); if (!synth || !v) return s.mute ||= (toast($t('这台电脑没有可用的朗读声音，只显示文字')), true);
        const u = new SpeechSynthesisUtterance(t); u.voice = v; u.lang = v.lang; u.rate = cfg.settings.rate; keep.add(u); left++;
        const end = () => { if (!keep.delete(u)) return; clearTimeout(u.guard); quietAt = Date.now(); left--; if (!left && !dead) idle(); };
        u.onend = u.onerror = end; u.onstart = () => { aloud = [...aloud.slice(-5), t]; u.guard = setTimeout(end, 6000 + t.length * 450 / cfg.settings.rate); }; synth.speak(u);      // 系统偶尔不报「念完了」，到时间就当念完
        clearTimeout(timer); timer = setTimeout(() => { if (!synth.speaking && left) for (const x of [...keep]) x.onend(); }, 8000);
      },
      stop() { dead = true; keep.clear(); left = 0; clearTimeout(timer); quietAt = Date.now(); synth?.cancel(); synth?.resume?.(); },
    };
    return s;
  }
  // 从 buf 的 from 处取出能念的整句；代码块没写完先等着
  function sentences(buf, from, all) {
    const rest = buf.slice(from); if (all) return [rest ? [rest] : [], buf.length]; if ((rest.match(/```/g) || []).length % 2) return [[], from];
    const out = [], safe = rest.replace(/```[\s\S]*?```/g, m => ' '.repeat(m.length)); let at = 0; for (const m of safe.matchAll(/[。！？!?；]+["”』」）)]*|\n+|[.](?=\s)/g)) { const end = m.index + m[0].length; if (end - at < 6 && end < rest.length) continue; out.push(rest.slice(at, end)); at = end; } return [out, from + at];
  }

  // ---- 语音聊天 ----
  let chat = null;
  const SAY = { open: $t('正在打开麦克风…'), listen: $t('在听，直接说'), hear: $t('听着呢…'), think: $t('正在想…'), speak: $t('正在回答'), wait: $t('要你确认，请点上面的按钮') }, barge = () => cfg?.settings.barge !== 'off';
  const STOP = /^(停|停下|停一下|停下来|别说了|不要说了|打断|打断一下|等一下|等等|闭嘴|stop|wait|holdon|shutup)$/i, HUM = /^(嗯+|啊+|哦+|呃+|唔+|um+|uh+|hm+|yeah|oh)$/i, bare = t => t.replace(/[^\p{L}\p{N}]/gu, '');
  function show(st, text) { chat.st = st; bar.dataset.st = st; $('#vtext').textContent = text || (st === 'think' && barge() ? $t('正在想，有话直接说') : SAY[st]); $('#vcut').hidden = !['think', 'speak'].includes(st); if (chat.mic) chat.mic.muted = !['listen', 'hear', ...(barge() ? ['think', 'speak'] : [])].includes(st); }
  const listen = () => { if (chat) { chat.turn = null; show('listen'); } };
  async function start() {
    if (chat) return end(); if (opening) return; opening = true;
    try {
      if (!await prepared()) return; if (mic) await stopDictate();
      const c = chat = { mic: null, sid: window.pda.current()?.id }; bar.hidden = false; talk.classList.add('live'); talk.setAttribute('aria-pressed', 'true'); show('open'); input.focus();      // 焦点离开按钮，空格才是「打断」而不是又点一次按钮
      const m = await openMic('chat', { result: d => { if (chat !== c) return; if (['think', 'speak'].includes(c.st)) return over(c, d); if (d.texts.length) { const t = d.texts.join(' '); if (!echo(t)) heard(t); else show('listen'); } else if (['listen', 'hear'].includes(c.st)) { const st = d.speaking ? 'hear' : 'listen'; if (st !== c.st) show(st); } }, level: v => bar.style.setProperty('--lv', Math.min(1, v * 9)), fail: e => { toast(e.message); end(); } });
      if (chat !== c) return m.close(); c.mic = m;
      if (window.pda.state() !== 'idle') { c.turn = turn(); show('think'); } else listen();
    } catch (e) { end(); throw e; } finally { opening = false; }
  }
  function end() { if (!chat) return; const c = chat; chat = null; c.turn?.sp.stop(); c.mic?.close(); bar.hidden = true; talk.classList.remove('live'); talk.setAttribute('aria-pressed', 'false'); }
  const turn = () => { const t = { buf: '', at: 0, done: false }; t.sp = speaker(() => { if (chat?.turn !== t) return; if (t.done) listen(); else if (chat.st === 'speak') show('think'); }); return t; };
  async function heard(text, aside) {      // aside：他还在忙，这句是插话，不打断手上的事
    const c = chat, t = c.turn; if (!aside || !t || t.done) c.turn = turn(); show('think', $t('你说：') + text); c.sending = true;
    try { await window.pda.sendText(text, true); if (chat === c) c.sid = window.pda.current()?.id; } catch (e) { toast(e.message); if (chat === c) listen(); } finally { c.sending = false; }
  }
  // 他在想或在念的时候你开口了。先暂停朗读，听清楚再决定：真是你说的就停下来听你的，是杂音或他自己的声音就接着念
  function duck(c, on) { if (!!c.duck === on) return; c.duck = on; if (on) { synth.pause(); show('speak', SAY.hear); } else { synth.resume(); if (c.st === 'speak') show('speak'); } }
  function over(c, d) {
    const now = Date.now(), gap = Math.min(1000, now - (c.last || now)), loud = c.st === 'speak' && synth?.speaking; c.last = now;
    if (loud && !d.speaking && !c.duck) c.calm = (c.calm || 0) + gap;      // 念着但麦克风里没人声，说明没有回音，可以放心一听到人声就停
    if (!d.texts.length) { if (c.duck && !d.speaking) duck(c, false); else if (loud && d.speaking && !c.duck && !c.leak && c.calm > 1200) duck(c, true); return; }
    const text = d.texts.join(' '), word = bare(text), mine = echo(text), said = aloud.slice(-4).join(''), stop = STOP.test(word) || /停一下|别说了|打断一下/.test(word) && !/停一下|别说了|打断一下/.test(said);
    if (stop) return cut(); if (mine) { c.leak = true; return duck(c, false); } if (HUM.test(word)) return duck(c, false);
    if (c.st === 'speak') return cut(text); heard(text, true);
  }
  // 打断：只让他别说了，手下的人接着干；然后接着听，或者把你刚说的发出去
  const cut = guard(async text => {
    if (!chat || !['think', 'speak'].includes(chat.st)) return; const c = chat, t = c.turn; c.duck = false; t?.sp.stop(); c.turn = null; show('think', typeof text === 'string' ? $t('你说：') + text : $t('停下…'));
    const r = !t?.done && c.sid && window.pda.state() !== 'idle' ? await api('POST', `/sessions/${c.sid}/hush`) : {}; if (chat !== c) return;
    if (typeof text === 'string') await heard(text); else { listen(); if (r.waiting) c.turn = turn(); }
  });
  function flush(all) { const t = chat.turn, [xs, at] = sentences(t.buf, t.at, all); t.at = at; for (const x of xs) t.sp.say(x); if (t.sp.busy && chat.st !== 'wait') show('speak'); }
  function event(e) {
    if (!chat) return; if (['user', 'back', 'resume'].includes(e.type) && !chat.sending && (!chat.turn || chat.turn.done)) { chat.turn = turn(); if (chat.st !== 'hear') show('think'); }      // 排队的话轮到了，或者手下做完总管来收尾
    const t = chat.turn; if (!t || t.done) return;
    if (e.type === 'delta') { t.buf += e.text; flush(); }
    else if (e.type === 'assistant') { t.buf = e.text; flush(true); t.buf = ''; t.at = 0; }
    else if (e.type === 'crew' && !t.sp.busy && chat.st === 'think' && barge()) show('think', $t('手下在干活，有话直接说'));
    else if (e.type === 'approval') { t.sp.say($t('需要你确认一下。')); e.sid && barge() ? show('think', SAY.wait) : show('wait'); }
    else if (e.type === 'approval_done') show(t.sp.busy ? 'speak' : 'think');
    else if (e.type === 'error') t.sp.say($t('出错了，看一下屏幕。'));
    else if (e.type === 'done') { t.done = true; if (!t.sp.busy) listen(); }
  }
  talk.onclick = guard(start); $('#vend').onclick = end; $('#vcut').onclick = () => cut(); $('#vcut').title = $t('只让他别说了，手下接着干（空格）');
  document.addEventListener('keydown', e => {
    if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.code === 'KeyM') { e.preventDefault(); guard(dictate)(); }
    if (!chat || document.querySelector('dialog[open]')) return; const typing = e.target.closest?.('input,textarea,select,[contenteditable],.xterm') && !(e.target === input && !input.value);
    if (e.code === 'Space' && !typing && !e.target.closest?.('button') && ['think', 'speak'].includes(chat.st)) { e.preventDefault(); cut(); } else if (e.key === 'Escape' && !typing) end();
  });
  // 全局快捷键：没在聊就把 PDA 叫到前面开始聊，正在聊就结束。看板里按的开一个新对话，其余接着当前对话
  desk?.onVoiceKey?.(guard(async () => { if (opening) return; if (!chat) { await desk.front(); window.unmaxTerm?.(); if (window.dash?.on()) window.pda.draft(); } await start(); }));
  addEventListener('pagehide', () => synth?.cancel());
  window.voice = { event, voices: zh => list().filter(v => zh ? /^zh|^cmn/i.test(v.lang) : /^en/i.test(v.lang)), moved: id => { if (chat && !chat.sending && id !== chat.sid) end(); }, away: () => { end(); if (mic) guard(stopDictate)(); },
    preview(zh, s) { cfg = { settings: s }; synth?.cancel(); speaker(() => {}).say(zh ? $t('你好，我是你的助手。今天是个好日子。') : 'Hello, I am your assistant.'); } };
  lit(false);
})();
