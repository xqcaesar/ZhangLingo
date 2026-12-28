import { state, load, save, emit } from './state.js';
import { mutate, refresh } from './sync.js';
import { zh, en, tr, lookup } from './i18n.js';
import { WORD_ZH } from './names.js';
import { esc, modal, btn, report, closeModal, toast } from './ui.js';
import { audioButton } from './speech.js';
import { cutWord } from './motion.js';
import { playSfx } from './effects.js';

export const mastered = (term) => state.vocab?.mastered.includes(term) ?? false;
const updating = new Set();
export async function markWord(term, value) {
  if (updating.has(term)) return false;
  updating.add(term);
  try {
    const data = await mutate('vocab', 'vocab/master', { term, mastered: value });
    playSfx(value ? 'ding' : 'pop');
    if (data.rankUp) toast(tr('已根据掌握情况调高难度', 'Difficulty adjusted to your progress.'));
    return true;
  } catch (error) {
    report(error);
    return false;
  } finally {
    updating.delete(term);
  }
}
let lexicon = new Map();
export function highlighter(edition = state.data.editions[0]) {
  const words = [...(state.vocab?.all || []), ...(edition?.words || [])];
  const terms = new Map();
  for (const word of words) {
    const key = word.term?.trim().toLowerCase();
    if (key && key.length >= 2 && key.length <= 90) terms.set(key, word);
  }
  lexicon = terms;
  const keys = [...terms.keys()].sort((a, b) => b.length - a.length);
  const pattern =
    keys.length && !zh()
      ? new RegExp(
          '(?<![A-Za-z0-9])(?:' +
            keys.map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') +
            ')(?![A-Za-z0-9])',
          'gi',
        )
      : null;
  return (raw) => {
    if (!pattern || !raw) return esc(raw);
    const text = String(raw);
    let end = 0,
      html = '';
    for (const match of text.matchAll(pattern)) {
      const hit = match[0];
      html += esc(text.slice(end, match.index));
      html += `<button type="button" class="gloss" data-term="${esc(hit.toLowerCase())}">${esc(hit)}</button>`;
      end = match.index + hit.length;
    }
    return html + esc(text.slice(end));
  };
}

export function wordPopup(key) {
  const word = lexicon.get(key);
  if (!word) return;
  const scientific = state.vocab?.all.find((w) => w.term.toLowerCase() === key);
  const term = scientific?.term || word.term;
  const done = scientific ? mastered(term) : !!lookup(load('learned', {}), term);
  const gloss = word.zh || lookup(WORD_ZH, key) || word.meaningZh;
  const { dialog } = modal(
    word.term,
    `<div class="word-pop">${!en() && gloss ? `<strong>${esc(gloss)}</strong>` : ''}
    ${zh() ? '' : `<p>${esc(word.meaning)}</p>`}
    ${word.example && !zh() ? `<p class="quote">${esc(word.example)}</p>` : ''}
    ${word.exampleZh && !en() ? `<p class="hint">${esc(word.exampleZh)}</p>` : ''}
    <div class="dialog-actions">${audioButton(term, tr('听发音', 'Pronounce'))}
    ${btn(done ? tr('撤销熟记', 'Mark as new') : tr('已熟记', 'Mark known'), done ? 'RotateCcw' : 'Check', 'id="glossMark"', 'main')}</div></div>`,
    { theme: 'words', compact: true },
  );
  dialog.querySelector('#glossMark').onclick = async (e) => {
    const button = e.currentTarget;
    button.disabled = true;
    if (scientific) {
      if (!(await markWord(term, !done))) {
        button.disabled = false;
        return;
      }
    } else {
      const learned = { ...load('learned', {}), [term]: !done };
      if (!save('learned', learned)) {
        emit('storageError');
        button.disabled = false;
        return;
      }
      playSfx('ding');
    }
    const finish = () => {
      if (!button.isConnected || !dialog.open || state.closed) return;
      closeModal();
      toast(done ? tr('已撤销熟记', 'Marked as new') : tr('已标记为熟记', 'Marked as known'));
    };
    if (button.isConnected && dialog.open && (done || !cutWord(dialog.querySelector('#dialogTitle'), null, finish)))
      finish();
  };
}
let pending;
export async function loadGlossary() {
  if (state.vocab) return state.vocab;
  pending ??= refresh('vocab').finally(() => {
    pending = null;
  });
  return pending;
}
