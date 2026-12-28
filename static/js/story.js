import { readingButton } from './readingTools.js';
import { state } from './state.js';
import { place, headline, pair, category, tr, sourceName, full, dual, zh, engagement } from './i18n.js';
import { esc, btn, link, icon } from './ui.js';
import { saveButton, sourceLinks } from './library.js';
import { platformSvg } from './badges.js';
import { highlighter } from './glossary.js';
import { audioButton } from './speech.js';

export function listenStory(row) {
  const texts = ['title', 'summary'].map((key) => pair(row, key));
  const use = (lang, k) => row[k + (lang === 'zh' ? 'Zh' : 'En')] || ((row.lang || 'en') === lang ? row[k] : '');
  const text = (lang) =>
    ['title', 'summary']
      .map((k) => use(lang, k))
      .filter(Boolean)
      .join(lang === 'zh' ? '。' : '. ');
  if (!dual())
    return audioButton(
      texts
        .map((r) => r.main)
        .filter(Boolean)
        .join(zh() ? '。' : '. '),
      tr('朗读', 'Listen'),
      zh() ? 'zh' : 'en',
    );
  return audioButton(text('en'), '听英文') + audioButton(text('zh'), '听中文', 'zh');
}
export function bodyText(row, mark) {
  const { main, sub, original } = pair(row, 'summary');
  const missing = original
    ? tr('暂时没有中文译文，可查看来源。', 'No English translation yet. Open the source for details.')
    : tr('来源仅提供标题，请前往原文阅读。', 'Only a headline is available. Open the source for the full story.');
  return `<p class="story-text">${mark(main || missing)}</p>${sub ? `<p class="translation" lang="${row.lang === 'zh' ? 'en' : 'zh-CN'}">${esc(sub)}</p>` : ''}`;
}
export function detail(row, list) {
  const title = headline(row);
  const mark = highlighter();
  const similar = list
    .filter((x) => x.id !== row.id && x.location && x.location === row.location && row.location !== 'Global')
    .slice(0, 4);
  const stats = engagement(row.engagement);
  const terms =
    state.vocab?.all
      .filter((w) => {
        const text = ((row.titleEn || row.title) + ' ' + (row.summaryEn || row.summary || '')).toLowerCase();
        return text.includes(w.term.toLowerCase());
      })
      .slice(0, 4) || [];
  return `<div class="story-nav spread">
     ${btn(tr('返回列表', 'Back to feed'), 'ArrowLeft', 'id="back"', 'text')}
     <div class="row">${readingButton()}${saveButton(row.id, true)}</div>
    </div>
    <article class="story" data-reading-key="detail-${esc(row.id)}">
     <div class="row"><div class="badge">${platformSvg(row.platform)}</div>
       <div class="fill"><strong class="break">${esc(sourceName(row.source))}</strong>
       <p class="hint">${esc(category(row.category))} · ${esc(place(row.location))}</p></div></div>
     <h1 id="storyTitle" tabindex="-1">${mark(title.main)}</h1>
     ${title.sub ? `<h2 lang="${row.lang === 'zh' ? 'en' : 'zh-CN'}">${esc(title.sub)}</h2>` : ''}
     <p class="story-date hint">${row.observedAt || row.timeKind === 'observed' ? tr('收录于 ', 'Seen ') : ''}${esc(full(row.published))}${stats ? ' · ' + esc(stats) : ''}</p>
     ${bodyText(row, mark)}
     <div class="actions">${listenStory(row)}
       ${link(row.url, row.coverage ? tr('查看相关报道', 'Read coverage') : tr('阅读原文', 'Open source'), 'btn main')}</div>
     ${row.sources?.length ? `<div class="citations">${sourceLinks(row)}</div>` : ''}
     ${row.via ? `<p class="hint">${tr('来自 ', 'Via ')}${esc(row.via)}</p>` : ''}
     ${
       terms.length && !zh()
         ? `<div class="more-stories"><h3>${tr('相关术语', 'In this story')}</h3><div class="actions">
       ${terms.map((w) => btn(w.term, '', `data-term="${esc(w.term.toLowerCase())}"`, 'mini')).join('')}</div></div>`
         : ''
     }
     ${
       similar.length
         ? `<div class="more-stories"><h3>${tr('同一地区', 'More from this region')}</h3>${similar
             .map(
               (s) => `<button data-story="${esc(s.id)}">${esc(headline(s).main)}${icon('ChevronRight')}</button>`,
             )
             .join('')}</div>`
         : ''
     }
    </article>`;
}
