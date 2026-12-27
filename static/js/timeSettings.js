import { get, post } from './api.js';
import { tr, short } from './i18n.js';
import { state } from './state.js';
import { refresh } from './sync.js';
import { $, modal, closeModal, btn, icon, options, toast, report } from './ui.js';

function intervals(values, scale, current) {
  const items = values.map((n) => [n, n ? short(n * scale) : tr('关闭', 'Off')]);
  // A legacy LiteTime interval remains valid when editing the other setting.
  if (!values.includes(current)) items.push([current, short(current * scale)]);
  return options(items, current);
}
export async function timeSettings() {
  const title = tr('轻时设置', 'Screen time settings');
  let d = state.time;
  if (!d) {
    const { signal } = modal(title, `<p role="status">${tr('正在读取设置…', 'Loading settings…')}</p>`, {
      theme: 'time',
    });
    try {
      d = await get('screentime');
      if (signal.aborted || !$('dialog').open) return;
    } catch (error) {
      if (!signal.aborted) {
        closeModal();
        report(error);
      }
      return;
    }
  }
  const { config } = d;
  modal(
    title,
    `<form id="timeForm">
    <div class="group">
      <label class="setting"><span>${tr('休息提醒', 'Rest interval')}
        <span class="hint">${tr('连续使用达到设定时长后提醒休息。', 'Receive a reminder after this much continuous use.')}</span></span>
        <select id="restInterval">${intervals([30, 45, 60, 90, 0], 60, config.remindMinutes)}</select></label>
      <label class="setting"><span>${tr('自动暂停', 'Idle timeout')}
        <span class="hint">${tr('无键鼠操作达到此时长后暂停统计。锁屏始终暂停。', 'Pause after this long without input. Locking always pauses tracking.')}</span></span>
        <select id="idleTimeout">${intervals([180, 300, 600, 0], 1, config.idleThresholdSec)}</select></label>
    </div>
    <div class="group time-info">
      <h3>${tr('后台运行', 'Background activity')}</h3>
      <p>${tr('关掉窗口后，轻时在托盘继续统计。彻底退出会保存记录并停止所有提醒。', 'Closing the window keeps tracking active in the tray. Quitting saves your records and stops all reminders.')}</p>
      <p class="hint">${tr('已记录 ', 'Recorded ')}${d.daysCount}${tr(' 天', ' days')} · ${short(d.totalAllTimeSec)}
         · ${tr('后台内存', 'Service memory')} ${Number(d.ramMB).toFixed(1)} MB</p>
    </div>
    <div class="dialog-actions">
      ${btn(tr('彻底退出', 'Quit'), 'Power', 'data-quit', 'text danger')}
      <span class="fill"></span>
      ${btn(tr('取消', 'Cancel'), '', 'data-close')}
      <button type="submit" class="btn main" id="saveTimeCfg">${icon('Check')}${tr('保存', 'Save')}</button>
    </div>
  </form>`,
    { theme: 'time' },
  );
  $('timeForm').onsubmit = async (e) => {
    e.preventDefault();
    const patch = {
      remindMinutes: Number($('restInterval').value),
      idleThresholdSec: Number($('idleTimeout').value),
    };
    for (const key of Object.keys(patch)) if (patch[key] === config[key]) delete patch[key];
    if (!Object.keys(patch).length) {
      closeModal();
      return;
    }
    const submit = $('saveTimeCfg');
    submit.disabled = true;
    try {
      const { config } = await post('screentime/config', patch);
      if (state.time) state.time.config = config;
      if (submit.isConnected) closeModal();
      toast(tr('轻时设置已保存', 'Screen time settings saved'));
      if (state.page === 'time') refresh('time');
    } catch (error) {
      submit.disabled = false;
      report(error);
    }
  };
}
