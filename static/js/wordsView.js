import { state, listen } from './state.js';
import { tr, dateLabel } from './i18n.js';
import {
  $,
  esc,
  icon,
  btn,
  scene,
  setText,
  options,
  picked,
  checked,
  search,
  label,
  replace,
  delegate,
  blank,
  toast,
  report,
  warn,
  errorView,
} from './ui.js';
import { mutate } from './sync.js';
import { arrive, closeGap, cutWord, finishCut, pop, revealRows } from './motion.js';
import { mastered, markWord } from './glossary.js';
import { playSfx } from './effects.js';
import { stopSpeech } from './speech.js';
import { levels, domains, wordCard, studyCard, subjectArt, updateKnowledge, notes } from './wordCards.js';
import { wordSettings, modes } from './wordSettings.js';

const expanded = new Set();
let tab = 'daily',
  query = '',
  domain = '',
  level = '',
  unknownOnly = false,
  limit = 24;
let streaming = false,
  mixing = false,
  practicing = false,
  flipped = false,
  term = '',
  index = 0,
  lastPack = '';
const visible = () => state.page === 'words' && !state.closed;
function list() {
  const { daily, all } = state.vocab;
  const q = query.toLowerCase().trim(),
    base = tab === 'daily' ? daily : all;
  const rows = base.filter((w) => {
    if ((unknownOnly || practicing) && mastered(w.term)) return false;
    if (tab === 'daily') return true;
    if ((domain && w.domain !== domain) || (level && w.level !== Number(level))) return false;
    if (tab === 'papers' && !w.streamed) return false;
    return (
      !q ||
      [w.term, w.zh, w.example, w.exampleZh, w.meaning, w.source, w.sourceTitle, w.tip]
        .join(' ')
        .toLowerCase()
        .includes(q)
    );
  });
  if (tab === 'papers') rows.sort((a, b) => String(b.addedDate).localeCompare(String(a.addedDate)));
  return rows;
}
const totalText = (count) => tr('累计熟记 ' + count + ' 词', count + ' known');
const refillText = (count) => tr('补入 ' + count + ' 个新词', 'Refill ' + count);
const progressScale = (d) => d.dailyCleared / Math.max(1, d.daily.length) + ' 1';
function updateProgress() {
  const d = state.vocab;
  const refill = $('vocabRefill');
  if (refill) {
    refill.hidden = !d.dailyCleared;
    const text = refillText(d.dailyCleared);
    if (refill.lastChild.textContent !== text) refill.lastChild.textContent = text;
  }
  $('wordHero').querySelector('.progress i').style.scale = progressScale(d);
  setText('setCount', d.dailyCleared + ' / ' + d.daily.length);
  setText('knownCount', totalText(d.masteredCount));
}
function hero() {
  const { date, batchIndex, profile, masteredCount, stream, daily, dailyCleared } = state.vocab;
  const mode = modes().find(([k]) => k === profile.mode)?.[1] || '';
  const fresh = stream.todayStreamed ? tr('今日采词 +', 'New today +') + stream.todayStreamed : '';
  return `<div class="hero-copy">
      <div class="kicker">${icon('GraduationCap')}${esc(dateLabel(date, false, true))} · ${tr('第 ' + batchIndex + ' 组', 'Set ' + batchIndex)}</div>
      <div class="word-heading row"><h1>${tr('科研词本', 'Research words')}</h1>
        ${btn(mode, 'SlidersHorizontal', `id="vocabCfgBtn" ${label(mode + ' · ' + tr('难度与采词设置', 'Difficulty and paper settings'))}`, 'mini')}</div>
      <div class="word-progress row"><div class="progress"><i style="scale:${progressScale(state.vocab)}"></i></div>
        <span>${tr('本组熟记 ', 'This set ')}<b id="setCount">${dailyCleared} / ${daily.length}</b></span>
        <span id="knownCount">${totalText(masteredCount)}</span>${fresh ? `<span>${fresh}</span>` : ''}</div>
      <div class="actions">
        ${btn(tr('闪卡练习', 'Flashcards'), 'Layers2', 'id="toggleFlash"', 'main')}
        ${tab === 'daily' ? btn(refillText(dailyCleared), 'Plus', `id="vocabRefill" ${dailyCleared ? '' : 'hidden'} ${mixing ? 'disabled' : ''}`, 'refill') : ''}
        ${tab === 'daily' ? btn(tr('换一组', 'New set'), 'RefreshCw', `id="vocabNext" ${mixing ? 'disabled' : ''}`, 'text') : ''}
      </div></div>${scene('words')}`;
}
function tabs() {
  const d = state.vocab;
  return `<div class="tabline" role="group" aria-label="${tr('词表', 'Word list')}">
    ${[
      ['daily', tr('今日', 'Today'), d.daily.length],
      ['all', tr('全部词库', 'Library'), d.totalCount],
      ['papers', tr('论文新词', 'Papers'), d.streamedCount],
    ]
      .map(
        ([key, name, num]) =>
          `<button data-vtab="${key}" data-focus="tab-${key}" ${picked(tab === key)}>${name}<span class="count">${num}</span></button>`,
      )
      .join('')}</div>
    <div class="actions word-tools">
      <label class="row hide-known"><input type="checkbox" id="review" ${checked(unknownOnly)}>${tr('隐藏熟词', 'Hide known')}</label>
      ${btn(
        streaming ? tr('采词中…', 'Collecting…') : tr('从论文采词', 'Get new terms'),
        streaming ? 'Loader' : 'Radio',
        `id="vocabStreamBtn" ${streaming ? 'disabled' : ''}`,
        streaming ? 'mini spin' : 'mini',
      )}
    </div>`;
}
function filters() {
  if (tab === 'daily') return '';
  return `<div class="word-filters">
    ${search('vocabSearch', tr('搜索术语、释义、例句或论文', 'Search words, meanings or papers'), query)}
    <select id="vocabDomain" ${label(tr('领域', 'Subject'))}>${options([['', tr('全部领域', 'All subjects')], ...domains()], domain)}</select>
    <select id="vocabLevel" ${label(tr('难度', 'Difficulty'))}>${options([['', tr('全部难度', 'All levels')], ...levels()], level)}</select>
    <span class="hint" id="matchCount" role="status"></span>
    </div>`;
}
function emptyList() {
  if (practicing)
    return `<div class="study-done surface blank">
      ${subjectArt('complete')}
      <h1>${tr('当前词表没有待练习的词', 'No cards left in this list')}</h1>
      <p>${tr('闪卡只展示尚未熟记的词，回到词表可以复习或补入新词。', 'Flashcards only include new terms. Return to the list to review or refill.')}</p>
      ${btn(tr('回到词表', 'Back to list'), 'List', 'id="toggleFlash"', 'main')}
    </div>`;
  if (tab === 'daily' && !state.vocab.daily.length)
    return blank(
      tr('当前范围的词已学完', 'No new words in this selection'),
      tr('扩展领域或调整难度，继续学习。', 'Try another subject or level.'),
      btn(tr('词本设置', 'Word settings'), 'Settings', 'id="openWordPrefs"'),
      'GraduationCap',
    );
  const hidden = unknownOnly && tab === 'daily';
  return blank(
    hidden ? tr('这组词已全部熟记', 'You know this set') : tr('没有匹配的词', 'No matching terms'),
    hidden
      ? tr('补入新词或换一组继续。', 'Refill or start a new set.')
      : tr('换个关键词或调整筛选条件。', 'Try another search or filter.'),
    btn(hidden ? tr('显示熟词', 'Show known') : tr('重置筛选', 'Reset filters'), 'RotateCcw', 'id="clearWords"'),
    'TextSearch',
  );
}
function moreText(count) {
  const more = Math.min(24, count - limit);
  return tr('再看 ' + more + ' 词', 'Load ' + more + ' more');
}
function renderCards(rows = list()) {
  const root = $('vocabResultsWrap');
  if (!root) return;
  if ($('matchCount')) $('matchCount').textContent = rows.length + tr(' 词', ' terms');
  if (!rows.length) {
    root.innerHTML = emptyList();
    return;
  }
  const cards = rows
    .slice(0, limit)
    .map((w) => wordCard(w, expanded.has(w.term)))
    .join('');
  const more = rows.length > limit ? btn(moreText(rows.length), 'ChevronDown', 'id="moreWords"', 'text') : '';
  replace(root, `<div class="word-grid">${cards}</div>${more}`);
}
// For a single filtered removal, leave neighbouring cards, open examples
// and scroll anchors intact. A concurrent edit can require a full refresh.
function retireCard(card) {
  const rows = list();
  const grid = card.parentElement;
  const remaining = [...grid.children].filter((item) => item !== card);
  const matches = remaining.every((item, i) => item.querySelector('[data-learn]').dataset.learn === rows[i]?.term);
  if (!rows.length || !matches || remaining.length < Math.min(limit, rows.length) - 1) {
    renderCards(rows);
    return;
  }
  closeGap(card);
  card.remove();
  const extra = rows[remaining.length];
  if (extra && remaining.length < limit) {
    grid.insertAdjacentHTML('beforeend', wordCard(extra, expanded.has(extra.term)));
  }
  if ($('matchCount')) $('matchCount').textContent = rows.length + tr(' 词', ' terms');
  if (rows.length <= limit) $('moreWords')?.remove();
  else if ($('moreWords')) $('moreWords').lastChild.textContent = moreText(rows.length);
}
// On small windows keep the controls in place. Show the cue only while
// a portion of the answer is still below the visible face of the card.
let stopWatchingCard;
function clearCardWatcher() {
  stopWatchingCard?.();
  stopWatchingCard = null;
}
function watchCard() {
  const back = document.querySelector('.flash-back');
  const more = $('flashMore');
  function update() {
    more.hidden = back.scrollHeight - back.clientHeight - back.scrollTop < 2;
  }
  const resize = new ResizeObserver(update);
  resize.observe(back);
  for (const block of back.children) resize.observe(block);
  back.addEventListener('scroll', update, { passive: true });
  return () => {
    resize.disconnect();
    back.removeEventListener('scroll', update);
  };
}
function renderPractice() {
  clearCardWatcher();
  const deck = list();
  if (!deck.length) {
    replace($('reading'), `<div class="sheet study">${emptyList()}</div>`);
    return;
  }
  const current = deck.findIndex((w) => w.term === term);
  index = current < 0 ? (index + deck.length) % deck.length : current;
  const word = deck[index];
  if (word.term !== term) {
    flipped = false;
    $('reading').scrollTop = 0;
  }
  term = word.term;
  replace($('reading'), studyCard(word, index, deck.length, flipped));
  stopWatchingCard = watchCard();
}
function move(delta) {
  if ($('studyDeck')?.classList.contains('leaving')) return;
  stopSpeech();
  term = '';
  index += delta;
  renderPractice();
  arrive(document.querySelector('.flash-stage'), delta);
  playSfx('flip');
}
function flip() {
  const target = $('flashCard3d');
  if (!target || $('studyDeck')?.classList.contains('leaving')) return;
  flipped = !flipped;
  const focus = target.contains(document.activeElement);
  target.classList.toggle('flipped', flipped);
  target.querySelector(flipped ? '.flash-back' : '.flash-front').scrollTop = 0;
  target.querySelector('.flash-front').inert = flipped;
  target.querySelector('.flash-back').inert = !flipped;
  if (focus || document.activeElement === $('studyDeck'))
    target.querySelector(flipped ? '.flash-back' : '.flash-front').focus({ preventScroll: true });
  playSfx('flip');
}
function draw(rebuild = false) {
  if (!visible() || !state.vocab) return;
  const d = state.vocab;
  const id = d.date + '/' + d.batchIndex + '/' + d.daily.map((w) => w.term).join('|');
  if (id !== lastPack) {
    lastPack = id;
    if (tab === 'daily') {
      term = '';
      index = 0;
      flipped = false;
    }
  }
  if (practicing) {
    renderPractice();
    return;
  }
  if (rebuild || !$('vocabResultsWrap')) {
    $('reading').innerHTML = `<div class="sheet word-sheet">
        <div class="hero" id="wordHero"></div>
        <div id="wordToolbar" class="toolbar"></div>
        ${filters()}
        <div id="vocabResultsWrap"></div>
      </div>`;
  }
  replace($('wordHero'), hero());
  replace($('wordToolbar'), tabs());
  renderCards();
}
function changeTab(key) {
  stopSpeech();
  tab = key;
  limit = 24;
  term = '';
  index = 0;
  flipped = false;
  draw(true);
  revealRows(document.querySelector('.word-grid'));
  document.querySelector(`[data-vtab="${tab}"]`)?.focus({ preventScroll: true });
}
async function mixSet(operation) {
  if (mixing) return;
  mixing = true;
  stopSpeech();
  draw();
  try {
    const data = await mutate('vocab', 'vocab/' + operation);
    const count = data.replacedCount || 0;
    if (operation === 'refill')
      toast(
        count
          ? tr('已补入 ' + count + ' 个新词', count + ' new terms added')
          : tr('已无合适的新词，请调整难度或领域', 'No more terms match. Adjust difficulty or subjects.'),
      );
    else toast(tr('已换到第 ' + data.batchIndex + ' 组', 'Set ' + data.batchIndex + ' is ready'));
    if (visible()) $('reading').scrollTop = 0;
  } catch (error) {
    report(error);
  } finally {
    mixing = false;
    draw();
  }
}
async function stream() {
  if (streaming) return;
  streaming = true;
  if ($('wordToolbar')) replace($('wordToolbar'), tabs());
  try {
    const { streamResult: result } = await mutate('vocab', 'vocab/stream');
    if (!result?.ok)
      warn(
        result?.busy
          ? tr('采词任务已在运行', 'Already collecting terms')
          : tr('暂时无法获取论文，请稍后重试', 'Could not fetch papers. Please retry later.'),
      );
    else if (result.added > 0)
      toast(tr('从论文中收录 ' + result.added + ' 个新词', result.added + ' terms added from papers'));
    else toast(tr('本次未发现符合条件的新词', 'No new terms matched this time.'));
  } catch (error) {
    report(error);
  } finally {
    streaming = false;
    if ($('wordToolbar')) replace($('wordToolbar'), tabs());
  }
}

