import { post } from './api.js';
import { tr, dual, pageLabels, pageName } from './i18n.js';
import { state, prefs, pages } from './state.js';
import { $, small, segment, replace } from './ui.js';

const navArt = (page) =>
  `<svg class="nav-art" aria-hidden="true"><use href="/static/art/navigation.svg#${page}"/></svg>`;

export function navigation() {
  $('skip').textContent = tr('跳到内容', 'Skip to content');
  $('nav').setAttribute('aria-label', tr('主导航', 'Main navigation'));
  replace(
    $('nav'),
    pages
      .map((p) => {
        const [cn, english] = pageLabels[p];
        return `<a href="#${p}" data-page="${p}" data-theme="${p}" id="nav-${p}" title="${pageName(p)}">
      ${navArt(p)}<span>${tr(cn, english)}${dual() ? `<span class="alt">${english}</span>` : ''}</span>
      ${p === 'tasks' ? '<span id="navTasksBadge" hidden></span>' : ''}</a>`;
      })
      .join(''),
  );
  tools();
  activePage();
}
export function tools() {
  const sfx = tr('按键与提醒音效', 'Sound effects');
  replace(
    $('tools'),
    segment(
      tr('语言', 'Language'),
      'lang',
      [
        ['en', 'EN'],
        ['bi', '双语'],
        ['zh', '中文'],
      ],
      prefs.langMode,
      'lang',
    ) +
      small(prefs.sfx ? 'Volume2' : 'VolumeX', sfx, `id="sfxBtn" aria-pressed="${prefs.sfx}"`) +
      small('Bell', tr('桌面提醒', 'Desktop alerts'), 'id="alerts"') +
      small('Settings', tr('偏好设置', 'Preferences'), 'id="options"') +
      small('Power', tr('彻底退出', 'Quit ZhangLingo'), 'id="quitBtn"'),
  );
}
// Edge --app expands its small tab favicon into the taskbar slot. The local
// tray supplies a native icon after the window settles. Ordinary tabs do not
// need this, and no browser-supplied window identifier crosses the API.
const standalone = matchMedia('(display-mode: standalone)');
let iconTimer;
function syncWindowIcon() {
  if (!standalone.matches || state.closed) return;
  clearTimeout(iconTimer);
  iconTimer = setTimeout(() => post('window/icon', {}).catch(() => {}), 80);
}
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) syncWindowIcon();
});
window.addEventListener('pageshow', syncWindowIcon);
let pixelRatio = window.devicePixelRatio;
window.addEventListener('resize', () => {
  if (pixelRatio !== window.devicePixelRatio) {
    pixelRatio = window.devicePixelRatio;
    syncWindowIcon();
  }
});
standalone.addEventListener('change', syncWindowIcon);

export function activePage() {
  const title = pageName(state.page) + ' · ZhangLingo';
  if (document.title !== title) {
    document.title = title;
    syncWindowIcon();
  }
  for (const p of pages) {
    const a = $('nav-' + p);
    if (p === state.page) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  }
  const badge = $('navTasksBadge');
  const n = state.data.tasksSummary?.urgentCount || 0;
  badge.hidden = !n;
  badge.textContent = n > 99 ? '99+' : String(n);
  $('nav-tasks').title =
    pageName('tasks') + (n ? tr(' · ' + n + ' 项临期或逾期', ' · ' + n + ' due soon or overdue') : '');
  // Use the currently visible link text as its name. Narrow layouts hide
  // the second language, and the badge itself can be capped at 99+.
  if (n) $('nav-tasks').setAttribute('aria-description', tr(n + ' 项临期或逾期', n + ' due soon or overdue'));
  else $('nav-tasks').removeAttribute('aria-description');
}
