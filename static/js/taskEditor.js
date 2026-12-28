import { tr, dateLabel, full } from './i18n.js';
import { state } from './state.js';
import { $, btn, modal, closeModal, esc, label, options, toast, warn, report, setText, icon } from './ui.js';
import { mutate, refresh } from './sync.js';
import { playSfx } from './effects.js';
import { addDays, cstDay, parseTask } from './schedule.js';

export const kinds = () => [
  ['todo', tr('待办', 'To-do')],
  ['event', tr('课程会议', 'Events')],
  ['goal', tr('长期目标', 'Goals')],
];
const repeats = () => [
  ['none', tr('不重复', 'None')],
  ['daily', tr('每天', 'Daily')],
  ['weekly', tr('每周', 'Weekly')],
];
const ref = (row) => ({ id: row.id, revision: row.revision });
export function dueLabel(value, week = false) {
  if (!value) return tr('设置时间', 'Set date');
  const [day, time] = value.split('T');
  return dateLabel(day, day.slice(0, 4) !== cstDay().slice(0, 4), week) + (time ? ' ' + time.slice(0, 5) : '');
}

export async function restoreTask(id) {
  try {
    await mutate('tasks', 'tasks/restore', { id });
    playSfx('ding');
    toast(tr('事项已恢复', 'Task restored'));
    return true;
  } catch (error) {
    report(error);
    return false;
  }
}
export function openTrash() {
  const list = state.tasks?.deletedTasks || [];
  const { dialog } = modal(
    tr('最近删除', 'Recently deleted'),
    `
    <p class="hint">${tr('删除的事项会保留 7 天。', 'Deleted tasks are kept for seven days.')}</p>
    ${
      list
        .map(
          (
            row,
          ) => `<div class="trash-item spread"><div class="fill"><strong class="break">${esc(row.title)}</strong>
      <span class="hint">${esc(full(row.deletedAt))}</span></div>
      ${btn(tr('恢复', 'Restore'), 'RotateCcw', `data-restore="${esc(row.id)}"`, 'mini')}</div>`,
        )
        .join('') || `<p class="trash-item">${tr('最近没有删除的事项', 'No recently deleted tasks.')}</p>`
    }`,
    { theme: 'tasks' },
  );
  for (const el of dialog.querySelectorAll('[data-restore]'))
    el.onclick = async () => {
      el.disabled = true;
      if ((await restoreTask(el.dataset.restore)) && el.isConnected) {
        if (state.tasks.deletedTasks.length) openTrash();
        else closeModal();
      }
      el.disabled = false;
    };
}
export function confirmDelete(row) {
  modal(
    tr('移到最近删除？', 'Move to recently deleted?'),
    `
    <p class="break"><strong>${esc(row.title)}</strong></p>
    <p class="hint">${tr('可以在 7 天内恢复。', 'You can restore it within 7 days.')}</p>
    <div class="dialog-actions">${btn(tr('取消', 'Cancel'), '', 'data-close id="cancelDelete"')}
    ${btn(tr('确认删除', 'Delete'), 'Trash2', 'id="confirmDelete"', 'danger')}</div>`,
    { theme: 'tasks', compact: true, focus: '#cancelDelete' },
  );
  $('confirmDelete').onclick = async (e) => {
    const button = e.currentTarget;
    button.disabled = true;
    try {
      await mutate('tasks', 'tasks/delete', ref(row));
      if (button.isConnected) closeModal();
      toast(tr('已移到最近删除', 'Task deleted'), {
        label: tr('撤销删除', 'Undo'),
        run: () => restoreTask(row.id),
      });
    } catch (error) {
      button.disabled = false;
      report(error);
    }
  };
}
export async function updateTask(row, patch) {
  try {
    const data = await mutate('tasks', 'tasks/update', { ...ref(row), ...patch });
    if (patch.done) {
      playSfx('ding');
      const after = data.tasks.find((t) => t.id === row.id);
      if (after && !after.done) toast(tr('已顺延到 ', 'Next due ') + dueLabel(after.dueAt));
      else
        toast(
          tr('已完成', 'Completed'),
          after ? { label: tr('撤销', 'Undo'), run: () => updateTask(after, { done: false }) } : undefined,
        );
    } else if (patch.done === false) toast(tr('已恢复为进行中', 'Reopened'));
    else if (patch.snoozeMinutes) toast(tr('30 分钟后再次提醒', 'Snoozed for 30 minutes'));
    else if (patch.cancelSnooze) toast(tr('已取消延后提醒', 'Snooze cancelled'));
    return true;
  } catch (error) {
    report(error);
    return false;
  }
}

