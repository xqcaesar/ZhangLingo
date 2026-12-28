import { tr, dateLabel, pad, short, clock, en } from './i18n.js';
import { esc, picked, icon } from './ui.js';

export const categories = () => [
  ['dev', tr('研发', 'Development', '研发 · Dev'), '#239ee6'],
  ['study', tr('学习', 'Study', '学习 · Study'), '#20bca3'],
  ['social', tr('社交', 'Social', '社交 · Social'), '#9976ee'],
  ['media', tr('娱乐', 'Media', '娱乐 · Media'), '#ffa840'],
  ['system', tr('工具', 'Tools', '工具 · Tools'), '#8495af'],
];
const appNames = {
  微信: 'WeChat',
  企业微信: 'WeCom',
  腾讯会议: 'Tencent Meeting',
  钉钉: 'DingTalk',
  资源管理器: 'Explorer',
  文件资源管理器: 'File Explorer',
  'Windows 资源管理器': 'Windows Explorer',
  记事本: 'Notepad',
  设置: 'Settings',
  任务管理器: 'Task Manager',
  计算器: 'Calculator',
  照片: 'Photos',
  截图工具: 'Snipping Tool',
  画图: 'Paint',
  终端: 'Terminal',
  搜索: 'Search',
  网易云音乐: 'NetEase Music',
  哔哩哔哩: 'Bilibili',
  百度网盘: 'Baidu Cloud',
};
export function appName(name = '', exe = '') {
  if (!en()) return name || exe;
  const fallback = /[\u3400-\u9fff]/.test(name) && exe ? exe.replace(/\.exe$/i, '') : name || exe;
  return Object.hasOwn(appNames, name) ? appNames[name] : fallback;
}
function shareData(data) {
  const rows = categories()
    .map(([id, name, color]) => ({ id, name, color, sec: data.categories[id] || 0 }))
    .sort((a, b) => b.sec - a.sec);
  const total = rows.reduce((n, r) => n + r.sec, 0);
  return { total, rows: rows.map((r) => ({ ...r, pct: total ? (100 * r.sec) / total : 0 })) };
}
const percentage = (n) => (n && n < 1 ? '<1%' : Math.round(n) + '%');
const chartReadout = (id, text, caption) =>
  `data-point="${id}" data-value="${esc(text)}" data-caption="${esc(caption)}"`;
const categoryPoint = (entry) => chartReadout(entry.id, clock(entry.sec), percentage(entry.pct));
const ringTitle = (value, caption) =>
  `<div class="ring-title" aria-hidden="true" data-value="${esc(value)}" data-caption="${esc(caption)}"><b>${esc(value)}</b><span>${esc(caption)}</span></div>`;
