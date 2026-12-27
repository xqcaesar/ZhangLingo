import { state, listen } from './state.js';
import { tr, locale, dateLabel, full, short, en } from './i18n.js';
import {
  $,
  scene,
  btn,
  small,
  segment,
  esc,
  label,
  icon,
  search,
  blank,
  replace,
  delegate,
  errorView,
  loading,
  picked,
  warn,
} from './ui.js';
import { cstDay, addDays, monthGrid, monthStart, moveMonth } from './schedule.js';
import {
  composer,
  bindComposer,
  kinds,
  confirmDelete,
  openEditor,
  openTrash,
  updateTask,
  dueLabel,
} from './taskEditor.js';

let lastCreated = '',
  filter = 'all',
  query = '',
  showDone = false,
  pickedDay = '',
  month = '',
  searching = false;
const folded = new Set();
const dayOf = (row) => row.dueAt?.slice(0, 10) || '';
const byId = (id) => state.tasks?.tasks.find((t) => t.id === id);
const iconFor = { todo: 'List', event: 'CalendarDays', goal: 'Crosshair' };
function taskKind(kind) {
  return kinds().find(([k]) => k === kind)?.[1] || '';
}
function groupNames() {
  return [
    ['overdue', tr('已逾期', 'Overdue')],
    ['today', tr('今天', 'Today')],
    ['tomorrow', tr('明天', 'Tomorrow')],
    ['next', tr('之后', 'Upcoming')],
    ['any', tr('未定日期', 'No date')],
    ['done', tr('已完成', 'Completed')],
  ];
}
function group(row) {
  if (row.done) return 'done';
  if (row.overdue) return 'overdue';
  const day = dayOf(row);
  if (!day) return 'any';
  if (day === cstDay()) return 'today';
  if (day === addDays(cstDay(), 1)) return 'tomorrow';
  return 'next';
}
function remaining(row) {
  if (!row.dueAt || row.done) return '';
  const s = Math.abs(row.remainingSec || 0);
  const count = Math.max(1, Math.ceil(s / 60));
  const duration =
    s >= 86400 ? Math.ceil(s / 86400) + tr(' 天', 'd') : s >= 3600 ? short(s) : count + tr(' 分钟', 'm');
  if (row.overdue) return tr('逾期 ' + duration, duration + ' overdue');
  return row.dueSoon ? tr(duration + '后', 'In ' + duration) : '';
}
function due(row) {
  if (!row.dueAt) return '';
  const [, time] = row.dueAt.split('T');
  const same = ['today', 'tomorrow'].includes(group(row));
  const date = same ? time?.slice(0, 5) || tr('全天', 'All day') : dueLabel(row.dueAt);
  return `<div class="due num" title="${esc(dueLabel(row.dueAt, true))}">
    <time datetime="${esc(row.dueAt)}">${esc(date)}</time><span>${esc(remaining(row))}</span></div>`;
}
function taskMarkup(row) {
  const id = esc(row.id),
    goal = row.kind === 'goal';
  const overdue = row.overdue && !row.done;
  const shift = !row.done && row.snoozeUntil && Date.parse(row.snoozeUntil) > Date.now();
  const metadata = [];
  if (row.repeat === 'daily' || row.repeat === 'weekly')
    metadata.push(`${icon('RefreshCw')}${row.repeat === 'daily' ? tr('每天', 'Daily') : tr('每周', 'Weekly')}`);
  if (goal && row.effectiveCheckinDays && !row.done) {
    const d = row.effectiveCheckinDays;
    const gap = d < 1 ? Math.round(d * 24) + tr(' 小时', 'h') : d + tr(' 天', 'd');
    metadata.push(tr('每 ' + gap + ' 回访', 'Check in every ' + gap));
  }
  if (shift) metadata.push(`${icon('Bell')}${esc(full(row.snoozeUntil))}`);
  const progress = goal ? Math.max(0, Math.min(100, Number(row.progress) || 0)) : 0;
  const title = esc(row.title);
  const caption = tr('编辑', 'Edit') + ' ' + row.title;
  const done = row.done ? tr('恢复', 'Reopen') : tr('完成', 'Complete');
  const ops = `<div class="task-ops row">
    ${!row.done && row.dueAt ? small(shift ? 'BellOff' : 'Bell', shift ? tr('取消延后', 'Cancel snooze') : tr('30 分钟后提醒', 'Remind in 30 min'), `data-task-snooze="${id}" data-focus="alarm-${id}"`) : ''}
    ${small('SlidersHorizontal', tr('编辑', 'Edit'), `data-task-edit="${id}" data-focus="edit-${id}"`)}
    ${small('Trash2', tr('删除', 'Delete'), `data-task-del="${id}" data-focus="delete-${id}"`, 'danger')}
    </div>`;
  return `<article class="task-row ${row.done ? 'complete' : overdue ? 'overdue' : row.dueSoon ? 'soon' : ''}" data-task-id="${id}">
    <button class="tickbox" type="button" data-task-toggle="${id}" data-focus="done-${id}"
      role="checkbox" aria-checked="${!!row.done}" ${label(done + ' ' + row.title)}>${icon('Check')}</button>
    <div class="task-copy">
      <button class="task-title" data-task-edit="${id}" data-focus="title-${id}" aria-label="${esc(caption)}">${title}</button>
      ${row.notes ? `<p dir="auto">${esc(row.notes)}</p>` : ''}
      <div class="task-meta"><span class="kind-${goal ? 'goal' : row.kind === 'event' ? 'event' : 'todo'}">${icon(iconFor[row.kind] || 'List')}${taskKind(row.kind)}</span>
      ${metadata.map((s) => `<span>${s}</span>`).join('')}</div>
      ${
        goal
          ? `<div class="goal-progress row"><div class="progress"><i style="width:${progress}%"></i></div>
        <span>${progress}%</span>${row.done ? '' : `<button data-task-bump="${id}" data-focus="bump-${id}" ${label(tr('推进 20 个百分点', 'Advance 20 points'))}>+20%</button>`}</div>`
          : ''
      }
    </div>
    <div class="task-right">${due(row)}${ops}</div>
  </article>`;
}