let draft = { raw: '', kind: '', ignore: false };
let creating = false;
function preview() {
  const guess = draft.ignore ? null : parseTask(draft.raw);
  return {
    ...(guess || { title: draft.raw.trim(), notes: '', repeat: 'none', dueAt: '' }),
    kind: draft.kind || guess?.kind || 'todo',
  };
}
async function add(row) {
  if (creating) return false;
  const old = { ...draft };
  creating = true;
  try {
    await mutate('tasks', 'tasks', row);
    if (draft.raw === old.raw && draft.kind === old.kind && draft.ignore === old.ignore) {
      draft = { raw: '', kind: '', ignore: false };
      if ($('taskQuickForm')) {
        $('taskNewTitle').value = '';
        updatePreview();
      }
    }
    playSfx('ding');
    toast(tr('已加入清单', 'Task added'));
    return true;
  } catch (error) {
    report(error);
    return false;
  } finally {
    creating = false;
  }
}

function showGoalFields() {
  $('goalFields').hidden = $('edTaskKind').value !== 'goal';
}

export function openEditor(row, focusDate = false) {
  const create = !row.id;
  const [day, time] = (row.dueAt || '').split('T');
  const goal = row.kind === 'goal';
  const { dialog } = modal(
    create ? tr('添加事项', 'New task') : tr('编辑事项', 'Edit task'),
    `
    <form id="taskEditor">
      <label class="field">${tr('事项名称', 'Task')}
        <input type="text" id="edTaskTitle" value="${esc(row.title)}" maxlength="180" autocomplete="off" required>
      </label>
      <div class="editor-grid">
        <label class="field">${tr('类型', 'Type')}<select id="edTaskKind">${options(kinds(), row.kind)}</select></label>
        <label class="field">${tr('重复', 'Repeat')}<select id="edTaskRep">${options(repeats(), row.repeat || 'none')}</select></label>
        <label class="field">${tr('日期', 'Date')}
          <input id="edTaskDue" type="date" value="${esc(day)}" min="1971-01-01" max="9998-12-31"></label>
        <label class="field">${tr('时间（可选）', 'Time (optional)')}
          <input id="edTaskTime" type="time" value="${esc(time?.slice(0, 5))}"></label>
      </div>
      <div class="row date-chips">
        ${[
          [0, tr('今天', 'Today')],
          [1, tr('明天', 'Tomorrow')],
          [7, tr('一周后', 'In a week')],
          ['', tr('清除', 'Clear')],
        ]
          .map(([d, l]) => btn(l, '', `data-shift="${d}"`, 'mini text'))
          .join('')}
      </div>
      <div id="goalFields" ${goal ? '' : 'hidden'}>
        <label class="field">${tr('回访间隔（天）', 'Check-in interval (days)')}
          <input id="edTaskCad" type="number" min="0.5" max="60" step="any" placeholder="${tr('留空按截止日自动调整', 'Automatic if empty')}" value="${esc(row.checkinDays)}"></label>
        <label class="field"><span class="spread">${tr('目标进度', 'Progress')}<b id="edProgVal">${Number(row.progress || 0)}%</b></span>
          <input type="range" min="0" max="100" step="1" id="edTaskProg" value="${Number(row.progress || 0)}"></label>
      </div>
      <label class="field">${tr('备注或地点', 'Notes or location')}
        <textarea id="edTaskNotes" rows="2" maxlength="500" placeholder="${tr('教室、会议链接或最新进展', 'Room, meeting link or progress')}">${esc(row.notes)}</textarea>
      </label>
      <div id="editError" role="alert" hidden></div>
      <div class="dialog-actions">
        ${create ? '' : btn(tr('删除', 'Delete'), 'Trash2', 'id="delTaskEdit"', 'text danger')}
        ${btn(tr('取消', 'Cancel'), '', 'data-close')}
        <button class="btn main" type="submit" id="saveTaskEdit">${icon('Check')}${create ? tr('添加', 'Add') : tr('保存', 'Save')}</button>
      </div>
    </form>`,
    { focus: focusDate ? '#edTaskDue' : '#edTaskTitle', theme: goal ? 'words' : 'tasks' },
  );
  $('edTaskKind').onchange = showGoalFields;
  const progress = $('edTaskProg');
  function updateProgress() {
    const percent = progress.value + '%';
    progress.style.setProperty('--amount', percent);
    progress.setAttribute('aria-valuetext', percent);
    setText('edProgVal', percent);
  }
  progress.oninput = updateProgress;
  updateProgress();
  if (!create) $('delTaskEdit').onclick = () => confirmDelete(row);
  const dateOptions = dialog.querySelectorAll('[data-shift]');
  function reflectDate() {
    for (const option of dateOptions) {
      const shift = option.dataset.shift;
      if (shift === '') continue;
      const day = addDays(cstDay(), Number(shift));
      option.setAttribute('aria-pressed', String($('edTaskDue').value === day));
    }
  }
  reflectDate();
  $('edTaskDue').oninput = reflectDate;
  for (const button of dateOptions) {
    button.onclick = () => {
      const offset = button.dataset.shift;
      $('edTaskDue').value = offset === '' ? '' : addDays(cstDay(), Number(offset));
      if (offset === '') $('edTaskTime').value = '';
      reflectDate();
    };
  }
  $('edTaskTime').oninput = (e) => {
    if (e.target.value && !$('edTaskDue').value) $('edTaskDue').value = cstDay();
    reflectDate();
  };
  $('taskEditor').onsubmit = async (e) => {
    e.preventDefault();
    const submit = $('saveTaskEdit'),
      day = $('edTaskDue').value,
      time = $('edTaskTime').value;
    const values = {
      title: $('edTaskTitle').value.trim(),
      kind: $('edTaskKind').value,
      repeat: $('edTaskRep').value,
      dueAt: day + (time ? 'T' + time : ''),
      notes: $('edTaskNotes').value.trim(),
    };
    if (!values.title) {
      $('edTaskTitle').focus();
      return;
    }
    if (!day && (time || values.repeat !== 'none')) {
      warn(tr('指定时间或重复周期后，请选择日期', 'Choose a date for a time or repeat.'));
      $('edTaskDue').focus();
      return;
    }
    if (values.kind === 'goal') {
      values.checkinDays = $('edTaskCad').value ? Number($('edTaskCad').value) : null;
      values.progress = Number($('edTaskProg').value);
    }
    submit.disabled = true;
    try {
      if (create) {
        if (!(await add(values))) return;
      } else {
        const edits = Object.fromEntries(Object.entries(values).filter(([k, v]) => v !== row[k]));
        if (Object.keys(edits).length) await mutate('tasks', 'tasks/update', { ...ref(row), ...edits });
        toast(tr('已保存修改', 'Task saved'));
      }
      if (submit.isConnected) closeModal();
    } catch (error) {
      if (error.status === 409 && submit.isConnected) {
        await refresh('tasks');
        const current = state.tasks?.tasks.find((t) => t.id === row.id);
        if (!submit.isConnected) return;
        const problem = $('editError');
        problem.innerHTML =
          tr('其他窗口已更新此事项，草稿仍在。', 'Changed elsewhere. Your draft is still here.') +
          (current ? btn(tr('载入最新版', 'Load latest'), 'RefreshCw', 'id="newest"', 'text mini') : '');
        if (current) $('newest').onclick = () => openEditor(current);
        problem.hidden = false;
      } else report(error);
    } finally {
      submit.disabled = false;
    }
  };
}

