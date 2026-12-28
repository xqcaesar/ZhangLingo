import {
  $,
  icon,
  small,
  all,
  setText,
  link,
  btn,
  options,
  modal,
  closeModal,
  toggle,
  search,
  delegate,
  toast,
  report,
} from './ui.js';
import { state, prefs, changePrefs, listen, reduceMotion } from './state.js';
import { tr, age, short, full, sourceName } from './i18n.js';
import { activePage } from './navigation.js';
import { post } from './api.js';
import { refresh, shutdown } from './sync.js';
import { playSfx } from './effects.js';
import { bindDisplay, displaySettings, readingSettings } from './readingTools.js';
import { timeSettings } from './timeSettings.js';

export function statusBar() {
  $('status').innerHTML =
    `<button id="sources"><i class="dot live" id="pulse"></i><span id="sourceText"></span></button>
  <i class="line"></i><span id="scan"></span>${small('RefreshCw', tr('刷新信源', 'Refresh sources'), 'id="refresh" data-refresh')}
  <a href="#time">${icon('Clock')}<span id="summary"></span></a>
  <i class="line"></i><a id="nextBrief" href="#brief">${icon('Newspaper')}${tr('每日简报', 'Daily brief')} 10:00${icon('ChevronRight')}</a>
  ${small('CircleHelp', tr('快捷键 (?)', 'Shortcuts (?)'), 'id="shortcuts"')}`;
}
export function status() {
  const { health, options, checked, success, scanning } = state.data;
  const n = health.filter((r) => r.ok).length;
  const current = n > 0 && Date.now() - Date.parse(success) < 3600000;
  const online = health.length
    ? tr(n + '/' + health.length + ' 路信源', n + '/' + health.length + ' sources')
    : tr('等待信源', 'Waiting');
  setText('sourceText', state.online ? online : state.ready ? tr('离线', 'Offline') : tr('连接中…', 'Connecting…'));
  $('pulse').className = 'dot ' + (state.online && current && n * 2 >= health.length ? 'live' : 'off');
  const timestamp = success || checked;
  const message =
    !n && checked
      ? tr('显示缓存', 'Cached stories')
      : timestamp
        ? tr(age(timestamp) + '更新', 'Updated ' + age(timestamp).toLowerCase())
        : tr('等待更新', 'Waiting');
  setText('scan', scanning ? tr('正在刷新…', 'Refreshing…') : message);
  $('sources').title =
    tr('查看信源状态', 'Source status') + (success ? ' · ' + tr('上次成功 ', 'Last success ') + full(success) : '');
  $('refresh').classList.toggle('spin', !!scanning);
  $('alerts').classList.toggle('active', !!options.alerts);
  setText(
    'summary',
    tr('轻时', 'Screen time') + ' ' + (state.summary ? short(state.summary.activeSec, true) : '—'),
  );
  for (const node of all('time[data-date]')) node.textContent = age(node.dataset.date);
  activePage();
}