function matching(rows) {
  const q = query.toLowerCase().trim();
  return rows.filter(
    (r) =>
      (filter === 'all' || filter === r.kind) &&
      (!pickedDay || pickedDay === dayOf(r)) &&
      (showDone || !r.done) &&
      (!q || [r.title, r.notes, r.dueAt, taskKind(r.kind)].join(' ').toLowerCase().includes(q)),
  );
}
function listMarkup(data) {
  const rows = matching(data.tasks);
  if (!rows.length) {
    const filtered = query || filter !== 'all' || pickedDay;
    const action = filtered ? btn(tr('查看全部', 'View all'), 'RotateCcw', 'id="resetTasks"') : '';
    return blank(
      filtered ? tr('没有匹配的事项', 'No matching tasks') : tr('暂时没有待办', 'Nothing pending'),
      filtered ? '' : tr('按 N 快速添加下一件事。', 'Press N to add a task.'),
      action,
      'CheckCheck',
    );
  }
  return groupNames()
    .map(([key, name]) => {
      const items = rows.filter((row) => group(row) === key);
      if (!items.length) return '';
      const collapsed = folded.has(key);
      return `<section class="task-group group-${key}">
        <h2><button type="button" data-fold="${key}" aria-controls="list-${key}" aria-expanded="${!collapsed}" data-focus="fold-${key}">
          ${icon('ChevronDown')}${name}<span class="count">${items.length}</span>
          ${['today', 'tomorrow'].includes(key) ? `<span class="task-day">${esc(dateLabel(dayOf(items[0]), false, true))}</span>` : ''}
        </button></h2>
        <div class="surface" id="list-${key}" ${collapsed ? 'hidden' : ''}>${items.map(taskMarkup).join('')}</div></section>`;
    })
    .join('');
}

