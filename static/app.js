import { state, prefs, pages, listen, motion, reduceMotion, changePrefs, emit } from './js/state.js';
import { bindMotion, clearMotion, pop } from './js/motion.js';
import { bindReminders } from './js/reminders.js';
import { navigation, activePage, tools } from './js/navigation.js';
import { startSync, refresh } from './js/sync.js';
import { tr, en } from './js/i18n.js';
import { $, delegate, hideTip, hideToast, closeModal, loading, warn, report, blank, btn } from './js/ui.js';
import { post } from './js/api.js';
import { speak, stopSpeech } from './js/speech.js';
import { playSfx } from './js/effects.js';
import { libraryChanged, toggleSave } from './js/library.js';
import { wordPopup } from './js/glossary.js';
import { mapView } from './js/mapView.js';
import { statusBar, status, bindSettings } from './js/settings.js';

import { keepReadingPlace } from './js/readingPosition.js';
import { briefView } from './js/briefView.js';
import { savedView } from './js/savedView.js';
import { tasksView } from './js/tasksView.js';
import { wordsView } from './js/wordsView.js';
import { timeView } from './js/timeView.js';
const views = {
  time: timeView,
  words: wordsView,
  tasks: tasksView,
  brief: briefView,
  saved: savedView,
  map: mapView,
};
function destination() {
  const [name, query = ''] = location.hash.slice(1).split('?', 2);
  const page = pages.includes(name) ? name : 'map';
  const param = { map: 'story', tasks: 'edit' }[page];
  const target = param && new URLSearchParams(query).get(param);
  return { page, target };
}
let scope;
function route(lang = false) {
  if (state.closed) return;
  const { page: next, target } = destination();
  if (!lang && state.page === next && !target) return;
  if (target) history.replaceState(null, '', '#' + next);
  state.page = next;
  scope?.abort();
  clearMotion();
  scope = new AbortController();
  hideTip();
  stopSpeech();
  hideToast();
  if ($('dialog').open) closeModal();
  document.body.dataset.theme = next;
  document.documentElement.lang = en() ? 'en' : 'zh-CN';
  document.documentElement.classList.toggle('still', !motion());
  if (lang) {
    navigation();
    statusBar();
  }
  activePage();
  if (!lang) pop($('nav-' + next)?.querySelector('.nav-art'));
  const reader = $('reading');
  $('world').hidden = next !== 'map';
  reader.hidden = next === 'map';
  const previous = reader.scrollTop;
  const restore = lang ? keepReadingPlace(reader) : null;
  reader.innerHTML = next !== 'map' ? loading() : '';
  views[next]?.(scope.signal, target);
  reader.scrollTop = lang ? previous : 0;
  restore?.();
  status();
  if (!lang) {
    const key = { words: 'vocab', tasks: 'tasks', time: 'time' }[next];
    if (key) refresh(key);
  }
}
function closeApp() {
  scope?.abort();
  stopSpeech();
  hideTip();
  hideToast();
  closeModal();
  $('world').hidden = $('reminderDock').hidden = true;
  $('bar').inert = $('status').inert = true;
  $('reading').hidden = false;
  $('reading').innerHTML = blank(
    tr('已退出 ZhangLingo', 'ZhangLingo has closed'),
    tr('从桌面重新打开即可继续。', 'Reopen from your desktop to continue.'),
    btn(tr('重新连接', 'Reconnect'), 'RefreshCw', 'id="reconnect"'),
    'Power',
  );
  $('reconnect').onclick = () => location.reload();
  status();
}
listen('prefs', (patch) => {
  document.documentElement.classList.toggle('still', !motion());
  if ('langMode' in patch) route(true);
  if ('sfx' in patch) {
    tools();
    status();
  }
  if ('sfx' in patch || 'langMode' in patch)
    post('preferences', { langMode: prefs.langMode, sfx: prefs.sfx }).catch(report);
});
// Preserve click order even when changing colors several times quickly.
let nativeAppearance = Promise.resolve();
listen('nativeAppearance', (mode) => {
  nativeAppearance = nativeAppearance.then(() => post('preferences', { appearance: mode })).catch(report);
});
listen('storageError', () =>
  warn(tr('无法保存本地数据，请检查浏览器存储空间', 'Check available browser storage.')),
);
listen('status', status);
listen('shutdown', closeApp);
window.addEventListener('storage', (e) => {
  if (e.key === 'zhanglingo.saved' || e.key === null) libraryChanged();
});
window.addEventListener('hashchange', () => route());
window.addEventListener('pagehide', stopSpeech);
reduceMotion.addEventListener('change', () => emit('prefs', {}));
$('skip').onclick = (e) => {
  e.preventDefault();
  $('main').focus();
};
delegate(document, 'click', 'button,a', (button) => {
  const d = button.dataset;
  if (d.say) {
    speak(button);
    return;
  }
  if (!d.save && !button.matches('#sfxBtn,[data-silent]')) playSfx('pop');
  if (d.lang && d.lang !== prefs.langMode) changePrefs({ langMode: d.lang });
  else if (d.save) toggleSave(d.save);
  else if (d.term) wordPopup(d.term);
  else if (d.retry !== undefined) refresh({ time: 'time', words: 'vocab', tasks: 'tasks' }[state.page] || 'news');
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') hideTip();
  if (
    e.ctrlKey ||
    e.metaKey ||
    e.altKey ||
    e.isComposing ||
    $('dialog').open ||
    e.target.matches('input,select,textarea,[contenteditable]')
  )
    return;
  if (e.key === '?') $('shortcuts')?.click();
});
bindMotion();
bindSettings();
bindReminders();
route(true);
startSync();
$('startup')?.remove();
