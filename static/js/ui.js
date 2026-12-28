import { icons } from '../icons.js';
import { state } from './state.js';
import { tr, age, full } from './i18n.js';
export const $ = (id) => document.getElementById(id);
export const all = (selector, root = document) => [...root.querySelectorAll(selector)];
export const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
export const setText = (id, s) => {
  const n = $(id);
  if (n && n.textContent !== String(s)) n.textContent = s;
};
export const label = (s) => `title="${esc(s)}" aria-label="${esc(s)}"`;
export const checked = (on) => (on ? 'checked' : '');
export const picked = (on) => `aria-pressed="${!!on}"`;

const svg = new Map();
export function icon(name) {
  if (!name) return '';
  if (!svg.has(name)) {
    if (!Object.hasOwn(icons, name)) throw Error('Unknown icon ' + name);
    const parts = icons[name]
      .map(
        ([tag, attrs]) =>
          `<${tag} ${Object.entries(attrs)
            .map(([k, v]) => `${k}="${v}"`)
            .join(' ')}/>`,
      )
      .join('');
    svg.set(
      name,
      `<svg aria-hidden="true" class="icon i-${name}" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-linecap="round" stroke-linejoin="round">${parts}</svg>`,
    );
  }
  return svg.get(name);
}
export const small = (img, title, attrs = '', cls = '') =>
  `<button type="button" class="square ${cls}" ${label(title)} ${attrs}>${icon(img)}</button>`;
export const btn = (text, img, attrs = '', cls = '') =>
  `<button type="button" class="btn ${cls}" ${attrs}>${icon(img)}${esc(text)}</button>`;
export function options(list, value) {
  return list
    .map(
      ([key, title]) =>
        `<option value="${esc(key)}" ${String(key) === String(value) ? 'selected' : ''}>${esc(title)}</option>`,
    )
    .join('');
}
export function segment(text, key, items, active, cls = '') {
  return `<div class="segment ${cls}" role="group" aria-label="${esc(text)}">${items
    .map(
      ([value, name, img]) =>
        `<button type="button" data-${key}="${esc(value)}" ${picked(active === value)}>${icon(img)}${esc(name)}</button>`,
    )
    .join('')}</div>`;
}
export function toggle(text, id, on, help = '') {
  return `<label class="setting"><span>${esc(text)}${help ? `<span class="hint">${esc(help)}</span>` : ''}</span>
    <input class="switch" type="checkbox" role="switch" id="${id}" ${checked(on)}></label>`;
}
export function search(id, placeholder, value = '', extra = '') {
  return `<label class="search">${icon('Search')}<input type="search" id="${id}" autocomplete="off" placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}" value="${esc(value)}">${extra}</label>`;
}
export const stamp = (s) =>
  s ? `<time datetime="${esc(s)}" title="${esc(full(s))}" data-date="${esc(s)}">${esc(age(s))}</time>` : '';
export function link(url, text, cls = 'link') {
  if (!/^https?:\/\/[^\s]+$/i.test(url)) return esc(text);
  return `<a class="${cls}" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)}${icon('ArrowUpRight')}</a>`;
}
export const mascot = (page) =>
  `<i class="mascot" data-actor="${esc(page)}" aria-hidden="true"><img src="/static/art/crew.webp" alt="" draggable="false"></i>`;
export const scene = (page) => `<div class="scene" aria-hidden="true">${mascot(page)}</div>`;
export const blank = (heading, hint = '', action = '', img = 'Inbox') =>
  `<div class="blank">${icon(img)}<h2>${esc(heading)}</h2>${hint ? `<p>${esc(hint)}</p>` : ''}${action}</div>`;
export const loading = () => `<p role="status" class="loading">${icon('Loader')}${tr('正在加载…', 'Loading…')}</p>`;
export const errorView = () =>
  blank(
    tr('暂时无法读取数据', 'Data unavailable'),
    '',
    btn(tr('重试', 'Retry'), 'RefreshCw', 'data-retry', 'main'),
    'CloudOff',
  );

