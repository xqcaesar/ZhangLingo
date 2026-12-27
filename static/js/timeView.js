import { state, listen } from './state.js';
import { tr, dateLabel, short, clock } from './i18n.js';
import { post } from './api.js';
import { elapsed, refresh } from './sync.js';
import { appName, categories, donut, dial, trend, heatmap } from './timeCharts.js';
import { timeSettings } from './timeSettings.js';
import {
  $,
  all,
  esc,
  icon,
  small,
  label,
  options,
  scene,
  btn,
  segment,
  search,
  replace,
  delegate,
  setText,
  showTip,
  hideTip,
  blank,
  toast,
  report,
  errorView,
} from './ui.js';

let range = 7,
  radial = 'categories',
  category = '',
  query = '',
  limit = 12;
let renderedDate = '',
  deferApps = false;
const onPage = () => state.page === 'time' && !state.closed;

function datePicker(d) {
  const days = d.availableDates;
  const i = days.indexOf(d.selectedDate);
  const go = (day, name, img) => small(img, name, `data-st-date="${esc(day)}" ${!day ? 'disabled' : ''}`);
  const labels = days.map((day) => [
    day,
    day === d.today ? tr('今天', 'Today') + ' · ' + dateLabel(day) : dateLabel(day, true),
  ]);
  return `<div class="time-date row">
      ${go(days[i + 1], tr('前一天', 'Previous day'), 'ChevronLeft')}
      <select id="stDateSel" ${label(tr('选择日期', 'Choose date'))}>${options(labels, d.selectedDate)}</select>
      ${go(days[i - 1], tr('后一天', 'Next day'), 'ChevronRight')}</div>
      ${d.isToday ? '' : btn(tr('今天', 'Today'), '', `data-st-date="${esc(d.today)}"`, 'text mini')}`;
}
function shell(d) {
  return `<div class="sheet time-sheet">
    <div class="hero">
      <div class="hero-copy">
        <div class="time-title row">
          <h1 class="kicker">${icon('Clock')}<span id="timeTitle"></span></h1>
          <span class="time-now row" id="timeNow"><i class="dot"></i><span id="timeApp" class="ellipsis"></span></span>
        </div>
        <div class="duration num" id="stLiveClock" role="timer"></div>
        <div class="time-stats row">
          <span id="timeSession"></span><span id="timeIdle"></span><span id="timeDelta"></span>
        </div>
        <div class="actions time-actions">
          <div class="row" id="timePicker">${datePicker(d)}</div>
          ${btn(tr('设置', 'Settings'), 'SlidersHorizontal', 'id="timePrefs"', 'mini')}
          <a class="btn mini text" href="/api/screentime/export.csv" download>${icon('Download')}${tr('导出 CSV', 'Export CSV')}</a>
        </div>
      </div>
      ${scene('time')}
    </div>
    <p id="timeIssue" role="alert" hidden></p>
    <div class="time-charts surface">
      <section class="time-panel split">
        <div class="panel-head spread">
          <h2>${tr('时长分布', 'Breakdown')}</h2>
          ${segment(
            tr('查看方式', 'Chart type'),
            'radial',
            [
              ['categories', tr('分类', 'Categories')],
              ['hourly', tr('24 时', '24 hours')],
            ],
            radial,
          )}
        </div>
        <div id="breakdown"></div>
      </section>
      <section class="time-panel timeline">
        <div class="panel-head spread">
          <h2>${tr('每日趋势', 'Daily trend')}</h2>
          ${segment(
            tr('时间范围', 'Time range'),
            'range',
            [
              ['7', tr('7 天', '7 days')],
              ['14', tr('14 天', '14 days')],
            ],
            String(range),
          )}
        </div>
        <div id="trend"></div>
      </section>
      <div id="heatmap"></div>
    </div>
    <section class="surface time-panel apps">
      <div class="panel-head spread">
        <h2 class="row">${tr('应用排行', 'Applications')}<span class="count" id="appCount"></span></h2>
        ${search('stSearchInput', tr('搜索应用或进程', 'Find an app'), query)}
      </div>
      <div id="appFilters"></div>
      <div id="stAppListWrap"></div>
    </section>
    <div class="usage-meta spread hint"><span id="usageTotal"></span><span id="usageMemory"></span></div>
  </div>`;
}

