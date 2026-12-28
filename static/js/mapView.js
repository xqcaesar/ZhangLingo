import { revealRows } from './motion.js';
import { isNight } from './appearance.js';
import { Globe } from '../globe.js';
import { state, prefs, changePrefs, motion, listen } from './state.js';
import { tr, headline, place, dual } from './i18n.js';
import {
  $,
  esc,
  icon,
  small,
  btn,
  segment,
  search,
  mascot,
  blank,
  errorView,
  loading,
  all,
  delegate,
  replace,
  showTip,
  hideTip,
  warn,
} from './ui.js';
import { fresh, mix, domestic, breaking, rank } from './feed.js';
import { matches, newsRows, reportRow } from './library.js';
import { detail } from './story.js';
import { loadGlossary } from './glossary.js';
import { stopSpeech } from './speech.js';

const batch = 30;
let globe,
  shown = [],
  lookup = new Map(),
  ticker = [],
  tickerIndex = 0,
  scope = 'hot',
  query = '',
  selected = null,
  hovered = null;
let hoverText = '';
let visibleCount = batch,
  lastFocus,
  activeLang,
  wasSearch = false;
const readyToRender = () => state.page === 'map' && !state.closed;
const controls = () => `<div class="mapcontrols">
  <div>${small('Rotate3d', tr('自动旋转', 'Auto-rotate'), 'id="spinBtn"')}
    ${small('Locate', tr('回到初始视角', 'Reset view'), 'id="home"')}</div>
  <div>${small('Plus', tr('放大', 'Zoom in'), 'id="plus"')}${small('Minus', tr('缩小', 'Zoom out'), 'id="minus"')}</div>
</div>`;
const avoidControls = () => globe?.avoid(all('#ticker,.mapcontrols,#guide .mascot,#guide span,.clouds i'));
function drawChrome() {
  activeLang = prefs.langMode;
  const heading = tr('全球热榜', 'Trending', '全球热榜');
  const description = tr(
    '拖动旋转地球，滚轮缩放，点击标记查看消息',
    'Drag to rotate, scroll to zoom, click pins to read',
  );
  $('earth').setAttribute('aria-label', description);
  $('mapTools').innerHTML = `<button id="ticker" hidden></button>${controls()}
    <button id="guide" data-help title="${esc(description)}" aria-label="${tr('拖动探索 · 操作指南', 'Drag to spin · Controls')}">
      ${mascot('map')}<span>${tr('拖动探索', 'Drag to spin')}${icon('CircleHelp')}</span>
    </button>`;
  const searchTitle = tr('搜索动态 (/)', 'Search (/)');
  $('wireHead').innerHTML = `<div class="feed-title spread">
      <h1>${heading}${dual() ? '<span>Trending</span>' : ''}</h1>
      <button class="row" type="button" id="searchBtn" aria-controls="searchbox" aria-keyshortcuts="/" aria-label="${searchTitle}" title="${searchTitle}">${icon('Search')}<span>${tr('搜索', 'Search')}</span><kbd>/</kbd></button>
    </div>
    <div id="searchbox" class="row" hidden>${search('query', tr('搜索标题、地点或平台', 'Search news, places or sources'), query)}
      ${small('X', tr('关闭搜索', 'Close search'), 'id="endSearch"')}</div>
    ${segment(
      tr('热榜范围', 'Region'),
      'scope',
      [
        ['hot', tr('热门', 'Hot', '热门 Hot')],
        ['china', tr('国内', 'China', '国内 China')],
        ['world', tr('海外', 'Global', '海外 Global')],
      ],
      scope,
      'scope',
    )}`;
  $('wire').setAttribute('aria-label', heading);
  searchMode(!!query || wasSearch, false);
  avoidControls();
}
function applyGlobe() {
  if (!globe) return;
  globe.setNight(isNight());
  globe.setGrid(prefs.grid);
  globe.setMotion(motion());
  globe.setAutoSpin(prefs.autoSpin);
  const spin = $('spinBtn');
  spin.setAttribute('aria-pressed', String(!!prefs.autoSpin && motion()));
  spin.classList.toggle('on', !!prefs.autoSpin && motion());
}
function hover(id, x, y) {
  if (hovered !== id) {
    hovered = id;
    const row = lookup.get(id);
    hoverText = '';
    if (row) {
      const { main, sub } = headline(row);
      hoverText = esc(main) + (sub ? `<span>${esc(sub)}</span>` : '');
    }
    const reports = $('reports');
    reports.querySelector('.highlight')?.classList.remove('highlight');
    if (row) reports.querySelector(`.report[data-id="${CSS.escape(id)}"]`)?.classList.add('highlight');
  }
  if (!hoverText || id === null) hideTip();
  else showTip($('earth'), hoverText, { x, y });
}

