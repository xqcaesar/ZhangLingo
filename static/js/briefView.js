import { state, listen, save, load, emit } from './state.js';
import { arrive, pop, progressFrom } from './motion.js';
import { post } from './api.js';
import { refresh } from './sync.js';
import { tr, dual, zh, headline, pair, category, place, dateLabel, full, pad } from './i18n.js';
import {
  $,
  esc,
  btn,
  icon,
  options,
  scene,
  delegate,
  replace,
  toast,
  warn,
  report,
  modal,
  closeModal,
} from './ui.js';
import { highlighter, loadGlossary } from './glossary.js';
import { saveButton, sourceLinks } from './library.js';
import { listenStory, bodyText } from './story.js';
import { playSfx } from './effects.js';
import { audioButton, stopSpeech } from './speech.js';
import { contentsNav, watchEdition } from './editionNav.js';
import { keepReadingPlace } from './readingPosition.js';
import { readingButton } from './readingTools.js';
import { CAT_INFO } from './names.js';

let day = '',
  pendingRender = false;
const answers = new Set();
const quizKey = (ed, i) => [ed.date, ed.quizKey, i].filter((x) => x != null).join(':');
const edition = () => state.data.editions.find((e) => e.date === day) || state.data.editions[0];
const textOrEmpty = (text) => text || tr('暂无中文译文', 'Translation unavailable');
function rowMarkup(row, i, mark) {
  const { main, sub } = headline(row);
  const cat = Object.hasOwn(CAT_INFO, row.category) ? CAT_INFO[row.category] : CAT_INFO.World;
  return `<article class="entry surface" id="story-${i}" data-reading-key="brief-${esc(row.id || i)}" tabindex="-1">
    <div class="entry-meta row"><img src="/static/art/${cat.art}" width="34" height="34" alt="">
      <span>${esc(category(row.category))}</span><span class="entry-meta-dot"></span>
      <span class="fill ellipsis">${esc(place(row.location))}</span>${saveButton(row.id)}
    </div>
    <h2>${mark(main)}</h2>${sub ? `<h3>${esc(sub)}</h3>` : ''}
    ${bodyText(row, mark)}
    <div class="citations">${sourceLinks(row)}</div>
    <div class="entry-footer actions">${listenStory(row)}<time>${esc(row.published ? full(row.published) : '')}</time></div>
  </article>`;
}

function quizMarkup(ed) {
  if (!ed.quiz?.length) return '';
  const done = load('quizDone', {});
  const key = (i) => quizKey(ed, i);
  const count = ed.quiz.filter((_, i) => done[key(i)]).length;
  function content(row, k) {
    const { main, sub } = pair(row, k);
    return esc(textOrEmpty(main)) + (sub ? `<p class="hint">${esc(sub)}</p>` : '');
  }
  return `<section class="surface quiz" tabindex="-1" id="quiz" data-reading-key="quiz-${esc(ed.date)}">
    <div class="spread"><h2>${tr('阅读小测', 'Reading check', '阅读小测 · Quiz')}</h2>
      <strong class="num" aria-live="polite">${count} / ${ed.quiz.length}</strong></div>
    <div class="progress"><i style="width:${(count * 100) / ed.quiz.length}%"></i></div>
    ${ed.quiz
      .map((q, i) => {
        const solved = done[key(i)];
        const open = solved || answers.has(key(i));
        return `<div class="question">
        <div class="row"><span class="count">${pad(i + 1)}</span><div><strong>${content(q, 'question')}</strong></div></div>
        <div class="answer" id="answer-${i}" ${open ? '' : 'hidden'}>${content(q, 'answer')}</div>
        <div class="actions">
        ${
          open
            ? btn(
                solved ? tr('再练一次', 'Try again') : tr('已掌握', 'Got it'),
                solved ? 'RotateCcw' : 'Check',
                `data-quiz="${i}" data-focus="quiz-${i}"`,
                solved ? 'text' : 'main mini',
              )
            : btn(
                tr('查看答案', 'Reveal answer'),
                'BookOpen',
                `data-reveal="${i}" aria-controls="answer-${i}" data-focus="quiz-${i}"`,
                'mini',
              )
        }
        ${solved ? `<span class="solved">${icon('Check')} ${tr('已完成', 'Completed')}</span>` : ''}
        </div></div>`;
      })
      .join('')}</section>`;
}