export function donut(data, filter) {
  const { total, rows } = shareData(data);
  const visible = rows.filter((c) => c.sec);
  let offset = 0;
  const arcs = visible
    .map((c) => {
      const gap = visible.length > 1 ? Math.min(0.55, c.pct / 3) : 0;
      const dash = c.pct - gap;
      const segment = `<circle r="73" cx="100" cy="100" pathLength="100" fill="none" stroke-width="23"
      stroke="${c.color}" stroke-dasharray="${dash} ${100 - dash}" stroke-dashoffset="-${offset + gap / 2}"
      data-slice="${c.id}" ${categoryPoint(c)}/>`;
      offset += c.pct;
      return segment;
    })
    .join('');
  const active = rows.find((c) => c.id === filter);
  return `<div class="split-body">
    <div class="ring">
      <svg aria-hidden="true" viewBox="0 0 200 200">
        <circle r="73" cx="100" cy="100" fill="none" stroke="var(--wash)" stroke-width="22"/>
        <g transform="rotate(-90 100 100)">${arcs}</g>
      </svg>
      ${ringTitle(total ? short(active?.sec ?? total, true) : '—', active ? percentage(active.pct) : tr('应用用时', 'App time'))}
    </div>
    <div class="cat-legend" role="group" aria-label="${tr('按分类筛选应用', 'Filter apps by category')}">
    ${rows
      .map(
        (
          c,
        ) => `<button data-cat="${c.id}" ${categoryPoint(c)} data-focus="legend-${c.id}" ${picked(c.id === filter)}
        aria-description="${esc(clock(c.sec))}" style="--cat:${c.color}">
      <span class="cat-label ellipsis"><i class="dot"></i>${c.name}</span>
      <b>${short(c.sec, true)}</b><span class="cat-share">${esc(percentage(c.pct))}</span>
    </button>`,
      )
      .join('')}</div>
    </div>`;
}
function polar(hour, r) {
  const theta = (hour * Math.PI) / 12;
  return [110 + Math.sin(theta) * r, 110 - Math.cos(theta) * r];
}
const hourName = (h) => pad(h) + ':00 – ' + pad(h + 1) + ':00';
export function dial(data) {
  const hours = data.hourly || [];
  const top = hours
    .filter((h) => h.sec > 0)
    .sort((a, b) => b.sec - a.sec)
    .slice(0, 4);
  if (!top.length)
    return `<div class="blank no-usage">${icon('Clock')}<p>${tr('这一天没有分时记录。', 'No hourly data was recorded on this day.')}</p></div>`;
  const hourPoint = (entry) => chartReadout(entry.hour, pad(entry.hour) + ':00', short(entry.sec, true));
  const face = hours
    .map((row) => {
      const { hour, sec } = row;
      const r = Math.min(1, sec / 3600);
      const [x, y] = polar(hour, 102);
      const caption = hourName(hour) + ' · ' + short(sec) + (row.topApp ? ' · ' + appName(row.topApp) : '');
      return `<g transform="rotate(${hour * 15 + 7.5} 110 110)" data-hint="${esc(caption)}" ${hourPoint(row)} tabindex="${hour === top[0].hour ? 0 : -1}" role="img"
        data-focus="hour-${hour}" aria-label="${esc(caption)}">
        <rect x="104.5" y="21" width="11" height="41" rx="5.5" fill="var(--dial-bg)"/>
        ${sec ? `<rect x="104.5" y="${62 - Math.max(5, r * 41)}" width="11" height="${Math.max(5, r * 41)}" rx="5.5" fill="${r > 0.7 ? 'var(--hour-peak)' : r > 0.35 ? 'var(--hour-mid)' : 'var(--hour-low)'}"/>` : ''}
      </g>
      ${hour % 3 === 0 ? `<text x="${x}" y="${y}" text-anchor="middle" dominant-baseline="central">${pad(hour)}</text>` : ''}`;
    })
    .join('');
  return `<div class="split-body">
    <div class="dial ring">
      <svg viewBox="0 0 220 220" data-chart-keys role="group" aria-label="${tr('分时活跃时长', 'Time active by hour')}">${face}</svg>
      ${ringTitle(pad(top[0].hour) + ':00', tr('最活跃', 'Peak hour'))}
    </div>
    <div class="hour-list"><h3>${tr('活跃时段', 'Top hours')}</h3>${top
      .map(
        (h) => `<div class="spread" ${hourPoint(h)}>
        <div class="fill">${hourName(h.hour)}
        <small class="ellipsis">${esc(appName(h.topApp))}</small></div><b>${short(h.sec, true)}</b></div>`,
      )
      .join('')}
    </div>
    </div>`;
}

