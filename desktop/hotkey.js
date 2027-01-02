// 在任何应用里唤起语音聊天的快捷键。连按修饰键 Electron 不支持，macOS 上交给 hotkey.py 看；组合键用 Electron 自带的。
// 选了什么记在 ~/.pda/hotkey，默认关。
const { spawn } = require('child_process'), fs = require('fs'), path = require('path'), readline = require('readline');
const COMBO = 'Alt+Shift+Space';
module.exports = ({ globalShortcut, python, home, mac, fire, note }) => {
  const file = path.join(home, 'hotkey'), options = ['off', ...(mac ? ['control', 'option'] : []), 'combo'];
  let proc = null, error = '', turn = 0;
  const value = () => { let v = ''; try { v = fs.readFileSync(file, 'utf8').trim(); } catch {} return options.includes(v) ? v : 'off'; };
  function stop() { turn++; globalShortcut.unregister(COMBO); const p = proc; proc = null; p?.stdin.end(); error = ''; }
  const lost = why => { error = $t('快捷键没能启用'); note('WARNING', `${error}\n${why}`); };
  async function start() {
    stop(); const v = value(), me = turn; if (v === 'off') return;
    if (v === 'combo') { let ok = false; try { ok = globalShortcut.register(COMBO, fire); } catch {} if (!ok) error = $t('这个组合键被别的应用占用了'); return; }
    await new Promise(done => {
      let log = ''; const p = proc = spawn(python(), ['-I', path.join(__dirname, 'hotkey.py'), v], { stdio: ['pipe', 'pipe', 'pipe'] });
      p.stdin.on('error', () => {}); p.stderr.on('data', d => { log = (log + d).slice(-800); });
      readline.createInterface({ input: p.stdout }).on('line', l => { if (l === 'READY') done(); else if (l === 'HIT' && turn === me) fire(); });
      const gone = why => { if (turn === me) { proc = null; lost(why); } done(); }; p.on('error', e => gone(e.message)); p.on('close', c => gone(`${c} ${log}`)); setTimeout(done, 4000);
    });
  }
  return { start, stop, get: () => ({ value: value(), options, error }), async set(v) { if (options.includes(v)) { fs.mkdirSync(home, { recursive: true }); fs.writeFileSync(file, v); await start(); } return this.get(); } };
};
