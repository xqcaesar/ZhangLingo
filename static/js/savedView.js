import { keepReadingPlace } from './readingPosition.js';
import { readingButton } from './readingTools.js';
import { listen, state } from './state.js';
import { tr, headline, full, place, sourceName } from './i18n.js';
import { $, esc, btn, blank, search, options, label, scene, delegate, replace, icon, stamp } from './ui.js';
import { saveButton, savedRows, sourceLinks, matches } from './library.js';
import { listenStory, bodyText } from './story.js';
import { highlighter, loadGlossary } from './glossary.js';
import { platformSvg } from './badges.js';
import { stopSpeech } from './speech.js';

let query = '',
  sort = 'saved';
function savedEntry(item, mark) {
  const title = headline(item);
  const date = item.savedAt ? tr('收藏于 ', 'Saved ') + full(item.savedAt) : '';
  return `<article class="surface entry saved-entry" data-reading-key="saved-${esc(item.id)}">
    <div class="row entry-meta"><div class="badge">${platformSvg(item.platform)}</div>
      <span class="ellipsis">${esc(sourceName(item.source))}</span>
      <span class="fill ellipsis">${esc(place(item.location, true))}</span>
      ${stamp(item.published)}${saveButton(item.id)}</div>
    <h2>${mark(title.main)}</h2>${title.sub ? `<h3>${esc(title.sub)}</h3>` : ''}
    ${bodyText(item, mark)}
    <div class="citations">${sourceLinks(item)}</div>
    <div class="actions entry-footer">${listenStory(item)}
      ${date ? `<time>${esc(date)}</time>` : ''}</div>
  </article>`;
}
let limit = 18;
function results() {
  const mark = highlighter();
  const rows = savedRows().filter((r) => matches(r, query.toLowerCase().trim()));
  if (sort === 'published') rows.sort((a, b) => Date.parse(b.published) - Date.parse(a.published));
  if (sort === 'old') rows.reverse();
  if (!rows.length) {
    $('libraryRows').innerHTML = blank(
      tr('没有匹配的收藏', 'No matching bookmarks'),
      '',
      btn(tr('清除搜索', 'Clear search'), 'RotateCcw', 'id="clearSaved"'),
      'TextSearch',
    );
    return;
  }
  replace(
    $('libraryRows'),
    rows
      .slice(0, limit)
      .map((item) => savedEntry(item, mark))
      .join('') +
      (rows.length > limit ? btn(tr('加载更多', 'Load more'), 'ChevronDown', 'id="savedMore"', 'text') : ''),
  );
}
function render() {
  const count = savedRows().length;
  if (!count) query = '';
  const header = `<div class="hero">
    <div class="hero-copy"><div class="kicker">${icon('Bookmark')}${tr('我的收藏', 'My library', '我的收藏 · Library')}</div>
      <h1>${count ? tr('收藏夹', 'Saved stories') : tr('还没有收藏', 'No bookmarks yet')}</h1>
      <p>${
        count
          ? tr(
              '已收藏 ' + count + ' 篇，随时回来精读。',
              count + (count === 1 ? ' story' : ' stories') + ' saved for later.',
            )
          : tr(
              '点一下报道旁的书签，就能留到这里慢慢读。',
              'Select the bookmark on a story in Explore or Brief to keep it here.',
            )
      }</p>
      ${
        count
          ? ''
          : `<div class="actions"><a class="btn main" href="#map">${icon('Globe')}${tr('去探索', 'Explore')}</a>
        <a class="btn" href="#brief">${icon('Newspaper')}${tr('读简报', 'Daily brief')}</a></div>`
      }
    </div>${scene('saved')}</div>`;
  const toolbar = `<div class="toolbar">
    ${search('savedSearch', tr('搜索收藏', 'Search saved stories'), query)}
    <div class="row">${readingButton()}<select id="savedOrder" ${label(tr('排序', 'Sort by'))}>${options(
      [
        ['saved', tr('最近收藏', 'Newest saved')],
        ['old', tr('最早收藏', 'Oldest saved')],
        ['published', tr('最近发布', 'Latest published')],
      ],
      sort,
    )}</select></div>
    </div><div id="libraryRows"></div>`;
  replace(
    $('reading'),
    `<div class="sheet saved-sheet${!count ? ' no-saved' : ''}">${header}${count ? toolbar : ''}</div>`,
  );
  if (count) results();
}
export function savedView(signal) {
  const root = $('reading');
  const updateLibrary = (change) => {
    const restore = keepReadingPlace(root);
    change();
    restore?.();
  };
  render();
  listen(
    'library',
    () => {
      stopSpeech();
      updateLibrary(render);
    },
    signal,
  );
  listen(
    'news',
    () => {
      if (!root.querySelector('.speaking') && $('libraryRows')) updateLibrary(results);
    },
    signal,
  );
  if (!state.vocab && savedRows().length)
    loadGlossary().then(() => {
      if (!signal.aborted && !root.querySelector('.speaking') && $('libraryRows')) updateLibrary(results);
    });
  delegate(
    root,
    'input',
    '#savedSearch',
    (input, e) => {
      if (e.isComposing) return;
      query = input.value;
      limit = 18;
      stopSpeech();
      results();
    },
    signal,
  );
  delegate(
    root,
    'change',
    '#savedOrder',
    (input) => {
      sort = input.value;
      limit = 18;
      stopSpeech();
      results();
    },
    signal,
  );
  delegate(
    root,
    'click',
    '#clearSaved',
    () => {
      query = $('savedSearch').value = '';
      results();
      $('savedSearch').focus();
    },
    signal,
  );
  delegate(
    root,
    'click',
    '#savedMore',
    () => {
      limit += 18;
      results();
    },
    signal,
  );
  document.addEventListener(
    'keydown',
    (e) => {
      if (
        e.key === '/' &&
        !e.isComposing &&
        !e.ctrlKey &&
        !e.metaKey &&
        !$('dialog').open &&
        !e.target.matches('input,textarea,select') &&
        $('savedSearch')
      ) {
        e.preventDefault();
        $('savedSearch').focus();
      }
    },
    { signal },
  );
}