export function composer() {
  return `<form id="taskQuickForm" class="surface">
    <div class="quick-line">
      <label class="task-entry">${icon('Plus')}
        <input type="text" id="taskNewTitle" autocomplete="off" aria-keyshortcuts="N" maxlength="180" required
          ${label(tr('快速添加事项', 'Quick add task'))} value="${esc(draft.raw)}"
          placeholder="${tr('添加事项，试试「明天 15:00 组会」', 'Add “Tomorrow 3pm meeting”')}"><kbd aria-hidden="true">N</kbd></label>
      <div class="row quick-actions">
        <select id="taskNewKind" aria-label="${tr('类型', 'Type')}">${options(kinds(), draft.kind)}</select>
        ${btn(tr('设置时间', 'Set date'), 'CalendarDays', 'id="taskNewDue"', 'text')}
        ${btn('', 'SlidersHorizontal', `id="moreTask" ${label(tr('详细设置', 'More details'))}`, 'text')}
        <button type="submit" class="btn main" id="addTask">${tr('添加', 'Add')}</button>
      </div>
    </div>
    <div id="taskPreview" hidden></div>
  </form>`;
}
function updatePreview() {
  const box = $('taskPreview');
  const row = preview();
  $('taskNewKind').value = row.kind;
  $('taskNewDue').innerHTML = icon('CalendarDays') + esc(dueLabel(row.dueAt));
  $('taskNewDue').classList.toggle('has-date', !!row.dueAt);
  box.hidden = !row.dueAt && !draft.ignore;
  const extra = [row.title, row.notes, repeats().find(([k]) => k === row.repeat && k !== 'none')?.[1]]
    .filter(Boolean)
    .join(' · ');
  box.innerHTML = draft.ignore
    ? btn(tr('重新识别时间', 'Suggest date again'), 'RotateCcw', 'data-original', 'text mini')
    : `<span class="row fill" role="status">${icon('CheckCircle2')}<span class="break">${tr('将添加 ', 'Adding ')}<strong>${esc(extra)}</strong></span></span>
    ${btn(tr('调整', 'Edit'), '', 'data-adjust', 'text mini')}${btn(tr('保留原文', 'Use original'), 'X', 'data-original', 'text mini')}`;
}
export function bindComposer() {
  updatePreview();
  const input = $('taskNewTitle');
  const type = (e) => {
    if (e.isComposing) return;
    draft.raw = input.value;
    if (!draft.raw.trim()) draft.ignore = false;
    updatePreview();
  };
  input.oninput = type;
  input.oncompositionend = type;
  $('taskNewKind').onchange = (e) => {
    draft.kind = e.target.value;
    updatePreview();
  };
  $('taskNewDue').onclick = () => openEditor(preview(), true);
  $('moreTask').onclick = () => openEditor(preview());
  $('taskPreview').onclick = (e) => {
    if (e.target.closest('[data-original]')) {
      draft.ignore = !draft.ignore;
      updatePreview();
      input.focus();
    }
    if (e.target.closest('[data-adjust]')) openEditor(preview());
  };
  $('taskQuickForm').onsubmit = async (e) => {
    e.preventDefault();
    const button = $('addTask'),
      row = preview();
    if (!row.title) {
      input.focus();
      return;
    }
    button.disabled = true;
    try {
      if ((await add(row)) && input.isConnected) input.focus();
    } finally {
      button.disabled = false;
    }
  };
}