function selector(ed) {
  const list = state.data.editions.map((row) => [row.date, dateLabel(row.date, true)]);
  return `<div class="row edition-tools">${ed ? '' : readingButton()}
    ${ed ? `<label>${icon('CalendarDays')}<select id="edDate" aria-label="${tr('简报日期', 'Edition date')}">${options(list, ed.date)}</select></label>` : ''}
    ${btn(tr('导入简报', 'Import'), 'Upload', 'id="importBtn"', 'mini')}
    <input type="file" id="issueFile" accept=".json,application/json" hidden>
  </div>`;
}
function draw() {
  const ed = edition(),
    root = $('reading');
  if (!ed && !state.ready) return;
  const header = `<div class="edition-top spread"><div class="row">${icon('Newspaper')}<span>${tr('每日简报', 'Daily Brief', '每日简报 · Daily Brief')}</span></div>${selector(ed)}</div>`;
  if (!ed) {
    replace(
      root,
      `<div class="sheet">${header}<div class="hero">
      <div class="hero-copy"><h1>${tr('今天的简报还在路上', 'Your brief is on its way')}</h1>
      <p>${tr('每天 10:00 从已收录的报道生成，也可以导入自己的简报。', 'A digest is compiled at 10:00 from available reports. You can also import an edition.')}</p></div>${scene('brief')}</div></div>`,
    );
    return;
  }
  const mark = highlighter(ed),
    title = headline(ed),
    intro = pair(ed, 'overview');
  const copy = ed.generated ? tr('本地选编', 'Local digest') : tr('本期精读', 'Featured edition');
  const section = tr(
    ed.stories.length + ' 篇报道',
    ed.stories.length + (ed.stories.length === 1 ? ' story' : ' stories'),
  );
  const introAudio = audioButton(
    intro.main,
    tr('听导读', 'Play intro'),
    zh() || (dual() && ed.lang === 'zh') ? 'zh' : 'en',
  );
  const html = `<div class="sheet brief-sheet">${header}
      <div class="hero brief-hero">
        <div class="hero-copy">
          <div class="kicker">${copy} · ${section}</div>
          <h1>${esc(title.main)}</h1>${title.sub ? `<p>${esc(title.sub)}</p>` : ''}
        </div>
        ${scene('brief')}
      </div>
      <div class="edition-grid">
        <div class="reading-column">
      <section class="surface overview" id="overview" data-reading-key="overview-${esc(ed.date)}" tabindex="-1">
        <div class="spread"><h2>${tr('本期导读', 'Overview')}</h2>${introAudio}</div>
        <p class="story-text">${mark(textOrEmpty(intro.main))}</p>
        ${intro.sub ? `<p class="translation">${esc(intro.sub)}</p>` : ''}
        <div class="spread"><span class="hint">${esc(full(ed.asOf))}</span>
          <div class="actions">${ed.quiz?.length ? btn(tr('去做小测', 'Take quiz'), 'CircleHelp', 'data-jump="quiz"', 'text mini') : ''}</div></div>
      </section>
      ${ed.stories.map((row, i) => rowMarkup(row, i, mark)).join('')}
      <div id="quizWrap">${quizMarkup(ed)}</div>
      </div>${contentsNav(ed)}
     </div></div>`;
  replace(root, html);
}

async function importIssue(file, render) {
  if (!file) return;
  let issue;
  try {
    if (file.size > 1000000) throw Error();
    issue = JSON.parse((await file.text()).replace(/^\uFEFF/, ''));
    if (!issue?.date || !Array.isArray(issue.stories)) throw Error();
  } catch {
    warn(tr('请选择 1 MB 以内的简报 JSON 文件', 'Select a brief JSON file of up to 1 MB.'));
    return;
  }
  const existing = state.data.editions.find((ed) => ed.date === issue.date && !ed.generated);
  const title = existing
    ? tr('替换这一天的简报？', 'Replace this edition?')
    : tr('导入简报？', 'Import this edition?');
  modal(
    title,
    `<p>${esc(issue.date)} · ${esc(String(issue.title || '').slice(0, 160))}</p>
    <div class="dialog-actions">${btn(tr('取消', 'Cancel'), '', 'data-close')}
    ${btn(tr('确认导入', 'Import'), 'Upload', 'id="confirmImport"', 'main')}</div>`,
    { theme: 'brief' },
  );
  $('confirmImport').onclick = async (e) => {
    const button = e.currentTarget;
    button.disabled = true;
    try {
      await post('import', issue);
      day = issue.date;
      if (button.isConnected) closeModal();
      await refresh();
      if (state.page === 'brief') {
        render();
        $('reading').scrollTop = 0;
      }
      toast(tr('简报已导入', 'Brief imported'));
    } catch (error) {
      button.disabled = false;
      if (error?.status === 400)
        warn(tr('请核对日期、来源链接和简报格式。', 'Check the date, links and brief format.'));
      else report(error);
    }
  };
}
export function briefView(signal) {
  const root = $('reading');
  pendingRender = false;
  const rebind = watchEdition(root, signal);
  const render = (preserve = false) => {
    if (signal.aborted) return;
    const restore = preserve && keepReadingPlace(root);
    draw();
    if (restore) restore();
    rebind();
  };
  const dataReady = () => {
    if (root.querySelector('.speaking')) {
      pendingRender = true;
      return;
    }
    if (signal.aborted) return;
    pendingRender = false;
    render(true);
  };
  dataReady();
  listen('news', dataReady, signal);
  listen(
    'failed',
    ({ key }) => {
      if (key === 'news') dataReady();
    },
    signal,
  );
  if (!state.vocab) loadGlossary().then(dataReady);
  listen(
    'tick',
    () => {
      if (pendingRender) dataReady();
    },
    signal,
  );
  delegate(
    root,
    'change',
    '#edDate',
    (el) => {
      stopSpeech();
      day = el.value;
      render();
      root.scrollTop = 0;
    },
    signal,
  );
  delegate(
    root,
    'change',
    '#issueFile',
    (el) => {
      const file = el.files[0];
      el.value = '';
      importIssue(file, render);
    },
    signal,
  );
  delegate(
    root,
    'click',
    'button',
    (button) => {
      const { reveal, quiz } = button.dataset;
      if (button.id === 'importBtn') $('issueFile').click();
      else if (quiz !== undefined || reveal !== undefined) {
        const ed = edition();
        const key = quizKey(ed, quiz ?? reveal);
        if (reveal !== undefined) {
          answers.add(key);
          playSfx('flip');
        } else {
          const done = load('quizDone', {});
          answers.delete(key);
          if (done[key]) delete done[key];
          else {
            done[key] = true;
            playSfx('ding');
          }
          if (!save('quizDone', done)) emit('storageError');
        }
        const bar = () => $('quizWrap').querySelector('.progress i');
        const width = bar()?.style.width;
        replace($('quizWrap'), quizMarkup(ed));
        const answer = $('answer-' + (quiz ?? reveal));
        if (reveal !== undefined) arrive(answer);
        else {
          pop(answer.closest('.question').querySelector('.solved'));
          progressFrom(bar(), width);
        }
      }
    },
    signal,
  );
}