function calendar(data) {
  const today = cstDay();
  const heading = new Date(month + 'T12:00:00').toLocaleString(locale(), { year: 'numeric', month: 'long' });
  const counts = new Map();
  for (const row of data.tasks) {
    if (row.done || !row.dueAt) continue;
    const day = dayOf(row);
    if (!counts.has(day)) counts.set(day, []);
    counts.get(day).push(row);
  }
  const start = monthStart(month);
  const days = monthGrid(start)
    .map((day) => {
      const rows = counts.get(day) || [];
      const spots = [...new Set(rows.map((r) => (r.overdue ? 'due' : r.kind)))].slice(0, 3);
      const description =
        dateLabel(day, true, true) + ' · ' + tr(rows.length + ' 项待办', rows.length + ' pending');
      return `<button data-day="${day}" data-focus="day-${day}" class="${monthStart(day) !== start ? 'adjacent' : ''}"
      ${today === day ? 'aria-current="date"' : ''} ${picked(pickedDay === day)} ${label(description)}>
      ${Number(day.slice(-2))}<span>${spots.map((k) => `<i class="kind-${esc(k)}"></i>`).join('')}</span></button>`;
    })
    .join('');
  const labels = en() ? ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'] : [...'一二三四五六日'];
  const tasks = pickedDay
    ? counts.get(pickedDay) || []
    : data.tasks.filter((r) => r.dueAt && !r.done && !r.overdue).slice(0, 3);
  return `<div class="surface calendar">
    <div class="spread"><h2>${esc(heading)}</h2><div class="row">
      ${small('ChevronLeft', tr('上月', 'Previous month'), 'id="prevMonth"')}
      ${btn(tr('今天', 'Today'), '', 'id="thisMonth"', 'text mini')}
      ${small('ChevronRight', tr('下月', 'Next month'), 'id="nextMonth"')}</div></div>
    <div class="month-grid">${labels.map((d) => `<span>${d}</span>`).join('')}${days}</div>
    <div class="calendar-key">${kinds()
      .map(([k, name]) => `<span><i class="kind-${k}"></i>${name}</span>`)
      .join('')}</div>
    </div>
    <section class="surface agenda">
      <div class="spread"><h2>${pickedDay ? esc(dateLabel(pickedDay, false, true)) : tr('接下来', 'Up next')}</h2>
        ${pickedDay ? small('Plus', tr('添加到当天', 'Add for this day'), 'id="addOnDay"') : ''}</div>
      ${
        tasks
          .map(
            (
              row,
            ) => `<button class="agenda-row kind-${esc(row.kind)}" data-task-edit="${esc(row.id)}" data-focus="agenda-${esc(row.id)}">
        <i class="dot"></i><span class="fill ellipsis">${esc(row.title)}</span>
        <time>${esc(dueLabel(row.dueAt))}</time></button>`,
          )
          .join('') || `<p class="hint">${tr('暂无安排', 'Nothing scheduled')}</p>`
      }
    </section>`;
}

