import { state, listen } from './state.js';
import { post } from './api.js';
import { mutate } from './sync.js';
import { tr, en } from './i18n.js';
import { $, esc, btn, small, mascot, report, toast, delegate, replace } from './ui.js';
import { playSfx } from './effects.js';

// Only show one card at a time. Collapsing the dock is independent of dismissing a reminder.
let collapsedFor = '',
  signature = '';
function alerts() {
  const rest = state.data.restAlert;
  return [
    ...(rest ? [{ id: 'rest', kind: 'time', pendingPrompt: rest }] : []),
    ...(state.data.tasksSummary?.pendingAlerts || []),
  ];
}
const tag = (row) => row.id + row.pendingPrompt.at;
function render() {
  const dock = $('reminderDock'),
    items = alerts();
  dock.hidden = !items.length || state.closed;
  if (dock.hidden) {
    signature = '';
    dock.replaceChildren();
    return;
  }
  const [first] = items;
  const { pendingPrompt: msg, kind } = first;
  const marker = tag(first);
  const collapsed = collapsedFor === marker;
  const sig = [marker, first.revision, items.length, collapsed, document.documentElement.lang].join('/');
  if (sig === signature) return;
  signature = sig;
  const total = tr(items.length + ' 条提醒', items.length + (items.length === 1 ? ' reminder' : ' reminders'));
  dock.setAttribute('aria-label', total);
  if (collapsed) {
    replace(dock, btn(total, 'BellRing', 'id="dockOpen" data-rem="expand"', 'mini'));
    return;
  }
  const rest = kind === 'time',
    goal = kind === 'goal';
  const title = en() ? msg.titleEn || (rest ? 'Rest reminder' : 'Reminder') : msg.title;
  const text = msg.subject || (en() ? msg.messageEn || first.title : msg.message);
  const detail = en() ? msg.detailEn : msg.detail;
  const actions = rest
    ? btn(tr('知道了', 'Dismiss'), 'Check', 'data-rem="dismiss"', 'main mini') +
      btn(tr('查看轻时', 'Screen time'), 'Clock', 'data-rem="time"', 'mini')
    : btn(
        goal ? tr('更新进展', 'Progress') : tr('完成', 'Done'),
        goal ? 'Activity' : 'Check',
        goal ? 'data-rem="edit"' : 'data-rem="done"',
        'main mini',
      ) +
      btn(tr('30 分钟后', 'Snooze 30m'), 'Clock', 'data-rem="later"', 'mini') +
      btn(tr('忽略', 'Dismiss'), '', 'data-rem="dismiss"', 'text mini');
  replace(
    dock,
    `<div class="dock-card" data-theme="${rest ? 'time' : goal ? 'words' : 'tasks'}">
    <div class="row">${mascot(rest ? 'time' : goal ? 'words' : 'tasks')}
      <div class="fill" role="status"><span class="hint">${esc(title)}${items.length > 1 ? ' · ' + total : ''}</span>
      <h3>${esc(text)}</h3>${detail ? `<p>${esc(detail)}</p>` : ''} </div>
      ${small('Minus', tr('收起提醒', 'Minimize reminders'), 'data-rem="collapse"')}</div>
    <div class="actions">${actions}</div></div>`,
  );
}
export function bindReminders() {
  listen('status', render);
  delegate($('reminderDock'), 'click', '[data-rem]', async (button) => {
    const first = alerts()[0];
    if (!first) return;
    const action = button.dataset.rem;
    if (['expand', 'collapse', 'edit'].includes(action)) {
      collapsedFor = action === 'expand' ? '' : tag(first);
      render();
      if (action === 'edit') location.hash = 'tasks?edit=' + encodeURIComponent(first.id);
      return;
    }
    if (button.disabled) return;
    button.disabled = true;
    try {
      if (first.id === 'rest') {
        await post('rest/dismiss');
        if (state.data.restAlert === first.pendingPrompt) state.data.restAlert = null;
        if (action === 'time') location.hash = 'time';
        render();
      } else {
        const patch = { done: { done: true }, later: { snoozeMinutes: 30 }, dismiss: { dismissPrompt: true } }[
          action
        ];
        await mutate('tasks', 'tasks/update', { id: first.id, revision: first.revision, ...patch });
        if (action === 'done') playSfx('ding');
        if (action === 'later') toast(tr('30 分钟后再次提醒', 'Snoozed for 30 minutes'));
      }
    } catch (error) {
      report(error);
    } finally {
      button.disabled = false;
    }
  });
}
