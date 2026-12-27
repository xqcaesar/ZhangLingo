import { tr, zh, en, pad, lookup } from './i18n.js';
import { esc, icon, label, link, btn, small, picked } from './ui.js';
import { mastered } from './glossary.js';
import { audioButton } from './speech.js';
import { WORD_ZH } from './names.js';

export const domains = () => [
  ['semi', tr('半导体器件', 'Semiconductors')],
  ['thermal', tr('热物理与传热', 'Thermophysics')],
  ['eda', tr('EDA 与电路', 'EDA & circuits')],
  ['ai', tr('人工智能', 'AI & computing')],
  ['academic', tr('学术英语', 'Academic English')],
];
export const levels = () => [
  [1, tr('L1 核心', 'L1 Core')],
  [2, tr('L2 进阶', 'L2 Advanced')],
  [3, tr('L3 前沿', 'L3 Frontier')],
];
const motifs = {
  semi: '<rect x="5" y="5" width="14" height="14" rx="3"/><rect x="9" y="9" width="6" height="6" rx="1" fill="currentColor"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/>',
  thermal: '<path d="M4 20c6-7-5-9 2-16m5 16c6-7-5-9 2-16m5 16c6-7-5-9 2-16"/>',
  eda: '<path d="M2 6h7l4 5h5M2 17h5l3-3m11-9h-5M11 19h10"/><circle cx="20" cy="11" r="2"/><circle cx="4" cy="6" r="2"/>',
  ai: '<path d="m6 7 10 10M5 17 16 6M6 7l10-1m0 11H5M6 7v10M16 5v12"/><g fill="white"><circle cx="6" cy="7" r="3"/><circle cx="5" cy="17" r="2"/><circle cx="17" cy="17" r="3.5"/><circle cx="17" cy="6" r="2.5"/></g>',
  academic: '<path d="M4 18V6q0-3 4-3h12v18H7q-3 0-3-3Zm0 0q0-3 4-3h12M9 8h6"/>',
};
function domain(word) {
  const d = domains().find(([id]) => id === word.domain) || domains().at(-1);
  return `<span class="domain">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${motifs[d[0]]}</svg>
    ${d[1]}</span>`;
}
const chinese = (word) => word.zh || lookup(WORD_ZH, word.term.toLowerCase()) || word.meaningZh || '';
function metadata(word) {
  const tier = levels().find(([id]) => id === word.level)?.[1] || '';
  return `<div class="term-meta row">${domain(word)}<span>${tier}</span>
    ${word.streamed ? `<span class="paper-icon" role="img" ${label(tr('出自论文', 'From a paper'))}>${icon('FileText')}</span>` : ''}</div>`;
}
function notes(word) {
  const paper = word.streamed && word.sourceUrl;
  const tip = String(word.tip || '').replace(/^(collocation|writing):\s*/i, '');
  const tipLabel = /^writing/i.test(word.tip || '') ? tr('写作', 'Writing') : tr('搭配', 'Usage');
  const sample = zh() ? word.exampleZh : word.example;
  // Legacy paper titles can end inside a TeX environment at character 120.
  const title = String(word.sourceTitle || '');
  const publication = title.replace(/\$[^$]*$|\\(?:begin|end)\{.*$|\\[a-z]+\{[^}]*$/i, '').trim();
  const linkText = zh()
    ? tr('原文', 'Source') + ' · ' + (word.source?.split(' · ')[0] || '')
    : publication
      ? publication + (title.length === 120 || title !== publication ? '…' : '')
      : word.source || tr('原文', 'Source');
  return `<div class="word-notes">
    ${sample ? `<p>${esc(sample)}</p>` : ''}
    ${!en() && !zh() && word.exampleZh ? `<p class="example-zh">${esc(word.exampleZh)}</p>` : ''}
    ${
      paper
        ? link(word.sourceUrl, linkText)
        : tip && !zh()
          ? `<p class="usage"><b>${tipLabel}</b> ${esc(tip)}</p>`
          : ''
    }
    ${word.example && !zh() ? audioButton(word.example, tr('听例句', 'Play example')) : ''}
  </div>`;
}
function sound(word) {
  return audioButton(word.term, tr('读音', 'Pronounce') + ' · ' + word.term, 'en', true);
}
function explanation(word) {
  const part = String(word.pos || '')
    .split('·')
    .map((s) => s.trim())
    .filter((s) => s && !/[\u3400-\u9fff]/.test(s))
    .join(' ');
  const pos = part && !/[\u3400-\u9fff]/.test(part) && !zh() ? `<i lang="en">${esc(part)}</i>` : '';
  return `${!en() ? `<p class="word-zh">${pos}${esc(chinese(word) || tr('暂无中文释义', 'No Chinese gloss'))}</p>` : ''}
    ${!zh() ? `<p class="definition" lang="en">${en() ? pos : ''}${esc(word.meaning)}</p>` : ''}`;
}
export function wordCard(word, index, expanded) {
  const done = mastered(word.term);
  const term = esc(word.term);
  const labelText = done ? tr('已熟记', 'Known') : tr('熟记', 'Mark known');
  const toggleText = done ? tr('已熟记，点击撤销', 'Known, mark as new') : labelText;
  const showExample = word.sourceUrl || (zh() ? word.exampleZh : word.example || word.tip);
  return `<article class="surface word ${done ? 'mastered' : ''}" data-domain="${esc(word.domain)}">
    <div class="spread">${metadata(word)}${sound(word)}</div>
    <h2 class="word-term" lang="en">${term}</h2>
    ${explanation(word)}
    <div class="word-footer spread">
      ${
        showExample
          ? `<button class="example-toggle" data-expand="${term}" data-focus="examples-${term}" aria-controls="examples-${index}" aria-expanded="${expanded}">
        ${word.streamed ? tr('例句与来源', 'Example & source') : tr('例句', 'Example')}${icon('ChevronDown')}</button>`
          : '<span></span>'
      }
      <button class="known" data-learn="${term}" data-focus="know-${term}" ${picked(done)} ${label(toggleText + ' · ' + word.term)}>
        <span>${icon('Check')}</span>${labelText}</button>
    </div>
    <div id="examples-${index}" ${expanded ? '' : 'hidden'}>${expanded ? notes(word) : ''}</div>
  </article>`;
}

export function studyCard(word, index, total, flipped) {
  const flipCaption = tr('翻面', 'Flip');
  return `<div class="study" id="studyDeck" tabindex="-1" data-domain="${esc(word.domain)}">
    <div class="study-top spread">
      ${btn(tr('回到词表', 'Back to list'), 'ArrowLeft', 'id="toggleFlash"', 'text')}
      <span class="num" aria-live="polite">${pad(index + 1)} / ${pad(total)}</span>
      ${audioButton(word.term, tr('听发音', 'Pronounce'))}
    </div>
    <div class="flash-stage">
      <div id="flashCard3d" class="flash-card ${flipped ? 'flipped' : ''}">
        <button type="button" data-silent class="flash-front flash-face" aria-label="${esc(word.term)} · ${flipCaption}" ${flipped ? 'inert' : ''}>
          ${metadata(word)}<strong lang="en">${esc(word.term)}</strong>
          <span class="flip-hint">${icon('Rotate3d')}${tr('点击翻面', 'Click to flip')}<kbd>${tr('空格', 'Space')}</kbd></span>
        </button>
        <div class="flash-back flash-face" ${flipped ? '' : 'inert'}>
          <div class="spread"><h1 lang="en">${esc(word.term)}</h1>
          ${small('Rotate3d', flipCaption, 'data-flip data-silent')}</div>
          ${explanation(word)}${notes(word)}
        </div>
      </div>
    </div>
    <div class="flash-actions">
      ${btn(tr('上一张', 'Previous'), 'ArrowLeft', 'id="flashPrev"', '')}
      ${btn(tr('熟记', 'Mark known'), 'Check', `id="flashMaster" data-learn="${esc(word.term)}"`, 'main')}
      ${btn(tr('下一张', 'Next'), 'ArrowRight', 'id="flashNext"', '')}
    </div>
    <p class="keys"><kbd>←</kbd><kbd>→</kbd> ${tr('切换', 'Navigate')} <kbd>${tr('空格', 'Space')}</kbd> ${flipCaption} <kbd>K</kbd> ${tr('熟记', 'Mark known')}</p>
  </div>`;
}
