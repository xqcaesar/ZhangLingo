import { appearance, looks, scales, setAppearance } from './appearance.js';
import { tr, dual } from './i18n.js';
import { all, btn, delegate, label, modal, picked } from './ui.js';
import { listen } from './state.js';

export const readingButton = () =>
  `<button type="button" class="type-btn" data-reading ${label(tr('阅读设置', 'Reading settings'))}>Aa</button>`;

function choices(key, values, labels) {
  return values
    .map(
      (v, i) => `<button type="button" data-${key}="${v}" ${picked(appearance[key] === v)}>
    <span aria-hidden="true" class="sample-${key}"></span>${labels[i]}
  </button>`,
    )
    .join('');
}
export const displaySettings = () => `<div class="display-options">
    <fieldset><legend>${tr('外观', 'Appearance')}</legend><div class="mode-options">
    ${choices('mode', looks, [tr('明亮', 'Light'), tr('夜间', 'Dark'), tr('跟随系统', 'System')])}
    </div></fieldset>
    <fieldset class="font-picker"><legend>${tr('阅读字号', 'Text size')}</legend>
      <div class="size-options">${choices('size', scales, [tr('标准', 'Standard'), tr('舒适', 'Relaxed'), tr('大字', 'Large')])}</div>
    </fieldset>
  </div>`;

export function bindDisplay(dialog, signal) {
  const group = dialog.querySelector('.display-options');
  listen(
    'appearance',
    ({ mode, size }) => {
      for (const el of all('button', group))
        el.setAttribute('aria-pressed', String(el.dataset.mode === mode || el.dataset.size === size));
    },
    signal,
  );
  delegate(
    group,
    'click',
    '[data-mode],[data-size]',
    (el) => {
      if (el.dataset.mode) setAppearance({ mode: el.dataset.mode });
      else setAppearance({ size: el.dataset.size });
    },
    signal,
  );
}

export function readingSettings() {
  const { dialog, signal } = modal(
    tr('阅读设置', 'Reading settings'),
    `
    ${displaySettings()}
    <div class="reading-sample">
      <p class="story-text">${tr('书页里，藏着许多新世界。', 'Each page opens a new world.', 'Each page opens a new world.')}</p>
      ${dual() ? '<p class="translation">书页里，藏着许多新世界。</p>' : ''}
    </div>
    <div class="dialog-actions">${btn(tr('完成', 'Done'), 'Check', 'data-close', 'main')}</div>`,
  );
  bindDisplay(dialog, signal);
}