function dayHint(day) {
  return (
    dateLabel(day.date, true, true) +
    ' · ' +
    (day.recorded === false
      ? tr('无记录', 'No data')
      : tr('活跃 ', 'Active ') +
        short(day.activeSec) +
        (day.idleSec ? tr(' · 空闲 ', ' · Idle ') + short(day.idleSec) : ''))
  );
}
// A chart gets one tab stop, initially the selected day or the latest day
// when exploring a date outside the heatmap.
const chartCursor = (rows, selected) => (rows.some((row) => row.date === selected) ? selected : rows.at(-1)?.date);
function dayAttrs(day, selected, prefix, display, cursor) {
  const label = esc(dayHint(day));
  return `data-st-date="${esc(day.date)}" tabindex="${cursor === day.date ? 0 : -1}" aria-label="${esc(display)} · ${label}" data-hint="${label}"
      data-focus="${prefix}-${esc(day.date)}" ${picked(day.date === selected)} ${day.recorded === false ? 'aria-disabled="true"' : ''}`;
}
export function axis(days, average) {
  const hours = Math.max(1, ...days.map((d) => d.activeSec / 3600), average / 3600);
  const step = [1, 2, 3, 4, 5, 6].find((n) => n * 4 >= hours) || Math.ceil(hours / 4);
  const max = step * 4 * 3600;
  const ticks = [0, step, 2 * step, 3 * step, 4 * step];
  const pct = (value) => Math.min(100, Math.max(0, (value * 100) / max)).toFixed(2) + '%';
  return { max, ticks, pct };
}
export function trend(data, range, animate) {
  const recent = data.days30.slice(-range);
  const rows =
    recent.some((d) => d.date === data.selectedDate) || !data.trend14?.length ? recent : data.trend14.slice(-range);
  const avg = data.avg7Days === 0 ? 0 : data.avg7Sec;
  const cursor = chartCursor(rows, data.selectedDate);
  const { ticks, pct } = axis(rows, avg);
  const grids = ticks
    .map((h, i) => `<div class="y-line" style="bottom:${i * 25}%" aria-hidden="true"><span>${h}h</span></div>`)
    .join('');
  const bars = rows
    .map((d, i) => {
      const hours = d.activeSec / 3600;
      const label = range === 7 ? d.date.slice(5).replace('-', '/') : d.date.slice(8);
      const value = hours >= 1 ? hours.toFixed(1) + 'h' : short(d.activeSec, true);
      return `<button class="bar-slot" style="--amt:${pct(d.activeSec)};--delay:${i * 20}ms"
         ${dayAttrs(d, data.selectedDate, 'bar', (d.activeSec && range === 7 ? value + ' ' : '') + label, cursor)}>
      ${d.activeSec ? `<i class="day-bar"></i>${range === 7 ? `<span class="bar-value">${value}</span>` : ''}` : ''}
      <span class="bar-day">${label}</span>
      </button>`;
    })
    .join('');
  const averageLabel = tr('前 7 天均值', '7-day avg') + ' ' + (avg ? short(avg, true) : '—');
  const explanation = tr(
    '选中日期前 7 天中有使用记录的日均时长',
    'Average of active days in the seven days before the selected date',
  );
  return `<div class="chart-meta spread">
    <span>${dateLabel(rows[0].date)} – ${dateLabel(rows.at(-1).date)}</span>
    <span class="avg-key${avg ? '' : ' unavailable'}" title="${explanation}">${averageLabel}</span></div>
    <div class="chart ${animate ? 'grow' : ''} ${range === 14 ? 'dense' : ''}" data-chart-keys role="toolbar" aria-label="${tr('每天的活跃时长', 'Daily active time')}">
      ${grids}${avg ? `<div class="avg-line" style="bottom:${pct(avg)}"></div>` : ''}${bars}
    </div>`;
}

export function heatmap(data) {
  const rows = data.days30;
  const cursor = chartCursor(rows, data.selectedDate);
  const max = Math.max(4 * 3600, ...rows.map((d) => d.activeSec));
  return `<div class="heat-head">
    <h3>${tr('近 31 天', 'Last 31 days')}</h3><span>${tr('少', 'Less')}<i></i>${tr('多', 'More')}</span>
    </div>
    <div class="heatmap" data-chart-keys role="toolbar" aria-label="${tr('选择历史日期', 'Select a day')}">${rows
      .map((d) => {
        const level = d.activeSec ? Math.ceil((d.activeSec * 5) / max) : 0;
        return `<button ${dayAttrs(d, data.selectedDate, 'heat', d.date.slice(-2), cursor)} class="heat-${level}">${d.date.slice(-2)}</button>`;
      })
      .join('')}</div>`;
}
