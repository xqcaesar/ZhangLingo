// Intentionally a standalone deferred script. A refused import prevents *all*
// of app.js from running, including any recovery code inside that module.
(() => {
  const panel = document.getElementById('startup');
  const title = document.getElementById('startupTitle');
  const hint = document.getElementById('startupHint');
  const button = document.getElementById('startupRetry');
  let english = false;
  try {
    const saved = localStorage.getItem('zhanglingo.prefs') ?? localStorage.getItem('dispatch.prefs');
    english = JSON.parse(saved)?.langMode === 'en';
  } catch {
    // The static recovery page also works when browser storage is unavailable.
  }
  const text = (cn, en) => (english ? en : cn);
  if (english) {
    document.documentElement.lang = 'en';
    title.textContent = 'Opening ZhangLingo…';
    button.textContent = 'Reload';
  }
  button.hidden = hint.hidden = true;
  button.onclick = (event) => {
    event.preventDefault();
    location.reload();
  };

  function showRetry(heading, message) {
    panel.dataset.failed = '';
    title.textContent = heading;
    hint.textContent = message;
    button.hidden = hint.hidden = false;
  }

  // Keep the retry budget on this one navigation, even with cookies disabled.
  // A manual refresh or a new window starts with a fresh budget.
  const retried = history.state?.zlStartupRetry;
  if (retried) {
    const state = { ...history.state };
    delete state.zlStartupRetry;
    history.replaceState(Object.keys(state).length ? state : null, '');
  }

  const slow = setTimeout(() => {
    if (panel.isConnected)
      showRetry(
        text('启动比平时慢', 'Taking longer than usual'),
        text('可以继续等待，也可以重新加载。', 'Wait a moment or reload to try again.'),
      );
  }, 5000);

  document.addEventListener(
    'DOMContentLoaded',
    async () => {
      clearTimeout(slow);
      if (!panel.isConnected) return; // app.js has mounted the first view.
      if (retried) {
        showRetry(
          text('界面未能加载', 'Could not load the interface'),
          text(
            '已经自动重试过一次。请重新加载，或从桌面再次打开。',
            'Tried once automatically. Reload or reopen from the desktop.',
          ),
        );
        return;
      }
      title.textContent = text('正在重新连接…', 'Reconnecting…');
      try {
        await new Promise((resolve) => setTimeout(resolve, 500));
        const response = await fetch('/api/status', { signal: AbortSignal.timeout(2500) });
        if (!response.ok || (await response.json()).service !== 'zhanglingo') throw Error('Unavailable');
        // A new document clears failed ES module fetches and preserves the hash,
        // including deep links from desktop notifications.
        history.replaceState({ ...history.state, zlStartupRetry: true }, '');
        location.reload();
      } catch {
        showRetry(
          text('本机服务未连接', 'Local service unavailable'),
          text(
            '请从桌面打开 ZhangLingo，再重新加载此页。',
            'Open ZhangLingo from the desktop, then reload this page.',
          ),
        );
      }
    },
    { once: true },
  );
})();