function initialize() {
  const root = $('world');
  root.innerHTML = `<section id="stage">
      <div class="clouds" aria-hidden="true"><i class="balloon"></i><i class="airmail"></i></div><div class="aura"></div>
      <canvas id="earth" tabindex="0"></canvas>
      <div id="mapTools"></div>
    </section>
    <section id="wire">
      <div id="wireHead"></div><div id="reports"></div>
      <div id="detail" hidden></div>
    </section>`;
  drawChrome();
  globe = new Globe($('earth'), {
    formatLabel: (item) => place(item.location, true),
    onHover: hover,
    onSelect: (id) => openStory(id, $('earth')),
  });
  avoidControls();
  $('earth').addEventListener('atlaserror', () =>
    warn(tr('地球纹理未加载，请刷新', 'Could not load the globe. Refresh to retry.')),
  );
  delegate(root, 'click', 'button', (button) => {
    const { scope: next, story } = button.dataset;
    if (next && next !== scope) {
      scope = next;
      filter(true);
      revealRows($('reports'));
      const view = { china: [31, 108, 1.46], world: [26, -15, 1.02], hot: [28, 105, 1.06] }[scope];
      globe.flyTo(...view);
    } else if (story) openStory(story, button);
    else if (button.id === 'back') back();
    else if (button.id === 'ticker') openStory(button.dataset.id, button);
    else if (button.id === 'home') globe.reset();
    else if (button.id === 'plus') globe.zoomBy(1);
    else if (button.id === 'minus') globe.zoomBy(-1);
    else if (button.id === 'spinBtn') {
      if (!motion())
        warn(tr('请先在系统和偏好设置中开启动效', 'Enable motion in your system and preferences first.'));
      else changePrefs({ autoSpin: !prefs.autoSpin });
    } else if (button.id === 'searchBtn') searchMode(true);
    else if (button.id === 'endSearch') searchMode(false);
    else if (button.id === 'clearFilters') {
      scope = 'hot';
      searchMode(false);
      filter(true);
    } else if (button.id === 'feedMore') more(true);
  });
  delegate(root, 'input', '#query', (input, e) => {
    if (!e.isComposing) {
      query = input.value;
      filter(true);
    }
  });
  delegate(root, 'compositionend', '#query', (input) => {
    query = input.value;
    filter(true);
  });
  const reports = $('reports');
  reports.addEventListener(
    'scroll',
    () => {
      if (reports.scrollTop + reports.clientHeight > reports.scrollHeight - 480) more(false);
    },
    { passive: true },
  );
  delegate(reports, 'pointerover', '.report', (node) => globe.setActive(node.dataset.id));
  delegate(reports, 'focusin', '.report', (node) => globe.setActive(node.dataset.id));
  reports.addEventListener('pointerleave', () => globe.setActive(selected?.id || null));
  reports.addEventListener('focusout', () => globe.setActive(selected?.id || null));
}
function searchMode(show, focus = true) {
  wasSearch = show;
  $('searchbox').hidden = !show;
  $('searchBtn').setAttribute('aria-expanded', String(show));
  $('wireHead').classList.toggle('searching', show);
  if (show && focus) $('query').focus();
  if (!show && focus) {
    $('searchBtn').focus();
    query = $('query').value = '';
    filter(true);
  }
}
function showTicker() {
  const target = $('ticker');
  target.hidden = !ticker.length;
  if (!ticker.length) return;
  const row = ticker[tickerIndex % ticker.length];
  const urgent = breaking(row, Date.now());
  const { main: title } = headline(row);
  target.classList.toggle('urgent', urgent);
  target.dataset.id = row.id;
  target.title = title;
  target.innerHTML = `<span class="bulletin">${icon(urgent ? 'Radio' : 'RadioTower')}${urgent ? tr('突发', 'Breaking') : tr('快讯', 'Latest')}</span>
    <span class="ellipsis">${esc(title)}</span>${icon('ChevronRight')}`;
}
function more(focus) {
  if (visibleCount >= shown.length || !$('feedMore')) return;
  const start = visibleCount;
  visibleCount += batch;
  const trigger = $('feedMore');
  const active = trigger === document.activeElement;
  trigger.insertAdjacentHTML('beforebegin', shown.slice(start, visibleCount).map(reportRow).join(''));
  if (visibleCount >= shown.length) trigger.remove();
  if (active || focus) all('[data-story]', $('reports'))[start]?.focus({ preventScroll: !focus });
}
function filter(reset = false) {
  const now = Date.now(),
    q = query.toLowerCase().trim();
  const rows = newsRows().filter(
    (r) => fresh(r, now) && (scope === 'hot' || domestic(r) === (scope === 'china')) && (!q || matches(r, q)),
  );
  const reports = $('reports');
  const top = reports.scrollTop;
  const anchor = !reset && top > 0 ? all('.report', reports).find((el) => el.offsetTop >= top) : null;
  const delta = anchor ? anchor.offsetTop - top : 0;
  shown = q ? rows.sort(rank) : mix(rows, now);
  lookup = new Map(shown.map((r) => [r.id, r]));
  hovered = null;
  ticker = rows
    .filter((r) => breaking(r, now) || r.level === 'major')
    .sort((a, b) => Number(breaking(b, now)) - Number(breaking(a, now)) || rank(a, b))
    .slice(0, 8);
  if (reset) {
    tickerIndex = 0;
    visibleCount = batch;
  }
  showTicker();
  for (const tab of all('[data-scope]', $('wireHead')))
    tab.setAttribute('aria-pressed', String(tab.dataset.scope === scope));
  if (anchor) visibleCount = Math.max(visibleCount, shown.findIndex((r) => r.id === anchor.dataset.id) + batch);
  const add =
    shown.length > visibleCount ? btn(tr('加载更多', 'Load more'), 'ChevronDown', 'id="feedMore"', 'text') : '';
  const html = shown.slice(0, visibleCount).map(reportRow).join('') + add;
  replace(
    reports,
    html ||
      (!state.ready
        ? loading()
        : !state.online
          ? errorView()
          : q || scope !== 'hot'
            ? blank(
                tr('没有匹配的动态', 'No matching stories'),
                tr('试试另一个地点、平台或关键词。', 'Try another place, source or keyword.'),
                btn(tr('重置', 'Reset'), 'RotateCcw', 'id="clearFilters"'),
                'TextSearch',
              )
            : blank(
                tr('暂无最近 24 小时的动态', 'No stories from the last 24 hours'),
                tr('可刷新信源，或阅读已保存的简报。', 'Try refreshing or open your brief.'),
                btn(tr('刷新信源', 'Refresh sources'), 'RefreshCw', 'data-refresh'),
              )),
  );
  const same = anchor && all('.report', reports).find((el) => el.dataset.id === anchor.dataset.id);
  reports.scrollTop = reset ? 0 : same ? same.offsetTop - delta : top;
  globe.setEvents(shown);
  globe.setActive(selected?.id || null);
}
function openStory(id, trigger) {
  const row = lookup.get(id) || ticker.find((r) => r.id === id) || newsRows().find((r) => r.id === id);
  if (!row) return;
  if (!selected) lastFocus = trigger;
  stopSpeech();
  hideTip();
  selected = row;
  $('wireHead').inert = true;
  $('reports').inert = true;
  const drawer = $('detail');
  drawer.hidden = false;
  drawer.innerHTML = detail(row, shown);
  drawer.scrollTop = 0;
  $('storyTitle').focus({ preventScroll: true });
  globe.focus(row.id);
  if (!state.vocab)
    loadGlossary().then((data) => {
      if (data && selected === row && readyToRender() && !drawer.querySelector('.speaking')) {
        const target = drawer.querySelector('.story');
        replace(target, extractBody(row));
      }
    });
}
function extractBody(row) {
  const temp = document.createElement('template');
  temp.innerHTML = detail(row, shown);
  return temp.content.querySelector('.story').innerHTML;
}
function back(focus = true) {
  if (!selected) return;
  stopSpeech();
  selected = null;
  $('detail').hidden = true;
  $('detail').replaceChildren();
  $('reports').inert = $('wireHead').inert = false;
  globe.setActive(null);
  if (focus) (lastFocus?.isConnected ? lastFocus : $('searchBtn')).focus({ preventScroll: true });
}
function shortcut(e) {
  if ($('dialog').open || e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.key === 'Escape') {
    if (selected) back();
    else if (wasSearch) searchMode(false);
    return;
  }
  if (e.target.matches('input,select,textarea')) return;
  if (e.key === '/') {
    back(false);
    searchMode(true);
  } else if (['+', '='].includes(e.key)) globe.zoomBy(1);
  else if (e.key === '-') globe.zoomBy(-1);
  else if (e.key === 'j' || e.key === 'k') {
    const delta = e.key === 'j' ? 1 : -1;
    const id = selected?.id || document.activeElement.closest('.report')?.dataset.id;
    const i = shown.findIndex((r) => r.id === id);
    const next = i < 0 ? 0 : Math.max(0, Math.min(shown.length - 1, i + delta));
    if (next >= visibleCount) more(false);
    const button = all('[data-story]', $('reports'))[next];
    if (!button) return;
    button.closest('.report').scrollIntoView({ block: 'nearest' });
    if (selected) {
      lastFocus = button;
      openStory(button.dataset.story, button);
    } else button.focus({ preventScroll: true });
  } else if (e.target === $('earth') && e.key.startsWith('Arrow')) {
    const dir = { ArrowUp: [12, 0], ArrowDown: [-12, 0], ArrowLeft: [0, -15], ArrowRight: [0, 15] }[e.key];
    if (dir) globe.rotate(...dir);
  } else return;
  e.preventDefault();
}
export function mapView(signal, target) {
  function openTarget() {
    if (!target || !state.data.now) return;
    const id = target;
    target = null;
    if (newsRows().some((r) => r.id === id)) openStory(id, $('earth'));
    else warn(tr('这条快讯已过期', 'This alert has expired.'));
  }
  if (!globe) initialize();
  else if (activeLang !== prefs.langMode) drawChrome();
  globe.setVisible(true);
  applyGlobe();
  filter();
  if (selected) $('detail').innerHTML = detail(selected, shown);
  openTarget();
  listen(
    'news',
    () => {
      filter();
      if (selected && lookup.has(selected.id) && !$('detail').querySelector('.speaking')) {
        selected = lookup.get(selected.id);
        replace($('detail'), detail(selected, shown));
      }
      openTarget();
    },
    signal,
  );
  listen(
    'failed',
    ({ key }) => {
      if (key === 'news' && !shown.length) filter();
    },
    signal,
  );
  listen('prefs', applyGlobe, signal);
  listen('appearance', applyGlobe, signal);
  listen(
    'minute',
    () => {
      if (shown.some((s) => !fresh(s, Date.now()))) filter();
    },
    signal,
  );
  let ticks = 0;
  listen(
    'tick',
    () => {
      if (++ticks % 10 || !motion() || selected || $('ticker').matches(':hover,:focus')) return;
      tickerIndex++;
      showTicker();
    },
    signal,
  );
  document.addEventListener('keydown', shortcut, { signal });
  signal.addEventListener('abort', () => {
    globe.setVisible(false);
    if (state.page !== 'map') back(false);
  });
}