function syncClock() {
  const d = state.time;
  if (!d || !$('stLiveClock')) return;
  const live = d.isToday && state.summary?.today === d.selectedDate;
  const s = live ? state.summary : d;
  const dt = live ? elapsed() : 0;
  const active = s.activeSec + dt;
  setText('stLiveClock', clock(active));
  setText('timeSession', tr('本次连续 ', 'Session ') + short(s.sessionSec + dt));
  setText('timeIdle', tr('空闲 ', 'Idle ') + short(s.idleSec ?? d.idleSec));
  const delta = d.avg7Sec ? Math.round(((active - d.avg7Sec) * 100) / d.avg7Sec) : 0;
  setText('timeDelta', tr('较前 7 天均值 ', 'vs 7-day avg ') + (delta > 0 ? '+' : '') + delta + '%');
  $('timeNow').hidden = $('timeSession').hidden = !d.isToday;
  $('timeDelta').hidden = !d.avg7Sec || d.avg7Days === 0;
  if (d.isToday) {
    const paused = !state.online || s.isIdle || s.isLocked;
    const text = !state.online
      ? tr('未连接', 'Offline')
      : s.isLocked
        ? tr('已锁屏', 'Locked')
        : s.isIdle
          ? tr('已暂停', 'Paused')
          : appName(s.fgApp) || tr('记录中', 'Active');
    $('timeNow').classList.toggle('paused', !!paused);
    setText('timeApp', text);
    $('timeApp').title = text;
  }
  $('timeIssue').hidden = !(s.saveError || d.saveError);
  if (!$('timeIssue').hidden)
    setText(
      'timeIssue',
      tr(
        '使用记录暂时无法写入，后台会自动重试。请检查剩余磁盘空间和目录权限。',
        'Saving failed. Automatic retries are active. Check disk space and folder permissions.',
      ),
    );
}

function renderBreakdown() {
  replace($('breakdown'), radial === 'categories' ? donut(state.time, category) : dial(state.time));
  for (const el of all('[data-radial]')) el.setAttribute('aria-pressed', el.dataset.radial === radial);
}
function renderTrend(animate = false) {
  replace($('trend'), trend(state.time, range, animate));
  for (const el of all('[data-range]')) el.setAttribute('aria-pressed', +el.dataset.range === range);
}
function renderFilters() {
  const choices = [['', tr('全部', 'All')], ...categories().map(([id, name]) => [id, name.split(' · ')[0]])];
  replace(
    $('appFilters'),
    segment(tr('筛选分类', 'Filter by category'), 'filter-cat', choices, category, 'category-filter'),
  );
}
function renderApps() {
  if (!$('stAppListWrap')) return;
  const q = query.trim().toLowerCase();
  const d = state.time;
  const rows = d.apps.filter(
    (a) =>
      (!category || a.category === category) &&
      (!q || [a.name, appName(a.name, a.exe), a.exe].join(' ').toLowerCase().includes(q)),
  );
  setText('appCount', rows.length);
  deferApps = false;
  const cats = categories();
  if (!rows.length) {
    const action = query || category ? btn(tr('重置筛选', 'Clear filters'), 'RotateCcw', 'id="resetApps"') : '';
    const title = d.apps.length
      ? tr('没有匹配的应用', 'No matching applications')
      : tr('这一天没有应用明细', 'No app details recorded on this day');
    replace($('stAppListWrap'), blank(title, '', action, 'Grid2x2'));
    return;
  }
  const markup = rows
    .slice(0, limit)
    .map((row, index) => {
      const name = appName(row.name, row.exe),
        color = cats.find((c) => c[0] === row.category)?.[2] || '#7388a5';
      const src = '/api/app-icon?exe=' + encodeURIComponent(row.exe);
      const text = tr('设置应用分类', 'Change category') + ' · ' + name;
      const pct = Math.max(0, Math.min(100, row.pct || 0));
      return `<li class="app-row" style="--cat:${color}">
      <span class="app-rank">${index + 1}</span>
      <img src="${src}" loading="lazy" width="34" height="34" alt="">
      <div class="app-data">
        <b class="ellipsis" title="${esc(name + ' · ' + row.exe)}">${esc(name)}</b>
        <div class="progress"><i style="width:${pct}%"></i></div>
      </div>
      <div class="app-time num" title="${clock(row.sec)}"><b>${short(row.sec, true)}</b>
        <span>${row.sec && !pct ? '&lt;0.1' : pct.toFixed(1)}%</span></div>
      <label class="app-category"><i class="dot"></i>
        <select data-classify="${esc(row.exe)}" data-focus="cat-${esc(row.exe)}" ${label(text)}>
          ${options(
            cats.map(([id, title]) => [id, id === 'dev' ? tr('研发', 'Dev') : title.split(' · ')[0]]),
            row.category,
          )}</select>
      </label>
    </li>`;
    })
    .join('');
  const more = rows.length > limit ? btn(tr('查看更多', 'Show more'), 'ChevronDown', 'id="moreApps"', 'text') : '';
  replace($('stAppListWrap'), `<ol class="app-list">${markup}</ol>${more}`);
}

