import { tr, full } from './i18n.js';
import { state } from './state.js';
import { $, modal, closeModal, btn, options, checked, toggle, all, icon, toast, warn, report } from './ui.js';
import { mutate } from './sync.js';
import { domains, levels } from './wordCards.js';

export const modes = () => [
  ['auto', tr('自适应', 'Adaptive')],
  ['balanced', tr('均衡', 'Balanced')],
  ['hard', tr('进阶', 'Advanced')],
  ['extreme', tr('前沿', 'Frontier')],
  ['custom', tr('自定义', 'Custom')],
];
const hints = () => {
  const p = state.vocab.profile;
  return {
    auto:
      tr('根据各领域的熟记情况调整难度。当前推荐配比 ', 'Adjusted by domain. Current target mix ') +
      [1, 2, 3].map((l) => 'L' + l + ' ' + p.weights[l] + '%').join(' · '),
    balanced: 'L1 20%   ·   L2 50%   ·   L3 30%',
    hard: 'L2 25%   ·   L3 75%',
    extreme: tr('仅从 L3 前沿词汇中选取。', 'Select L3 frontier terms only.'),
    custom: tr('按比例分配。权重为零的难度不会入选。', 'Weights are relative. Set a level to zero to exclude it.'),
  };
};
export function wordSettings() {
  const { config: cfg, stream, profile, masteredCount, totalCount } = state.vocab;
  const { dialog } = modal(
    tr('科研词本设置', 'Vocabulary preferences'),
    `
    <form id="wordOptions">
      <div class="group">
        <div class="spread"><h3>${tr('每日推送', 'Daily set')}</h3>
          <span class="hint">${tr('累计熟记 ', 'Known ')}${masteredCount} / ${totalCount}</span></div>
        <div id="vcfgModes" class="choice">
          ${modes()
            .map(
              ([id, text]) =>
                `<label><input type="radio" name="mode" value="${id}" data-cfg-mode="${id}" ${checked(id === cfg.difficultyMode)}><span>${text}</span></label>`,
            )
            .join('')}
        </div>
        <p class="hint" id="cfgHint"></p>
        <div class="weights" id="vcfgCustomBox" hidden>
          ${levels()
            .map(
              ([lv, name]) => `<label class="row">
            ${name}<input class="fill" id="cw${lv}" type="range" min="0" max="100" step="1" value="${cfg.customWeights[lv]}">
            <output id="cw${lv}v"></output></label>`,
            )
            .join('')}
        </div>
        <label class="setting">${tr('每组词数', 'Set size')}
          <input id="dailySize" type="number" min="6" max="24" value="${cfg.dailySize}" required></label>
      </div>
      <fieldset class="group">
        <legend>${tr('研究领域', 'Subjects')}</legend>
        <div class="choice domain-choice">${domains()
          .map(
            ([id, text]) => `<label>
          <input type="checkbox" name="subjects" data-cfg-dom="${id}" value="${id}" ${checked(cfg.enabledDomains.includes(id))}>
          <span>${text}</span></label>`,
          )
          .join('')}</div>
        <p class="hint">${levels()
          .map(([lv, label]) => `${label} ${profile.byLevel[lv].mastered} / ${profile.byLevel[lv].total}`)
          .join('　·　')}</p>
      </fieldset>
      <div class="group">
        <h3>${tr('论文采词', 'Papers')} · arXiv / APS</h3>
        <p class="hint">${stream.lastStreamAt ? tr('上次更新 ', 'Last updated ') + full(stream.lastStreamAt) + ' · ' + tr('新增 ', 'Added ') + stream.lastAdded : tr('尚未更新', 'No updates yet')}</p>
        ${toggle(tr('每天自动采词', 'Collect terms daily'), 'vcfgAutoStream', cfg.autoStream)}
        ${toggle(tr('优先推荐新入库词汇', 'Prefer new terms'), 'vcfgPreferFresh', cfg.preferFresh)}
        <label class="setting">${tr('每次采词上限', 'Harvest size')}
          <input id="vcfgStreamBatch" type="number" min="8" max="36" value="${cfg.streamBatchSize}" required></label>
        <label class="setting">${tr('最低采词难度', 'Minimum level')}
          <select id="vcfgStreamMin">${options(levels(), cfg.streamMinLevel)}</select></label>
      </div>
      <div class="dialog-actions"><span class="hint fill">${tr('调整难度或领域会重新组词。', 'Changing difficulty or subjects refreshes this set.')}</span>
        ${btn(tr('取消', 'Cancel'), '', 'data-close')}
        <button type="submit" class="btn main" id="saveVocabCfg">${icon('Check')}${tr('保存', 'Save')}</button>
      </div>
    </form>`,
    { theme: 'words', wide: true },
  );
  const form = $('wordOptions');
  const weights = () => Object.fromEntries([1, 2, 3].map((l) => [l, Number($('cw' + l).value)]));
  function sync() {
    const w = weights();
    const total = w[1] + w[2] + w[3];
    const mode = form.elements.mode.value;
    $('vcfgCustomBox').hidden = mode !== 'custom';
    let hint = hints()[mode];
    if (mode === 'auto' && profile.mode !== 'auto')
      hint = tr('根据各领域的熟记情况调整推送难度。', 'Adjust the mix to your progress in each subject.');
    $('cfgHint').textContent = hint;
    $('vcfgStreamMin').disabled = mode === 'extreme';
    $('vcfgStreamMin').options[0].disabled = mode === 'hard';
    if (mode === 'hard' && $('vcfgStreamMin').value === '1') $('vcfgStreamMin').value = '2';
    if (mode === 'extreme') $('vcfgStreamMin').value = '3';
    else if (sync.previousMode === 'extreme')
      $('vcfgStreamMin').value = String(mode === 'hard' ? Math.max(2, cfg.streamMinLevel) : cfg.streamMinLevel);
    sync.previousMode = mode;
    for (const l of [1, 2, 3]) $('cw' + l + 'v').textContent = (total ? Math.round((w[l] * 100) / total) : 0) + '%';
  }
  form.oninput = sync;
  sync();
  form.onsubmit = async (e) => {
    e.preventDefault();
    const enabledDomains = all('input[name=subjects]:checked', dialog).map((el) => el.value);
    if (!enabledDomains.length) {
      warn(tr('请至少选择一个领域', 'Choose at least one subject.'));
      return;
    }
    const customWeights = weights(),
      difficultyMode = form.elements.mode.value;
    if (difficultyMode === 'custom' && !Object.values(customWeights).some(Boolean)) {
      warn(tr('请至少保留一个难度', 'Choose at least one level.'));
      return;
    }
    const patch = {
      difficultyMode,
      dailySize: Number($('dailySize').value),
      enabledDomains,
      customWeights,
      autoStream: $('vcfgAutoStream').checked,
      preferFresh: $('vcfgPreferFresh').checked,
      streamBatchSize: Number($('vcfgStreamBatch').value),
      streamMinLevel: difficultyMode === 'extreme' ? cfg.streamMinLevel : Number($('vcfgStreamMin').value),
    };
    const button = $('saveVocabCfg');
    const changed = Object.fromEntries(
      Object.entries(patch).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(cfg[k])),
    );
    if (!Object.keys(changed).length) {
      closeModal();
      return;
    }
    button.disabled = true;
    try {
      await mutate('vocab', 'vocab/config', changed);
      if (button.isConnected) closeModal();
      toast(tr('词本设置已保存', 'Preferences saved'));
    } catch (error) {
      report(error);
      button.disabled = false;
    }
  };
}
