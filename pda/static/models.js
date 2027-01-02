// 设置 → 模型：添加、修改、删除模型服务。写进 config.yaml，密钥只进钥匙串
(() => {
  const $ = s => document.querySelector(s), { el, api, guard, toast, loadInfo } = window.pda, dlg = $('#srcdlg');
  // 名字，接口，默认地址（空 = 用官方地址，不显示），要不要密钥，上下文，提示
  const KINDS = [
    ['Ollama', 'ollama_chat', 'http://localhost:11434', 0, 32768, $t('在别的电脑上的话，把 localhost 换成那台电脑的名字或地址。')],
    ['MLX-LM / LM Studio / vLLM', 'openai', 'http://localhost:8080/v1', 1, 32768, $t('端口一般是：MLX-LM 8080，LM Studio 1234，vLLM 8000。没设密钥就空着。')],
    ['OpenAI', 'openai', '', 2, 64000, ''], ['Claude', 'anthropic', '', 2, 150000, ''], ['Gemini', 'gemini', '', 2, 200000, ''], ['DeepSeek', 'deepseek', '', 2, 64000, ''],
    ['OpenRouter', 'openai', 'https://openrouter.ai/api/v1', 2, 64000, ''], [$t('硅基流动'), 'openai', 'https://api.siliconflow.cn/v1', 2, 64000, ''],
    ['NVIDIA', 'openai', 'https://integrate.api.nvidia.com/v1', 2, 64000, $t('密钥在 build.nvidia.com 申请，nvapi- 开头。要选支持工具调用的模型，助手才能动手。保存后点「试一句」，确认密钥和模型都能用。')],
    [$t('其他 OpenAI 兼容接口'), 'openai', 'https://', 1, 64000, $t('填服务商文档里的 Base URL，一般以 /v1 结尾。')]];
  let kind, old, found = [], again = () => { }, seq = 0;
  const f = { name: $('#mdname'), base: $('#mdbase'), key: $('#mdkey'), model: $('#mdmodel'), ctx: $('#mdctx') }, say = (t, bad) => { $('#mdmsg').className = 'msg' + (bad ? ' bad' : ''); $('#mdmsg').textContent = t; };
  const near = h => /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.|\[)/.test(h) || /\.local$/.test(h) || !h.includes('.');
  const body = () => ({ id: old?.id || '', name: f.name.value, kind: kind[1], api_base: $('#mdbasel').hidden ? '' : f.base.value, key: f.key.value, model: f.model.value, context: Number(f.ctx.value) || kind[4], use: $('#mduse').checked });

  function hints() {
    $('#mdhint').textContent = kind[5]; let host = ''; try { host = new URL(f.base.value).hostname; } catch { }
    $('#mdwarn').hidden = !(f.key.value && !$('#mdbasel').hidden && /^http:/i.test(f.base.value) && host && !near(host));
    const x = found.find(m => m.name === f.model.value); $('#mdnote').textContent = x?.tools === false ? $t('这个模型不支持工具，只能聊天，不能读文件、跑命令。') : '';
  }
  function choose(k, keep) {
    kind = k; found = []; seq++; $('#mdlist').replaceChildren(); say('');
    for (const b of $('#mdkinds').children) b.setAttribute('aria-pressed', String(b.kind === k));
    $('#mdbasel').hidden = !k[2]; $('#mdkeyl').hidden = !k[3]; if (!keep) { f.name.value = k[2] === 'https://' ? '' : k[0].split(' / ')[0]; f.base.value = k[2]; f.model.value = ''; f.key.value = ''; f.ctx.value = k[4]; } hints();
  }
  async function probe() {
    const me = ++seq, b = $('#mdprobe'); b.disabled = true; say($t('检测中…'));
    try {
      const { models } = await api('POST', '/probe-models', body()); if (me !== seq) return; found = models;
      $('#mdlist').replaceChildren(...models.map(m => { const o = el('option', '', m.label === m.name ? '' : m.label); o.value = m.name; return o; }));
      const ok = models.filter(m => m.tools !== false); if (!f.model.value && ok.length === 1) f.model.value = ok[0].name;
      say(!models.length ? $t('连上了，但没有可用的模型') : f.model.value ? $t`已连接，${models.length} 个模型` : $t`已连接，${models.length} 个模型，在下面选一个`); fit(); hints(); if (!f.model.value) f.model.focus();
    } catch (e) { if (me === seq) say(e.message, true); } finally { b.disabled = false; }
  }
  // 知道模型的上下文长度时替他填上；本地的别太大，占内存
  function fit() { const x = found.find(m => m.name === f.model.value); if (x?.context) f.ctx.value = Math.max(4096, Math.min(x.context, kind[3] === 2 ? 200000 : 32768)); }

  async function open(id, done) {
    again = done; old = id ? await api('GET', '/models/' + encodeURIComponent(id)) : null;
    if (old && !old.editable) { toast($t('这个服务的写法比较特别，请到配置文件里改')); return; }
    $('#mdt').textContent = old ? $t('修改模型服务') : $t('添加模型服务'); $('#mdkinds').hidden = !!old; $('#mddel').hidden = !old;
    $('#mdkinds').replaceChildren(...KINDS.map(k => { const b = el('button', '', k[0]); b.type = 'button'; b.kind = k; b.onclick = () => choose(k); return b; }));
    if (old) { const like = KINDS.find(k => k[1] === old.kind) || KINDS[0]; choose(['', old.kind === 'ollama' ? 'ollama_chat' : old.kind, old.api_base, old.has_key ? 2 : old.kind === 'ollama_chat' ? 0 : 1, old.context, like[2] ? '' : like[5]], true); f.name.value = old.name; f.base.value = old.api_base; f.model.value = old.model; f.ctx.value = old.context; f.key.value = ''; hints(); }
    else choose(KINDS[0]);
    f.key.placeholder = old?.has_key ? $t('已保存，填新的可替换') : $t('粘贴密钥'); const info = window.pda.info(), now = info.models.find(m => m.id === info.default_model);
    $('#mduse').checked = !old && !now?.ready; dlg.showModal(); if (old) probe(); else $('#mdkinds button').focus();
  }
  dlg.querySelector('form').onsubmit = guard(async e => {
    e.preventDefault(); if (old?.has_key && f.key.value.trim() && !confirm($t`「${old.name}」已经存了密钥，要换成新填的吗？旧的找不回来。`)) return; const b = $('#mdok'); b.disabled = true; seq++;
    try { await api(old ? 'PUT' : 'POST', '/models' + (old ? '/' + encodeURIComponent(old.id) : ''), body()); f.key.value = ''; dlg.close(); toast(old ? $t('已保存') : $t`已添加「${f.name.value.trim()}」`); if ($('#mduse').checked) await use(); await loadInfo(); await again(); }
    catch (x) { say(x.message, true); } finally { b.disabled = false; }
  });
  // 当前是新对话时，输入框旁的菜单也马上换过去
  async function use() { await loadInfo(); const s = $('#model'), id = window.pda.info().default_model; if (!window.pda.current() && [...s.options].some(o => o.value === id)) s.value = id; }
  async function drop(id, name) {
    if (!confirm($t`删除「${name}」？配置里的这一项和它的密钥都会删掉。用过它的对话会留着。`)) return false;
    await api('DELETE', '/models/' + encodeURIComponent(id)); toast($t`已删除「${name}」`); await loadInfo(); return true;
  }
  $('#mddel').onclick = guard(async () => { try { if (!await drop(old.id, old.name)) return; } catch (e) { say(e.message, true); return; } dlg.close(); await again(); });
  $('#mdprobe').onclick = probe; $('#mdno').onclick = () => dlg.close(); dlg.addEventListener('close', () => { f.key.value = ''; seq++; });
  f.base.oninput = f.key.oninput = hints; f.model.oninput = () => { fit(); hints(); }; f.key.onchange = () => { if (f.key.value && !found.length) probe(); };
  window.models = { open, drop, near };
})();
