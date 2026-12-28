import { load, save, state, emit, listen } from './state.js';
import { sourceName, tr, place, lookup, category, headline, engagement } from './i18n.js';
import { SOURCE_ZH } from './names.js';
import { small, esc, picked, toast, warn, link, stamp, all, btn } from './ui.js';
import { pop } from './motion.js';
import { playSfx } from './effects.js';
import { platformSvg } from './badges.js';

const readSaved = () => Object.values(load('saved', {})).filter((r) => r && typeof r.id === 'string');
export function newsRows() {
  return [...state.data.items, ...state.data.chinaItems];
}
export function savedRows() {
  const recent = new Map(newsRows().map((r) => [r.id, r]));
  return readSaved()
    .reverse()
    .map((r) => {
      const fresh = recent.get(r.id);
      if (!fresh || fresh.title !== r.title) return r;
      // Previously cached translations may have arrived after the bookmark was made.
      return {
        ...fresh,
        ...r,
        titleEn: r.titleEn || fresh.titleEn,
        titleZh: r.titleZh || fresh.titleZh,
        summaryEn: r.summaryEn || fresh.summaryEn,
        summaryZh: r.summaryZh || fresh.summaryZh,
      };
    });
}
let saved = new Map(readSaved().map((r) => [r.id, r]));
// A curated edition and a live feed can refer to one story under two IDs.
// Keep the original bookmark intact even after the story ages out of the feed.
const related = new Map();
listen('news', () => {
  related.clear();
  for (const ed of state.data.editions) {
    for (const { id, relatedId } of ed.stories)
      if (relatedId) {
        related.set(id, relatedId);
        related.set(relatedId, id);
      }
  }
});
function savedId(id) {
  return saved.has(id) ? id : related.get(id) || id;
}
export function storyById(id) {
  return (
    newsRows().find((r) => r.id === id) ||
    state.data.editions.flatMap((ed) => ed.stories).find((r) => r.id === id) ||
    saved.get(id)
  );
}
export function saveButton(id, full = false) {
  const has = saved.has(savedId(id));
  const caption = has ? tr('取消收藏', 'Remove bookmark') : tr('收藏', 'Save');
  const attrs = `data-save="${esc(id)}" ${picked(has)}`;
  const cls = 'bookmark' + (has ? ' saved' : '');
  if (full)
    return btn(
      has ? tr('已收藏', 'Saved') : caption,
      has ? 'BookmarkCheck' : 'Bookmark',
      attrs + ` title="${esc(caption)}"`,
      cls,
    );
  return small(has ? 'BookmarkCheck' : 'Bookmark', caption, attrs, cls);
}
export function libraryChanged(rows = readSaved()) {
  saved = new Map(rows.map((r) => [r.id, r]));
  for (const el of all('[data-save]')) {
    const focus = el === document.activeElement;
    const template = document.createElement('template');
    template.innerHTML = saveButton(el.dataset.save, el.classList.contains('btn'));
    const replacement = template.content.firstElementChild;
    el.replaceWith(replacement);
    if (focus) replacement.focus({ preventScroll: true });
  }
  emit('library');
}
export function toggleSave(id, restore = null) {
  const data = readSaved();
  const storedId = savedId(id);
  const index = data.findIndex((r) => r.id === storedId || r.id === id);
  if (restore && index !== -1) return;
  const row = index !== -1 ? data[index] : restore?.row || storyById(id);
  if (!row) {
    warn(tr('这条内容已经过期', 'This story has expired.'));
    return;
  }
  if (index !== -1) data.splice(index, 1);
  else if (restore) data.splice(restore.index, 0, restore.row);
  else data.push({ ...row, savedAt: new Date().toISOString() });
  if (!save('saved', Object.fromEntries(data.map((r) => [r.id, r])))) {
    emit('storageError');
    return;
  }
  libraryChanged(data);
  if (index !== -1) {
    toast(tr('已移出收藏', 'Removed from saved'), {
      label: tr('撤销', 'Undo'),
      run: () => toggleSave(id, { row, index }),
    });
  } else {
    for (const button of all('[data-save].saved')) {
      if (button.dataset.save === id && button.offsetWidth) pop(button.querySelector('.icon'));
    }
    playSfx('ding');
    toast(restore ? tr('已恢复收藏', 'Bookmark restored') : tr('已加入收藏', 'Saved to your library'));
  }
}
export function matches(r, query) {
  return [
    r.title,
    r.titleEn,
    r.titleZh,
    r.summary,
    r.summaryEn,
    r.summaryZh,
    r.location,
    place(r.location),
    r.source,
    lookup(SOURCE_ZH, r.source),
    r.platform,
    r.category,
    category(r.category),
  ]
    .join(' ')
    .toLowerCase()
    .includes(query);
}
export function sourceLinks(row) {
  const sources = new Map([[row.url, sourceName(row.source)]]);
  for (const source of row.sources || [])
    if (!sources.has(source.url)) sources.set(source.url, sourceName(source.name));
  return [...sources].map(([url, name]) => link(url, name)).join('');
}
export function reportRow(row) {
  const title = headline(row);
  const site = sourceName(row.source);
  const popular = engagement(row.engagement);
  const urgent = row.level === 'critical';
  const extra = urgent
    ? `<span class="flag">${tr('突发', 'Breaking')}</span>`
    : row.edition
      ? `<span class="edition-flag">${tr('简报', 'Brief')}</span>`
      : '';
  return `<article class="report${urgent ? ' critical' : ''}" data-id="${esc(row.id)}">
    <div class="badge">${platformSvg(row.platform)}</div>
    <div class="report-copy">
      <div class="byline row"><span class="ellipsis">${esc(site)}</span>${extra}
      ${popular ? `<span class="engage ellipsis">${esc(popular)}</span>` : ''}${stamp(row.published)}</div>
      <h2><button type="button" data-story="${esc(row.id)}" data-focus="row-${esc(row.id)}">${esc(title.main)}</button></h2>
      ${title.sub ? `<p lang="${row.lang === 'zh' ? 'en' : 'zh-CN'}">${esc(title.sub)}</p>` : ''}
    </div>
    ${saveButton(row.id)}
  </article>`;
}
