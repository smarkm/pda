const { contextBridge, ipcRenderer } = require('electron');
const call = name => (...a) => ipcRenderer.invoke(name, ...a);
contextBridge.exposeInMainWorld('desktop', {
  pickFolder: call('pick-folder'),
  reveal: call('reveal'),
  openFile: call('open-file'),
  trash: call('trash'),
  notifyTest: call('notify-test'),
  seen: id => ipcRenderer.send('seen', id),
  onOpenSession: f => ipcRenderer.on('open-session', (_, id) => f(id)),
  onOpenFile: f => { ipcRenderer.on('open-file', (_, x) => f(x)); ipcRenderer.send('ui-ready'); },
  hotkey: call('hotkey'),
  front: call('front'),
  onVoiceKey: f => ipcRenderer.on('voice-key', () => f()),
  onFull: f => { ipcRenderer.on('full', (_, x) => f(x)); ipcRenderer.invoke('is-full').then(f); },
  badge: n => ipcRenderer.send('badge', n),
  onStatus: f => ipcRenderer.on('status', (_, text) => f(text)),
  term: {
    open: call('term-open'), list: call('term-list'), write: call('term-write'), resize: call('term-resize'),
    ack: call('term-ack'), busy: call('term-busy'), close: call('term-close'),
    onData: f => ipcRenderer.on('term-data', (_, id, data) => f(id, data)),
    onExit: f => ipcRenderer.on('term-exit', (_, id) => f(id)),
  },
});