function draw(force = false) {
  if (!onPage() || !state.time) return;
  const root = $('reading'),
    d = state.time;
  const first = force || !$('stLiveClock');
  const changed = renderedDate !== d.selectedDate;
  if (first) root.innerHTML = shell(d);
  else if (changed) replace($('timePicker'), datePicker(d));
  if (changed) {
    limit = 12;
    hideTip();
  }
  renderedDate = d.selectedDate;
  setText(
    'timeTitle',
    d.isToday
      ? tr('今日屏幕使用时间', 'Screen time today')
      : tr('屏幕使用时间', 'Screen time') + ' · ' + dateLabel(d.selectedDate, true),
  );
  syncClock();
  // Keep an open native menu, a hovered chart and an active input method undisturbed.
  if (first || changed || !$('breakdown').matches(':hover,:focus-within')) renderBreakdown();
  if (first || changed || !$('trend').matches(':hover,:focus-within')) renderTrend(first);
  if (first || changed || !$('heatmap').matches(':hover,:focus-within')) replace($('heatmap'), heatmap(d));
  if (first || changed) renderFilters();
  if (!changed && document.activeElement?.matches('[data-classify]')) deferApps = true;
  else renderApps();
  setText(
    'usageTotal',
    tr('累计记录 ' + d.daysCount + ' 天，活跃 ', d.daysCount + ' days tracked · Active ') +
      short(d.totalAllTimeSec),
  );
  setText('usageMemory', tr('后台内存 ', 'Service memory ') + Number(d.ramMB).toFixed(1) + ' MB');
}

function filterApps(value) {
  category = value;
  limit = 12;
  hideTip();
  renderFilters();
  renderBreakdown();
  renderApps();
}
async function classify(el) {
  el.disabled = true;
  hideTip();
  try {
    await post('screentime/category', { exe: el.dataset.classify, category: el.value });
    toast(tr('应用分类已更新', 'Category updated'));
    if (onPage()) await refresh('time');
  } catch (error) {
    report(error);
    if (onPage()) renderApps();
  } finally {
    el.disabled = false;
  }
}
function chooseDay(day) {
  if (!day || day === state.time.selectedDate) return;
  hideTip();
  refresh('time', day === state.time.today ? '' : day);
}
function click(el) {
  const d = el.dataset;
  if (el.getAttribute('aria-disabled') === 'true') return;
  if (d.stDate) chooseDay(d.stDate);
  else if (d.range) {
    range = Number(d.range);
    renderTrend(true);
  } else if (d.radial) {
    radial = d.radial;
    hideTip();
    renderBreakdown();
  } else if (d.cat || d.slice) {
    const c = d.cat || d.slice;
    filterApps(c === category ? '' : c);
  } else if (d.filterCat !== undefined) filterApps(d.filterCat);
  else if (el.id === 'timePrefs') timeSettings();
  else if (el.id === 'resetApps') {
    query = $('stSearchInput').value = '';
    filterApps('');
  } else if (el.id === 'moreApps') {
    limit += 20;
    renderApps();
  }
}
export function timeView(signal) {
  const root = $('reading');
  draw(true);
  listen('tick', syncClock, signal);
  listen('summary', syncClock, signal);
  listen('time', () => draw(), signal);
  listen(
    'failed',
    ({ key, error }) => {
      if (key !== 'time') return;
      if (!state.time) root.innerHTML = errorView();
      else {
        if ($('stDateSel')) $('stDateSel').value = state.time.selectedDate;
        report(error);
      }
    },
    signal,
  );
  delegate(root, 'click', 'button,[data-slice]', click, signal);
  delegate(
    root,
    'change',
    '#stDateSel,[data-classify]',
    (el) => (el.id === 'stDateSel' ? chooseDay(el.value) : classify(el)),
    signal,
  );
  delegate(
    root,
    'focusout',
    '[data-classify]',
    () => {
      if (deferApps)
        requestAnimationFrame(() => {
          if (!signal.aborted && deferApps && !document.activeElement?.matches('[data-classify]')) renderApps();
        });
    },
    signal,
  );
  const searchApps = (el, e) => {
    if (e.isComposing || el.value === query) return;
    query = el.value;
    limit = 12;
    renderApps();
  };
  delegate(root, 'input', '#stSearchInput', searchApps, signal);
  delegate(root, 'compositionend', '#stSearchInput', searchApps, signal);
  for (const event of ['pointerover', 'focusin'])
    delegate(
      root,
      event,
      '[data-hint]',
      (el) => {
        const [head, ...detail] = el.dataset.hint.split(' · ');
        showTip(el, esc(head) + (detail.length ? '<span>' + esc(detail.join(' · ')) + '</span>' : ''));
      },
      signal,
    );
  for (const event of ['pointerout', 'focusout']) delegate(root, event, '[data-hint]', hideTip, signal);
  root.addEventListener('scroll', hideTip, { signal, passive: true });
  window.addEventListener('resize', hideTip, { signal, passive: true });
  document.addEventListener(
    'keydown',
    (e) => {
      if (
        e.key !== '/' ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        e.isComposing ||
        $('dialog').open ||
        e.target.matches('input,textarea,select,[contenteditable]')
      )
        return;
      e.preventDefault();
      $('stSearchInput')?.focus();
    },
    { signal },
  );
}
