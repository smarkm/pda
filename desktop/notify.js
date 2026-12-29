// 系统通知。正看着那个对话时不弹；点通知回到那个对话。
module.exports = ({ Notification, looking, open, bounce }) => {
  const live = new Map();                  // 对话 → 通知。留着引用，否则会被回收，点了没反应
  const close = id => { live.get(id)?.close(); live.delete(id); };
  return {
    close,
    show(n) {
      if (!n?.id || looking(n.id) || !Notification.isSupported()) return false;
      close(n.id);                         // 同一个对话只留最新一条
      // 标题和正文里只有固定的开头要译，其余是对话内容
      const lead = (s, xs) => { const k = xs.find(k => s.startsWith(k)); return k ? $t(k) + s.slice(k.length) : s; };
      let title = String(n.title), wait = ''; if (title.startsWith('等你确认：')) { wait = $t('等你确认：'); title = title.slice(5); } if (title === '新对话') title = $t('新对话');
      const body = n.kind === 'wait' ? lead(String(n.body), ['执行命令 ', '写文件 ', '改文件 ', '打开网页 ', '读取文件 ', '使用 ']) : n.body === '做完了' ? $t('做完了') : String(n.body);
      const x = new Notification({ title: (wait + title).slice(0, 120), body });
      live.set(n.id, x);
      x.on('click', () => { live.delete(n.id); open(n.id); });
      x.on('close', () => { if (live.get(n.id) === x) live.delete(n.id); });
      x.on('failed', () => { live.delete(n.id); bounce(); });      // 系统不让弹：至少让 Dock 图标跳一下
      x.show();
      return true;
    },
    // 设置里的「试一下」：返回 ''（弹出来了）或原因
    test: () => new Promise(done => {
      if (!Notification.isSupported()) return done($t('这个系统不支持通知'));
      const x = new Notification({ title: 'PDA', body: $t('通知可以用。做完或要你确认时会这样提醒。') });
      live.set('test', x);
      x.on('show', () => done('')); x.on('failed', (_, e) => done(e || $t('系统没有放行'))); x.on('click', () => open(null));
      setTimeout(() => done($t('没有收到系统的回应')), 5000);
      x.show();
    }),
  };
};
