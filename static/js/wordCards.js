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
export const subjectArt = (key) => `<span class="subject-art" data-subject="${esc(key)}" aria-hidden="true">
  <img src="/static/art/subjects.webp" width="1536" height="1024" draggable="false" alt="">
</span>`;

function domain(word) {
  const subjects = domains();
  const [key, subject] = subjects.find(([id]) => id === word.domain) ?? subjects.at(-1);
  return `<span class="domain">${subjectArt(key)}${subject}</span>`;
}
const chinese = (word) => word.zh || lookup(WORD_ZH, word.term.toLowerCase()) || word.meaningZh || '';
function metadata(word) {
  const tier = levels().find(([id]) => id === word.level)?.[1] || '';
  return `<span class="term-meta row">${domain(word)}<span>${tier}</span>
    ${word.streamed ? `<span class="paper-icon" role="img" ${label(tr('出自论文', 'From a paper'))}>${icon('FileText')}</span>` : ''}</span>`;
}
export function notes(word) {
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
  if (!sample && !paper && (zh() || !tip)) return '';
  return `<div class="word-notes">
    ${
      sample
        ? `<div class="example-heading spread"><strong>${tr('例句', 'Example')}</strong>
     ${word.example && !zh() ? audioButton(word.example, tr('听例句', 'Play example')) : ''}</div><p lang="${zh() ? 'zh-CN' : 'en'}">${esc(sample)}</p>`
        : ''
    }
    ${!en() && !zh() && word.exampleZh ? `<p class="example-zh" lang="zh-CN">${esc(word.exampleZh)}</p>` : ''}
    ${
      paper
        ? link(word.sourceUrl, linkText)
        : tip && !zh()
          ? `<p class="usage"><b>${tipLabel}</b> ${esc(tip)}</p>`
          : ''
    }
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
function knowledgeLabel(term, done) {
  const labelText = done ? tr('已熟记', 'Known') : tr('熟记', 'Mark known');
  const toggleText = done ? tr('已熟记，点击撤销', 'Known, mark as new') : labelText;
  return { labelText, description: toggleText + ' · ' + term };
}

export function updateKnowledge(button, done) {
  const { labelText, description } = knowledgeLabel(button.dataset.learn, done);
  button.closest('.word').classList.toggle('mastered', done);
  button.title = description;
  button.setAttribute('aria-label', description);
  button.setAttribute('aria-pressed', String(done));
  button.lastChild.textContent = labelText;
}

let cardId = 0;
export function wordCard(word, expanded) {
  const index = ++cardId;
  const done = mastered(word.term);
  const term = esc(word.term);
  const { labelText, description } = knowledgeLabel(word.term, done);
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
      <button class="known" data-learn="${term}" data-focus="know-${term}" ${picked(done)} ${label(description)}>
        <span>${icon('Check')}</span>${labelText}</button>
    </div>
    <div id="examples-${index}" ${expanded ? '' : 'hidden'}>${expanded ? notes(word) : ''}</div>
  </article>`;
}

export function studyCard(word, index, total, flipped) {
  const flipCaption = tr('翻面', 'Flip');
  return `<div class="study" id="studyDeck" tabindex="-1" data-domain="${esc(word.domain)}">
    <h1 class="sr">${tr('科研闪卡', 'Research flashcards')}</h1>
    <div class="study-top row">
      ${btn(tr('回到词表', 'Back to list'), 'ArrowLeft', 'id="toggleFlash"', 'text')}
      <div class="study-position"><span class="num" aria-live="polite" aria-atomic="true">${pad(index + 1)} <span>/ ${pad(total)}</span></span>
      <div class="progress" aria-hidden="true"><i style="width:${(100 * (index + 1)) / total}%"></i></div></div>
      ${audioButton(word.term, tr('听发音', 'Pronounce'))}
    </div>
    <div class="flash-stage">
      <div id="flashCard3d" class="flash-card ${flipped ? 'flipped' : ''}">
        <button type="button" data-silent class="flash-front flash-face" ${flipped ? 'inert' : ''}>
          <span class="flash-intro">${subjectArt(word.domain)}${metadata(word)}</span>
          <strong lang="en" class="${word.term.length > 27 ? 'long-term' : ''}">${esc(word.term)}</strong>
          <span class="flip-hint">${icon('Rotate3d')}${tr('点击翻面', 'Tap to flip')}</span>
        </button>
        <div class="flash-back flash-face" role="region" aria-label="${tr('释义和例句', 'Meaning and example')}" tabindex="0" ${flipped ? '' : 'inert'}>
          <div class="row flash-head">${subjectArt(word.domain)}<h2 lang="en" class="fill"><span>${esc(word.term)}</span></h2>
          ${small('Rotate3d', flipCaption, 'data-flip data-silent')}</div>
          ${explanation(word)}${notes(word)}
        </div>
      </div>
      ${small('ChevronDown', tr('向下阅读', 'Read further'), 'id="flashMore" hidden')}
    </div>
    <div class="flash-actions">
      ${btn(tr('上一张', 'Previous'), 'ArrowLeft', 'id="flashPrev"', '')}
      ${btn(tr('熟记', 'Mark known'), 'Check', `id="flashMaster" data-learn="${esc(word.term)}"`, 'main')}
      ${btn(tr('下一张', 'Next'), 'ArrowRight', 'id="flashNext"', '')}
    </div>
    <p class="keys" aria-hidden="true"><kbd>←</kbd><kbd>→</kbd> ${tr('切换', 'Navigate')} <kbd>${tr('空格', 'Space')}</kbd> ${flipCaption} <kbd>K</kbd> ${tr('熟记', 'Mark known')}</p>
  </div>`;
}
