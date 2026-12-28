import { $, all, small, icon, esc, modal, closeModal, delegate } from './ui.js';
import { headline, pad, tr, dual } from './i18n.js';
import { readingButton } from './readingTools.js';

const contentsTitle = () => tr('本期目录', 'Contents');

export function contentsNav(ed) {
  const item = (id, sign, title) => `<button type="button" data-jump="${id}" data-focus="toc-${id}">
    <span>${sign}</span><span>${esc(title)}</span></button>`;
  const stories = ed.stories
    .map((row, index) => {
      const t = headline(row);
      const title = dual() && row.lang !== 'zh' ? t.sub || t.main : t.main;
      return item('story-' + index, pad(index + 1), title);
    })
    .join('');
  return `<nav class="toc surface" aria-label="${contentsTitle()}">
    <div class="row toc-head">
      <h2 class="fill">${contentsTitle()}</h2>
      <button type="button" id="openContents" aria-haspopup="dialog">
        ${icon('List')}<span>${tr('目录', 'Contents')}</span>
        <span class="ellipsis" id="activeHeading"></span>${icon('ChevronDown')}
      </button>
      ${readingButton()}${small('ArrowUp', tr('回到顶部', 'Back to top'), 'data-jump="top"')}
    </div>
    <div class="toc-progress" aria-hidden="true"><i id="readProgress"></i></div>
    <div class="toc-list" id="contentsList">
      ${item('overview', icon('BookOpen'), tr('本期导读', 'Overview'))}
      ${stories}
      ${ed.quiz?.length ? item('quiz', icon('CircleHelp'), tr('阅读小测', 'Reading check')) : ''}
    </div>
  </nav>`;
}

function jump(root, id) {
  if (id === 'top') {
    root.scrollTop = 0;
    $('edDate')?.focus({ preventScroll: true });
  } else {
    const dest = $(id);
    dest?.scrollIntoView({ block: 'start' });
    dest?.focus({ preventScroll: true });
  }
}

function openContents(root) {
  const { dialog, signal } = modal(contentsTitle(), `<div class="toc-list">${$('contentsList').innerHTML}</div>`, {
    compact: true,
    focus: '[aria-current]',
  });
  dialog.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest' });
  delegate(
    dialog,
    'click',
    '[data-jump]',
    (button) => {
      closeModal();
      jump(root, button.dataset.jump);
    },
    signal,
  );
}

// A single listener per view. Looking up the current nodes at paint time also
// covers imported editions, freshly translated headlines and quiz reveals.
export function watchEdition(root, signal) {
  let frame = 0;
  function update() {
    frame = 0;
    const list = $('contentsList');
    if (!list) return;
    const travel = root.scrollHeight - root.clientHeight;
    const ratio = travel > 0 ? Math.min(1, Math.max(0, root.scrollTop / travel)) : 1;
    const threshold = root.getBoundingClientRect().top + Math.min(120, root.clientHeight * 0.36);
    const items = all('.reading-column [data-reading-key]', root);
    const active =
      travel > 0 && travel - root.scrollTop < 2
        ? items.at(-1)
        : items.find((node) => node.getBoundingClientRect().bottom > threshold) || items.at(-1);
    $('readProgress').style.transform = `scaleX(${ratio})`;
    const current = list.querySelector('[aria-current]');
    if (!active || current?.dataset.jump === active.id) return;
    const next = list.querySelector(`[data-jump="${active.id}"]`);
    if (!next) return;
    current?.removeAttribute('aria-current');
    next.setAttribute('aria-current', 'location');
    $('activeHeading').textContent = next.lastElementChild.textContent;
    if (!list.clientHeight) return;
    const diff = next.offsetTop - list.scrollTop;
    if (diff < 0 || diff + next.clientHeight > list.clientHeight)
      list.scrollTop = next.offsetTop - list.clientHeight / 3;
  }
  function refresh() {
    if (!frame && !signal.aborted) frame = requestAnimationFrame(update);
  }
  const resize = new ResizeObserver(refresh);
  const rebind = () => {
    resize.disconnect();
    if (signal.aborted) return;
    resize.observe(root);
    const column = root.querySelector('.reading-column');
    if (column) resize.observe(column);
    refresh();
  };
  signal.addEventListener(
    'abort',
    () => {
      resize.disconnect();
      cancelAnimationFrame(frame);
    },
    { once: true },
  );
  root.addEventListener('scroll', refresh, { passive: true, signal });
  delegate(root, 'click', '[data-jump]', (el) => jump(root, el.dataset.jump), signal);
  delegate(root, 'click', '#openContents', () => openContents(root), signal);
  return rebind;
}