function reset() {
  query = domain = level = '';
  unknownOnly = false;
  limit = 24;
  draw(true);
}
function practice(on) {
  if (!on) clearCardWatcher();
  stopSpeech();
  practicing = on;
  index = 0;
  term = '';
  flipped = false;
  draw(true);
  $('reading').scrollTop = 0;
  if (on) arrive(document.querySelector('.flash-stage,.study-done'));
  $(on && $('studyDeck') ? 'studyDeck' : 'toggleFlash')?.focus({ preventScroll: true });
}
function learn(word) {
  if ($('studyDeck')?.classList.contains('leaving')) return;
  if (practicing) stopSpeech();
  markWord(word, !mastered(word));
}
function onClick(el, e) {
  const d = el.dataset;
  if (d.vtab) {
    changeTab(d.vtab);
    return;
  }
  if (d.learn) {
    if (el.closest('.leaving')) return;
    if (unknownOnly && !practicing) finishCut();
    learn(d.learn);
    return;
  }
  if (d.expand) {
    const word = state.vocab.all.find((w) => w.term === d.expand);
    const target = $(el.getAttribute('aria-controls'));
    if (!target || !word) return;
    const open = !expanded.has(d.expand);
    if (open) expanded.add(d.expand);
    else expanded.delete(d.expand);
    el.setAttribute('aria-expanded', String(open));
    target.hidden = !open;
    target.innerHTML = open ? notes(word) : '';
    return;
  }
  if (el.closest('#flashCard3d') && !e.target.closest('a,[data-say]')) {
    if (window.getSelection()?.isCollapsed !== false || e.target.closest('button')) flip();
    return;
  }
  switch (el.id) {
    case 'toggleFlash':
      practice(!practicing);
      break;
    case 'flashMore': {
      const back = document.querySelector('.flash-back');
      back.focus({ preventScroll: true });
      back.scrollTop += back.clientHeight * 0.78;
      break;
    }
    case 'flashPrev':
    case 'flashNext':
      move(el.id === 'flashPrev' ? -1 : 1);
      if (e.detail) $('studyDeck')?.focus({ preventScroll: true });
      break;
    case 'openWordPrefs':
    case 'vocabCfgBtn':
      wordSettings();
      break;
    case 'vocabNext':
      mixSet('next');
      break;
    case 'vocabRefill':
      mixSet('refill');
      break;
    case 'vocabStreamBtn':
      stream();
      break;
    case 'clearWords':
      reset();
      break;
    case 'moreWords':
      limit += 24;
      renderCards();
      break;
  }
}
function shortcuts(e) {
  if (
    !state.vocab ||
    e.ctrlKey ||
    e.metaKey ||
    e.altKey ||
    e.isComposing ||
    $('dialog').open ||
    e.target.matches('input,select,textarea,[contenteditable]')
  )
    return;
  if (!practicing) {
    if (e.key === '/') {
      e.preventDefault();
      if (tab === 'daily') changeTab('all');
      $('vocabSearch')?.focus();
    }
    return;
  }
  if (e.key === 'Escape') {
    practice(false);
    return;
  }
  if (!$('flashCard3d')) return;
  const control = e.target.closest('button,a');
  if (e.key === 'ArrowLeft') move(-1);
  else if (e.key === 'ArrowRight') move(1);
  else if (e.key === ' ' && (!control || control.matches('.flash-front,[data-flip]'))) {
    if (!e.repeat) flip();
  } else if (e.key.toLowerCase() === 'k' || (e.key === 'Enter' && !control)) {
    if (!e.repeat) learn(term);
  } else return;
  e.preventDefault();
}
// Keep a small snapshot, not the full lexicon from the last response.
function structure(d) {
  return (
    d &&
    JSON.stringify([
      d.date,
      d.batchIndex,
      d.lexiconVersion ?? d.daily,
      d.config,
      d.profile.mode,
      d.totalCount,
      d.stream.lastStreamAt,
    ])
  );
}
function updateMastery(root, change, signal) {
  finishCut();
  const button = change && root.querySelector(`[data-learn="${CSS.escape(change.term)}"]`);
  if (!practicing && $('wordHero')) updateProgress();
  if (!practicing && !unknownOnly && $('vocabResultsWrap')) {
    const known = new Set(state.vocab.mastered);
    for (const toggle of root.querySelectorAll('.word [data-learn]')) {
      const done = known.has(toggle.dataset.learn);
      if (done !== (toggle.getAttribute('aria-pressed') === 'true')) updateKnowledge(toggle, done);
    }
    if (button) {
      const title = button.closest('.word').querySelector('.word-term');
      if (change.mastered) {
        cutWord(title);
        pop(button.firstElementChild);
      } else arrive(title);
    }
    return;
  }
  if (!button || !change.mastered) {
    draw();
    return;
  }
  const card = button.closest('.word,#studyDeck');
  const heading = card.querySelector(
    practicing ? (flipped ? '.flash-head h2 > span' : '.flash-front strong') : '.word-term',
  );
  const position = practicing ? 0 : [...card.parentElement.children].indexOf(card);
  const next = () => {
    if (signal.aborted || !visible() || !card.isConnected) return;
    const restoreFocus = card.contains(document.activeElement);
    if (practicing) renderPractice();
    else retireCard(card);
    const showing = root.querySelectorAll('.word');
    const successor = showing[Math.min(position, showing.length - 1)];
    const focus = practicing
      ? $('studyDeck') || $('toggleFlash')
      : successor?.querySelector('[data-learn]') || $('clearWords');
    if (restoreFocus) focus?.focus({ preventScroll: true });
    if (practicing) arrive(root.querySelector('.flash-stage,.study-done'));
    else if (!successor) arrive(root.querySelector('.blank'));
  };
  if (!cutWord(heading, card, next)) next();
}
export function wordsView(signal) {
  const root = $('reading');
  draw(true);
  let shape = structure(state.vocab);
  let previous = state.vocab?.mastered;
  listen(
    'vocab',
    (action) => {
      const d = state.vocab;
      const updated = structure(d);
      const rebuild = updated !== shape;
      shape = updated;
      if (!rebuild && previous.length === d.mastered.length && previous.every((term, i) => term === d.mastered[i]))
        return;
      previous = d.mastered;
      const change =
        action?.path === 'vocab/master' && mastered(action.body.term) === action.body.mastered ? action.body : null;
      if (rebuild) draw();
      else updateMastery(root, change, signal);
    },
    signal,
  );
  listen(
    'failed',
    ({ key }) => {
      if (key === 'vocab' && !state.vocab) root.innerHTML = errorView();
    },
    signal,
  );
  delegate(root, 'click', 'button,#flashCard3d', onClick, signal);
  delegate(
    root,
    'change',
    '#review,#vocabDomain,#vocabLevel',
    (el) => {
      if (el.id === 'review') unknownOnly = el.checked;
      else if (el.id === 'vocabDomain') domain = el.value;
      else level = el.value;
      limit = 24;
      renderCards();
    },
    signal,
  );
  function filter(el, e) {
    if (e.isComposing || query === el.value) return;
    query = el.value;
    limit = 24;
    renderCards();
  }
  delegate(root, 'input', '#vocabSearch', filter, signal);
  delegate(root, 'compositionend', '#vocabSearch', filter, signal);
  document.addEventListener('keydown', shortcuts, { signal });
  signal.addEventListener(
    'abort',
    () => {
      clearCardWatcher();
      if (state.page !== 'words') {
        practicing = false;
        term = '';
        flipped = false;
        index = 0;
      }
    },
    { once: true },
  );
}