async function scanNow() {
  if (state.data.scanning) return;
  try {
    const result = await post('check');
    if (result.cooldown) {
      toast(
        tr('刚刚更新过，' + result.cooldown + ' 秒后再试', 'Updated recently. Retry in ' + result.cooldown + 's.'),
        { icon: 'Clock' },
      );
      refresh();
    } else {
      state.data.scanning = true;
      status();
      setTimeout(() => {
        if (!document.hidden && state.data.scanning) refresh();
      }, 2500);
    }
  } catch (error) {
    report(error);
  }
}
export function quitModal() {
  modal(
    tr('彻底退出 ZhangLingo？', 'Quit ZhangLingo?'),
    `<p>${tr(
      '退出会保存使用记录，停止轻时统计和所有桌面提醒。只想收起窗口，可以直接点窗口右上角的关闭按钮。',
      'Quitting saves your records and stops tracking and reminders. Close just the window to keep them running in the tray.',
    )}</p><div class="dialog-actions">
    ${btn(tr('取消', 'Cancel'), '', 'id="cancelQuit"')}
    ${btn(tr('彻底退出', 'Quit'), 'Power', 'id="confirmQuit"', 'danger')}
    </div>`,
    { theme: 'map', compact: true, focus: '#cancelQuit' },
  );
  $('cancelQuit').onclick = closeModal;
  $('confirmQuit').onclick = async (e) => {
    const button = e.currentTarget;
    button.disabled = true;
    try {
      await post('shutdown');
      shutdown();
      setTimeout(() => window.close(), 600);
    } catch (error) {
      button.disabled = false;
      report(error);
    }
  };
}
function sourceResult(row) {
  if (row.ok) return Number(row.count || 0) + tr(' 条', ' items');
  const error = row.error || '';
  const retry = /^Retry in (\d+)s$/.exec(error);
  if (retry) return tr('稍后重试', 'Retry pending');
  if (error === 'HTTP 429') return tr('请求限流', 'Rate limited');
  if (/^HTTP \d{3}$/.test(error)) return error;
  if (error === 'Timeout') return tr('连接超时', 'Timeout');
  if (error === 'No dated entries') return tr('暂无带时间的条目', 'Missing dates');
  if (error.startsWith('Network')) return tr('连接失败', 'Connection failed');
  if (error === 'Unreadable feed') return tr('未能解析', 'Unreadable feed');
  return tr('暂不可用', 'Unavailable');
}
function sourceModal() {
  const { dialog, signal } = modal(
    tr('信源状态', 'Source status'),
    `<div id="sourceOverview"></div><div class="toolbar">${search('sourceSearch', tr('搜索信源', 'Find a source'))}
    <label class="row"><input type="checkbox" id="failedOnly">${tr('只看异常', 'Issues only')}</label></div>
    <div id="sourceList"></div>`,
    { wide: true, theme: 'map' },
  );
  function render() {
    if (!dialog.contains($('sourceList'))) return;
    const { health, checked, interval, socialCount, authCount } = state.data;
    const n = health.filter((r) => r.ok).length;
    const mins = Math.max(
      0,
      Math.ceil(((Date.parse(checked) || 0) + (interval || 1800) * 1000 - Date.now()) / 60000),
    );
    $('sourceOverview').innerHTML =
      `<h3>${tr(n + ' / ' + health.length + ' 路可用', n + ' of ' + health.length + ' available')} · ${full(checked)}</h3>
      <p class="hint">${tr(
        '社交热点 ' +
          (socialCount || 0) +
          ' 条，媒体报道 ' +
          (authCount || 0) +
          ' 条。约 ' +
          mins +
          ' 分钟后再次检查。',
        (socialCount || 0) +
          ' social stories and ' +
          (authCount || 0) +
          ' reports. Next check in about ' +
          mins +
          ' min.',
      )}</p>`;
    const q = $('sourceSearch').value.trim().toLowerCase();
    const shown = health.filter(
      (r) => (!$('failedOnly').checked || !r.ok) && (r.name + ' ' + sourceName(r.name)).toLowerCase().includes(q),
    );
    const social = (row) => row.sourceType === 'social' || /Baidu Hot|Toutiao Hot/.test(row.name);
    function group(heading, rows) {
      if (!rows.length) return '';
      return `<div class="group"><h3>${heading} · ${rows.length}</h3>${rows
        .map(
          (row) => `<div class="source-row spread">
          ${link(row.url, sourceName(row.name))}
          <span class="${row.ok ? '' : 'error'}">${sourceResult(row)}${!row.ok && row.lastSuccess ? `<small>${tr('上次成功 ', 'Last success ')}${age(row.lastSuccess)}</small>` : ''}</span></div>`,
        )
        .join('')}</div>`;
    }
    $('sourceList').innerHTML =
      group(tr('社交与热搜', 'Social & trends'), shown.filter(social)) +
        group(
          tr('媒体与地震预警', 'Press & seismic alerts'),
          shown.filter((r) => !social(r)),
        ) || `<p class="hint">${tr('没有符合条件的信源', 'No matching sources')}</p>`;
  }
  render();
  dialog.addEventListener('input', render, { signal });
  listen('news', render, signal);
}
function alertModal() {
  const { dialog, signal } = modal(
    tr('桌面提醒', 'Desktop reminders'),
    `<div class="group">
      ${toggle(
        tr('重大突发快讯', 'Breaking news'),
        'breakingOn',
        !!state.data.options.alerts,
        tr('仅推送新收录的重大事件，开启时会显示一张预览。', 'Only new critical events. Enabling shows a preview.'),
      )}
    </div><div class="group">
      <h3>${tr('预览提醒卡片', 'Preview a reminder')}</h3>
      <p class="hint">${tr('预览不会改变清单和使用记录。', 'Previews do not change tasks or usage data.')}</p>
      <div class="actions" style="margin-top:14px">${[
        ['rest', tr('护眼休息', 'Rest'), 'Clock'],
        ['event', tr('课程会议', 'Events'), 'CalendarDays'],
        ['goal', tr('长期回访', 'Goals'), 'CheckCircle2'],
        ['breaking', tr('突发快讯', 'News'), 'Radio'],
      ]
        .map(([id, title, img]) => btn(title, img, `data-preview="${id}"`, 'mini'))
        .join('')}</div>
    </div>
    <div class="dialog-actions">
      <a href="#tasks" data-close class="link">${tr('管理清单', 'Tasks')}${icon('ArrowRight')}</a>
      <button type="button" data-rest-settings class="link">${tr('休息间隔', 'Rest interval')}${icon('ArrowRight')}</button>
    </div>`,
    { theme: 'tasks' },
  );
  $('breakingOn').onchange = (e) =>
    saveToggle(e.target, 'alerts', (value) => {
      state.data.options.alerts = value;
      status();
    });
  delegate(
    dialog,
    'click',
    '[data-preview]',
    async (button) => {
      button.disabled = true;
      try {
        await post('popup/preview', { kind: button.dataset.preview });
        toast(tr('已发送桌面预览', 'Preview sent to the desktop'));
      } catch (error) {
        report(error);
      } finally {
        button.disabled = false;
      }
    },
    signal,
  );
}