function toolbar() {
  const row = $('taskToolbarWrap');
  replace(
    row,
    `${segment(tr('事项类型', 'Task type'), 'tfilter', [['all', tr('全部', 'All')], ...kinds()], filter)}
    <div class="row task-actions">
      ${small('Search', tr('搜索清单 (/)', 'Search tasks (/)'), `id="taskSearchBtn" aria-expanded="${searching}"`, searching ? 'on' : '')}
      ${small('CheckCheck', showDone ? tr('隐藏已完成', 'Hide completed') : tr('显示已完成', 'Show completed'), `id="toggleDoneTasks" ${picked(showDone)}`, showDone ? 'on' : '')}
      ${small('Trash2', tr('最近删除', 'Recently deleted'), 'id="trashTasks"')}
    </div>`,
  );
  $('taskSearchBox').hidden = !searching;
  const target = $('dayScope');
  target.hidden = !pickedDay;
  if (pickedDay)
    target.innerHTML = `${btn(dueLabel(pickedDay, true), 'X', 'id="clearDay"', 'soft mini')}
    ${btn(tr('添加到当天', 'Add on this day'), 'Plus', 'id="addForDay"', 'text mini')}`;
}
function update() {
  const data = state.tasks;
  if (!data) return;
  $('taskDate').innerHTML = icon('CalendarDays') + esc(dateLabel(cstDay(), true, true));
  $('taskStatLine').innerHTML = [
    [data.activeCount, tr('进行中', 'Open')],
    [data.urgentCount, tr('临期或逾期', 'Due or late')],
    [data.doneCount, tr('已完成', 'Done')],
  ]
    .map(([value, text]) => `<span><b>${Number(value)}</b>${text}</span>`)
    .join('');
  if (data.createdId && data.createdId !== lastCreated) {
    lastCreated = data.createdId;
    const created = byId(data.createdId);
    if (created && !matching([created]).length) {
      filter = 'all';
      query = pickedDay = $('taskSearch').value = '';
      toolbar();
    }
    if (created) folded.delete(group(created));
  }
  replace($('taskListWrap'), listMarkup(data));
  replace($('schedule'), calendar(data));
}
function draw() {
  month = month || monthStart(cstDay());
  $('reading').innerHTML = `<div class="sheet task-sheet">
    <div class="hero">
      <div class="hero-copy">
        <div class="kicker" id="taskDate">${icon('CalendarDays')}${esc(dateLabel(cstDay(), true, true))}</div>
        <h1>${tr('清单与日程', 'Tasks & schedule')}</h1>
        <div class="task-stats" id="taskStatLine"></div>
      </div>
      ${scene('tasks')}
    </div>
    ${composer()}
    <div class="task-layout">
      <section class="list-pane">
        <div id="taskToolbarWrap" class="spread"></div>
        <div id="taskSearchBox" class="row">${search('taskSearch', tr('搜索标题、备注或日期', 'Search titles, notes or dates'), query)}
          ${small('X', tr('关闭搜索', 'Close search'), 'id="taskSearchEnd"')}</div>
        <div id="dayScope" class="row" hidden></div>
        <div id="taskListWrap">${loading()}</div>
      </section>
      <aside id="schedule" aria-label="${tr('日历', 'Calendar')}"></aside>
    </div></div>`;
  bindComposer();
  toolbar();
  update();
}
function showSearch(on) {
  searching = on;
  if (!on) {
    query = $('taskSearch').value = '';
    if (state.tasks) replace($('taskListWrap'), listMarkup(state.tasks));
  }
  toolbar();
  $(on ? 'taskSearch' : 'taskSearchBtn').focus();
}
function handleAction(button) {
  const { tfilter, fold, day, taskDel, taskEdit, taskSnooze, taskBump, taskToggle } = button.dataset;
  const id = taskDel || taskEdit || taskSnooze || taskBump || taskToggle;
  const name = button.id;
  if (name === 'taskSearchBtn' || name === 'taskSearchEnd') {
    showSearch(name === 'taskSearchBtn' && !searching);
    return;
  }
  if (name === 'trashTasks') {
    openTrash();
    return;
  }
  if (id) {
    const row = byId(id);
    if (!row) return;
    if (taskDel) {
      confirmDelete(row);
      return;
    }
    if (taskEdit) {
      openEditor(row);
      return;
    }
    let patch;
    if (taskSnooze)
      patch =
        row.snoozeUntil && Date.parse(row.snoozeUntil) > Date.now()
          ? { dismissPrompt: true, cancelSnooze: true }
          : { snoozeMinutes: 30 };
    else if (taskBump)
      patch = row.progress >= 80 ? { done: true } : { progress: Math.min(100, Number(row.progress || 0) + 20) };
    else patch = { done: !row.done };
    button.disabled = true;
    updateTask(row, patch).finally(() => {
      button.disabled = false;
    });
    return;
  }
  if (name === 'addOnDay' || name === 'addForDay') {
    openEditor({ title: '', kind: 'todo', dueAt: pickedDay });
    return;
  }
  if (tfilter) filter = tfilter;
  else if (fold) {
    if (folded.has(fold)) folded.delete(fold);
    else folded.add(fold);
  } else if (day) {
    pickedDay = pickedDay === day ? '' : day;
    month = monthStart(day);
  } else if (name === 'clearDay') pickedDay = '';
  else if (name === 'prevMonth' || name === 'nextMonth') month = moveMonth(month, name === 'prevMonth' ? -1 : 1);
  else if (name === 'thisMonth') {
    month = monthStart(cstDay());
    pickedDay = '';
  } else if (name === 'toggleDoneTasks') showDone = !showDone;
  else if (name === 'resetTasks') {
    pickedDay = '';
    filter = 'all';
    query = $('taskSearch').value = '';
  } else return;
  toolbar();
  update();
  if (day && innerWidth < 850) $('taskToolbarWrap').scrollIntoView({ block: 'start' });
}
export function tasksView(signal, target) {
  draw();
  listen(
    'tasks',
    () => {
      update();
      // Resolve a reminder against the new snapshot, never an editor's stale cache.
      if (target) {
        const row = byId(target);
        target = null;
        if (row && !$('dialog').open) openEditor(row);
        else if (!row) warn(tr('这条任务已不存在', 'This task is no longer available.'));
      }
    },
    signal,
  );
  listen(
    'failed',
    ({ key }) => {
      if (key === 'tasks' && !state.tasks) $('taskListWrap').innerHTML = errorView();
    },
    signal,
  );
  delegate($('reading'), 'click', 'button', handleAction, signal);
  const searchInput = (event) => {
    if (event.isComposing || !state.tasks) return;
    query = $('taskSearch').value;
    replace($('taskListWrap'), listMarkup(state.tasks));
  };
  $('taskSearch').oninput = $('taskSearch').oncompositionend = searchInput;
  document.addEventListener(
    'keydown',
    (e) => {
      if ($('dialog').open || e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === 'Escape' && searching) {
        showSearch(false);
        return;
      }
      if (e.target.matches('input,select,textarea')) return;
      if (e.key === '/') {
        e.preventDefault();
        showSearch(true);
      }
      if (e.key.toLowerCase() === 'n') {
        e.preventDefault();
        $('taskNewTitle').focus();
      }
    },
    { signal },
  );
}
