import { tr, dual, pageLabels, pageName } from './i18n.js';
import { state, prefs, pages } from './state.js';
import { $, small, segment, replace } from './ui.js';

// 32-unit hand-drawn navigation symbols. Decorative details live here, away from action icons.
const drawings = {
  map: `<circle cx="16" cy="16" r="13" fill="#1286ce"/><circle cx="16" cy="15" r="12.5" fill="#3bc1f8"/>
    <path fill="#82db40" d="M5 10q3-6 10-7l-1 4 2 2-3 4-3 1-1 4-3-3zM12 16l4 1 3 3-2 3-3 3-2-5-2-2zm11-11 4 4-3 3h-4l-1-3zM22 15h6l-1 5-4 4-3-5z"/>
    <path d="M9 8q2-2 5-2" fill="none" stroke="#fff" stroke-width="2.5" opacity=".7"/>`,
  brief: `<path fill="#d84743" d="M3 10q0-2 2-2h21v19H7q-4 0-4-4z"/>
    <rect x="6" y="4" width="23" height="23" rx="4" fill="#ff7164"/>
    <path d="M11 9h13" stroke="#fff" stroke-width="3"/><rect x="10" y="13" width="7" height="9" rx="1.5" fill="#ffe1c4"/>
    <path d="M20 14h5m-5 4h5m-5 4h3" stroke="#fff" stroke-width="2"/>`,
  words: `<path fill="#7842d8" d="M2 9Q2 6 5 6l11 3 11-3q3 0 3 3v15q0 2-3 2H5q-3 0-3-2z"/>
    <path fill="#ae85ff" d="M4 6q0-2 2-2 6 0 10 3 4-3 10-3 2 0 2 2v16q-7 0-12 3-5-3-12-3z"/>
    <path fill="#9563f4" d="M16 7q4-3 10-3 2 0 2 2v16q-7 0-12 3Z"/>
    <path fill="#ffdb6c" d="M20 5.2 24 4v10l-2-1.5-2 2z"/><path stroke="#f4ecff" stroke-width="2" d="m8 11 4 1m-4 4 4 1"/>`,
  tasks: `<rect x="5" y="5" width="22" height="24" rx="5" fill="#2256d1"/><rect x="5" y="4" width="22" height="23" rx="5" fill="#5593ff"/>
    <rect x="9" y="8" width="14" height="15" rx="2.5" fill="#fff"/><rect x="11" y="2" width="10" height="6" rx="2.5" fill="#ffb336"/>
    <path d="m12 16 2.5 2.5 5.5-6" stroke="#4078ef" stroke-width="3" fill="none"/>`,
  time: `<path stroke="#0d85a7" stroke-width="3" d="m8 25-2 3m18-3 2 3"/><rect x="12" y="2" width="8" height="4" rx="2" fill="#ffa432"/>
    <circle cx="16" cy="17" r="12" fill="#1285ac"/><circle cx="16" cy="16" r="12" fill="#26c3dc"/>
    <circle cx="16" cy="16" r="8" fill="#eaffff"/><path d="M16 11v5l4 2" stroke="#147ea9" stroke-width="2.8" fill="none"/>`,
  saved: `<path fill="#e47e10" d="M6 8q0-4 4-4h12q4 0 4 4v19q0 3-3 2l-7-5-7 5q-3 1-3-2z"/>
    <path fill="#ffb629" d="M6 7q0-4 4-4h12q4 0 4 4v18q0 3-3 2l-7-5-7 5q-3 1-3-2z"/>
    <path fill="#fff" stroke="#fff" d="m16 8 1.8 3.6 4 .6-2.9 2.8.7 4-3.6-2-3.6 2 .7-4-2.9-2.8 4-.6z"/>`,
};
export const navArt = (p) =>
  `<svg class="nav-art" viewBox="0 0 32 32" aria-hidden="true" stroke-linecap="round" stroke-linejoin="round">${drawings[p]}</svg>`;
export function navigation() {
  $('skip').textContent = tr('跳到内容', 'Skip to content');
  $('nav').setAttribute('aria-label', tr('主导航', 'Main navigation'));
  replace(
    $('nav'),
    pages
      .map((p) => {
        const [cn, english] = pageLabels[p];
        return `<a href="#${p}" data-page="${p}" data-theme="${p}" id="nav-${p}" aria-label="${pageName(p)}">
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
export function activePage() {
  document.title = pageName(state.page) + ' · ZhangLingo';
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
  $('nav-tasks').setAttribute('aria-label', $('nav-tasks').title);
}