async function saveToggle(input, route, done) {
  const enabled = input.checked;
  input.disabled = true;
  try {
    await post(route, { enabled });
    done(enabled);
  } catch (error) {
    input.checked = !enabled;
    report(error);
  } finally {
    input.disabled = false;
  }
}

function preferences() {
  const { dialog, signal } = modal(
    tr('偏好设置', 'Preferences'),
    `${displaySettings()}<div class="group">
    <label class="setting">${tr('界面语言', 'Language')}
      <select id="langOpt">${options(
        [
          ['en', 'English'],
          ['bi', '双语'],
          ['zh', '简体中文'],
        ],
        prefs.langMode,
      )}</select></label>
    <label class="setting">${tr('朗读语速', 'Speech rate')}
      <select id="rateOpt">${options(
        [0.75, 0.9, 1, 1.15, 1.3].map((n) => [n, n + '×']),
        prefs.rate,
      )}</select></label>
    ${toggle(tr('登录 Windows 时启动', 'Start at sign-in'), 'autoStart', state.data.autostart)}
    ${toggle(tr('按键与提醒音效', 'Sound effects'), 'soundOpt', prefs.sfx)}
    ${toggle(tr('界面动效', 'Animations'), 'motionOpt', prefs.motion, reduceMotion.matches ? tr('系统已开启减少动态效果。', 'System motion reduction is active.') : '')}
    ${toggle(tr('地球经纬网', 'Globe grid'), 'gridOpt', prefs.grid)}
    ${toggle(tr('地球自动旋转', 'Auto-rotate globe'), 'spinOpt', prefs.autoSpin)}
  </div>
  <div class="group actions">
    ${btn(tr('信源状态', 'Sources'), 'Radio', 'id="sourceBtn"', 'mini')}
    ${btn(tr('立即刷新', 'Scan now'), 'RefreshCw', 'data-refresh data-close', 'mini')}
    ${btn(tr('桌面提醒', 'Alerts'), 'Bell', 'id="alertBtn"', 'mini')}
    ${btn(tr('快捷键', 'Shortcuts'), 'CircleHelp', 'data-help', 'mini')}
  </div><div class="dialog-actions">
    ${btn(tr('彻底退出', 'Quit ZhangLingo'), 'Power', 'data-quit', 'text danger')}
    ${btn(tr('完成', 'Done'), 'Check', 'data-close', 'main')}</div>`,
    { theme: 'map' },
  );
  bindDisplay(dialog, signal);
  $('langOpt').onchange = (e) => {
    changePrefs({ langMode: e.target.value });
    preferences();
    $('langOpt').focus();
  };
  $('rateOpt').onchange = (e) => changePrefs({ rate: Number(e.target.value) });
  $('autoStart').onchange = (e) =>
    saveToggle(e.target, 'autostart', (v) => {
      state.data.autostart = v;
    });
  for (const [id, name] of [
    ['soundOpt', 'sfx'],
    ['motionOpt', 'motion'],
    ['gridOpt', 'grid'],
    ['spinOpt', 'autoSpin'],
  ]) {
    dialog.querySelector('#' + id).addEventListener(
      'change',
      (e) => {
        changePrefs({ [name]: e.target.checked });
        if (name === 'sfx' && prefs.sfx) playSfx('ding');
      },
      { signal },
    );
  }
  $('sourceBtn').onclick = sourceModal;
  $('alertBtn').onclick = alertModal;
}
function shortcuts() {
  const keys = [
    [tr('打开快捷键', 'Open shortcuts'), '?'],
    [tr('搜索当前页面', 'Search this view'), '/'],
    [tr('回到列表或关闭弹窗', 'Back or close'), 'Esc'],
    [tr('热榜 · 下一条 / 上一条', 'Feed · next / previous'), 'J', 'K'],
    [tr('地球 · 放大 / 缩小', 'Globe · zoom in / out'), '+', '−'],
    [tr('地球 · 旋转（聚焦后）', 'Globe · rotate when focused'), tr('方向键', 'Arrows')],
    [tr('清单 · 快速添加', 'Tasks · quick add'), 'N'],
    [tr('闪卡 · 翻面', 'Flashcards · flip'), tr('空格', 'Space')],
    [tr('闪卡 · 上一张 / 下一张', 'Flashcards · previous / next'), '←', '→'],
    [tr('闪卡 · 熟记', 'Flashcards · mark known'), 'K', tr('回车', 'Enter')],
  ];
  modal(
    tr('操作指南', 'Controls'),
    `<p class="hint">${tr('拖动地球改变视角，滚轮或双指缩放，点标记或城市打开消息。', 'Drag to rotate, scroll or pinch to zoom, and select a pin or label to read.')}</p>
    ${keys.map(([name, ...keys]) => `<div class="setting">${name}<span class="row">${keys.map((key) => `<kbd>${key}</kbd>`).join('')}</span></div>`).join('')}`,
    { theme: 'map' },
  );
}
export function bindSettings() {
  delegate(document, 'click', 'button,a', (button) => {
    if ('close' in button.dataset) closeModal();
    if ('refresh' in button.dataset) scanNow();
    if ('restSettings' in button.dataset) timeSettings();
    if ('reading' in button.dataset) readingSettings();
    else if (button.id === 'sources') sourceModal();
    else if (button.id === 'alerts') alertModal();
    else if (button.id === 'options') preferences();
    else if (button.id === 'shortcuts' || 'help' in button.dataset) shortcuts();
    else if (button.id === 'quitBtn' || 'quit' in button.dataset) quitModal();
    else if (button.id === 'sfxBtn') {
      changePrefs({ sfx: !prefs.sfx });
      if (prefs.sfx) playSfx('ding');
      toast(prefs.sfx ? tr('音效已开启', 'Sound on') : tr('音效已关闭', 'Sound off'), {
        icon: prefs.sfx ? 'Volume2' : 'VolumeX',
      });
    }
  });
}
