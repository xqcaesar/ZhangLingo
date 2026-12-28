import { tr, locale, dateLabel, en } from './i18n.js';
import { btn, small, label, esc, picked } from './ui.js';
import { cstDay, monthGrid, monthStart } from './schedule.js';
import { kinds, dueLabel } from './taskEditor.js';

export function calendar(data, month, pickedDay, cursor) {
  const today = cstDay();
  const heading = new Date(month + 'T12:00:00').toLocaleString(locale(), { year: 'numeric', month: 'long' });
  const counts = new Map();
  for (const row of data.tasks) {
    if (row.done || !row.dueAt) continue;
    const day = row.dueAt.slice(0, 10);
    if (!counts.has(day)) counts.set(day, []);
    counts.get(day).push(row);
  }
  const start = monthStart(month);
  const focusDay = [cursor, pickedDay, today, start].find((d) => d && monthStart(d) === start);
  const days = monthGrid(start)
    .map((day) => {
      const rows = counts.get(day) || [];
      const spots = [...new Set(rows.map((r) => (r.overdue ? 'due' : r.kind)))].slice(0, 3);
      const late = rows.filter((row) => row.overdue).length;
      const description =
        dateLabel(day, true, true) +
        ' · ' +
        tr(rows.length + ' 项待办', rows.length + ' pending') +
        (late ? tr('，其中 ' + late + ' 项逾期', ', ' + late + ' overdue') : '');
      return `<button data-day="${day}" tabindex="${day === focusDay ? 0 : -1}" data-focus="day-${day}" class="${monthStart(day) !== start ? 'adjacent' : ''}"
      ${today === day ? 'aria-current="date"' : ''} ${picked(pickedDay === day)} ${label(description)}>
      ${Number(day.slice(-2))}<span>${spots.map((k) => `<i class="kind-${esc(k)}"></i>`).join('')}</span></button>`;
    })
    .join('');
  const labels = en() ? ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'] : [...'一二三四五六日'];
  const tasks = pickedDay
    ? counts.get(pickedDay) || []
    : data.tasks.filter((r) => r.dueAt && !r.done && !r.overdue).slice(0, 3);
  return `<div class="surface calendar">
    <div class="spread"><h2 id="monthTitle" aria-live="polite">${esc(heading)}</h2><div class="row">
      ${small('ChevronLeft', tr('上月', 'Previous month'), 'id="prevMonth"')}
      ${btn(tr('今天', 'Today'), '', 'id="thisMonth"', 'text mini')}
      ${small('ChevronRight', tr('下月', 'Next month'), 'id="nextMonth"')}
      ${small('X', tr('收起日历', 'Close calendar'), 'id="closePlanner"')}</div></div>
    <div class="month-grid" role="group" aria-labelledby="monthTitle">${labels.map((d) => `<span>${d}</span>`).join('')}${days}</div>
    <div class="calendar-key">${[...kinds(), ['due', tr('逾期', 'Late')]]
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
        <time datetime="${esc(row.dueAt)}">${esc(dueLabel(row.dueAt))}</time></button>`,
          )
          .join('') || `<p class="hint">${tr('暂无安排', 'Nothing scheduled')}</p>`
      }
    </section>`;
}