// Register handlers on the containing view. AbortSignal tears them down on navigation.
export function delegate(root, event, selector, fn, signal) {
  root.addEventListener(
    event,
    (e) => {
      const target = e.target.closest(selector);
      if (target && root.contains(target)) fn(target, e);
    },
    { signal },
  );
}
export function replace(root, html) {
  if (!root) return;
  const active = root.contains(document.activeElement) ? document.activeElement : null;
  const key = active?.id || active?.dataset.focus;
  const start = active?.selectionStart,
    end = active?.selectionEnd;
  root.innerHTML = html;
  if (key) {
    const next = $(key) || root.querySelector(`[data-focus="${CSS.escape(key)}"]`);
    next?.focus({ preventScroll: true });
    if (start != null && next?.setSelectionRange) next.setSelectionRange(start, end);
  }
}
let described;
export function showTip(anchor, html, point) {
  if (described !== anchor) {
    hideTip();
    if (!anchor.hasAttribute('aria-describedby')) {
      described = anchor;
      anchor.setAttribute('aria-describedby', 'tip');
    }
  }
  const tip = $('tip');
  if (tip.innerHTML !== html) tip.innerHTML = html;
  tip.hidden = false;
  const rect = point ? null : anchor.getBoundingClientRect();
  const x = point ? point.x : rect.left + rect.width / 2;
  const y = point ? point.y : rect.top;
  const width = tip.offsetWidth,
    height = tip.offsetHeight;
  const top = y > height + 14 ? y - height - 12 : (point ? point.y : rect.bottom) + 14;
  tip.style.left = Math.max(8, Math.min(innerWidth - width - 8, x - width / 2)) + 'px';
  tip.style.top = Math.max(8, Math.min(innerHeight - height - 8, top)) + 'px';
}
export function hideTip() {
  if (described?.getAttribute('aria-describedby') === 'tip') described.removeAttribute('aria-describedby');
  described = null;
  $('tip').hidden = true;
}
export function hideToast() {
  clearTimeout(toastTimer);
  const node = $('toast');
  if (node.matches(':popover-open')) node.hidePopover();
}
let toastTimer;
export function toast(text, action) {
  const node = $('toast');
  clearTimeout(toastTimer);
  node.innerHTML = `${icon(action?.icon || 'CheckCircle2')}<span>${esc(text)}</span>${action?.label ? btn(action.label, '', '', 'text') : ''}`;
  if (action?.label)
    node.querySelector('button').onclick = () => {
      hideToast();
      action.run();
    };
  if (!node.matches(':popover-open')) node.showPopover();
  toastTimer = setTimeout(hideToast, action?.label ? 7000 : 2800);
}
export const warn = (text) => toast(text, { icon: 'CircleHelp' });
export function report(error) {
  if (error?.message === 'unavailable') {
    warn(tr('这项功能暂时不可用', 'This feature is currently unavailable.'));
    return;
  }
  const msg = {
    400: tr('请检查填写的内容', 'Check your input.'),
    404: tr('这条记录已不存在，列表将刷新', 'Item no longer exists. Refreshing…'),
    409: tr('记录已在其他窗口变更，请核对后再试', 'Changed elsewhere. Check the latest version.'),
    503: tr('暂时无法保存或操作，请稍后重试', 'Service unavailable. Try again shortly.'),
  };
  warn(
    msg[error?.status] ||
      (error?.name === 'TimeoutError'
        ? tr('响应超时，请刷新确认结果', 'Timed out. Refresh to check for changes.')
        : tr('操作未完成，请检查本地服务', 'Could not complete the action. Check the local service.')),
  );
}

let dialogScope;
export function closeModal() {
  $('dialog').close();
}
export function modal(title, html, { theme = state.page || 'map', wide = false, focus, compact = false } = {}) {
  const dialog = $('dialog');
  hideTip();
  hideToast();
  dialogScope?.abort();
  dialogScope = new AbortController();
  const { signal } = dialogScope;
  dialog.className = wide ? 'wide' : compact ? 'compact' : '';
  dialog.dataset.theme = theme;
  dialog.innerHTML = `<div class="dialog-frame">
    <div class="dialog-head row">${mascot(theme)}<h2 id="dialogTitle">${esc(title)}</h2>
      ${small('X', tr('关闭', 'Close'), 'id="dismiss"')}</div>
    <div class="dialog-body">${html}</div></div>`;
  $('dismiss').onclick = closeModal;
  let outside = false;
  dialog.onpointerdown = (e) => {
    outside = e.target === dialog;
  };
  dialog.onclick = (e) => {
    if (outside && e.target === dialog) closeModal();
  };
  dialog.onclose = () => {
    if (!dialog.open) {
      dialogScope.abort();
      dialog.replaceChildren();
    }
  };
  if (!dialog.open) dialog.showModal();
  dialog.querySelector(focus || '#dismiss')?.focus({ preventScroll: true });
  return { dialog, signal };
}
