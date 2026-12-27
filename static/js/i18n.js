import { prefs } from './state.js';
import { SOURCE_ZH, CAT_INFO } from './names.js';
import { PLACE_ZH } from './places.js';

export const zh = () => prefs.langMode === 'zh';
export const en = () => prefs.langMode === 'en';
export const dual = () => prefs.langMode === 'bi';
// In bilingual mode, pair content, headings and navigation. Keep small controls in Chinese.
export const tr = (cn, english, both = cn) => (en() ? english : zh() ? cn : both);
export const locale = () => (en() ? 'en-GB' : 'zh-CN');
export const pageLabels = {
  map: ['探索', 'Explore'],
  brief: ['简报', 'Brief'],
  words: ['词本', 'Words'],
  tasks: ['清单', 'Tasks'],
  time: ['轻时', 'Time'],
  saved: ['收藏', 'Saved'],
};
export function pageName(page) {
  const [cn, english] = pageLabels[page];
  return tr(cn, english, cn + ' ' + english);
}
export function pair(row, key) {
  const raw = String(row[key] ?? '').trim();
  const chinese = row.lang === 'zh' || (!row.lang && /[\u3400-\u9fff]/.test(raw));
  const english = row[key + 'En'] || (!chinese ? raw : '');
  const cn = row[key + 'Zh'] || (chinese ? raw : '');
  const main = tr(cn, english, chinese ? cn || english : english || cn);
  return { main, sub: dual() && cn && english && cn !== english ? (chinese ? english : cn) : '', original: raw };
}
export function headline(row) {
  const title = pair(row, 'title');
  const clean = (s) =>
    String(s)
      .replace(/^(?:BREAKING|FLASH|JUST IN|URGENT|NEW)\s*:\s*/i, '')
      .trim();
  return {
    ...title,
    main: clean(title.main) || tr('暂无中文译文', 'Translation unavailable'),
    sub: clean(title.sub),
  };
}

export function age(s) {
  const minutes = Math.floor((Date.now() - Date.parse(s)) / 60000);
  if (!Number.isFinite(minutes)) return '—';
  if (minutes < 1) return tr('刚刚', 'Just now');
  const [qty, cn, e] =
    minutes < 60
      ? [minutes, '分钟', 'm']
      : minutes < 1440
        ? [Math.floor(minutes / 60), '小时', 'h']
        : [Math.floor(minutes / 1440), '天', 'd'];
  return qty + tr(cn + '前', e + ' ago');
}
export function full(s) {
  const d = new Date(s);
  return s && !Number.isNaN(+d)
    ? d.toLocaleString(locale(), { dateStyle: 'medium', timeStyle: 'short', hour12: false })
    : '—';
}
export function dateLabel(day, year = false, week = false) {
  const d = typeof day === 'string' ? new Date(day + 'T12:00:00') : day;
  return d && !Number.isNaN(+d)
    ? d.toLocaleDateString(locale(), {
        year: year ? 'numeric' : undefined,
        month: 'short',
        day: 'numeric',
        weekday: week ? 'short' : undefined,
      })
    : '—';
}
export const pad = (n) => String(n).padStart(2, '0');
export function localDay(d = new Date()) {
  return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
}
export function clock(value) {
  const s = Math.max(0, Math.floor(value || 0));
  return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60].map(pad).join(':');
}
export function short(value, compact = false) {
  const s = Math.max(0, Math.floor(value || 0));
  const h = Math.floor(s / 3600),
    m = Math.floor(s / 60) % 60;
  if (!compact && !en()) return h ? h + '小时' + (m ? m + '分' : '') : m ? m + '分钟' : s + '秒';
  return h ? h + 'h' + (m ? ' ' + m + 'm' : '') : m ? m + 'm' : s + 's';
}
export function category(raw) {
  const cat = Object.hasOwn(CAT_INFO, raw) ? CAT_INFO[raw] : CAT_INFO.World;
  return tr(cat.zh, cat.en, cat.zh + ' · ' + cat.en);
}
export const lookup = (dict, key) => (Object.hasOwn(dict, key) ? dict[key] : '');
export function sourceName(raw = '') {
  const name = String(raw).replace(/\s+(微博热搜|抖音热榜|百度贴吧|B站热搜|快手热榜|知乎热榜)$/, '');
  return en()
    ? name
    : name
        .split(' / ')
        .map((k) => lookup(SOURCE_ZH, k) || k)
        .join(' · ');
}
export function place(raw = 'Global', compact = false) {
  const parts = String(raw || 'Global')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
  const short = (parts[0] || 'Global').replace(/^\d+\s*km\s+[NSEW]{1,3}\s+of\s+/i, '');
  const clean = [short, ...parts.slice(1)];
  const cn = clean.map((k) => lookup(PLACE_ZH, k) || (/[\u3400-\u9fff]/.test(k) ? k : '')).filter(Boolean);
  const first = cn[0] || short;
  if (compact) {
    const label = short.length > 18 ? short.slice(0, 17) + '…' : short;
    return tr(first, label, first !== short && short.length < 16 ? first + ' ' + label : label);
  }
  return tr(cn.join(' · ') || short, parts.join(', '), first !== short ? first + ' · ' + short : short);
}
export function engagement(value = '') {
  const s = String(value);
  if (en())
    return s
      .replace(/([\d.]+)\s*万(热度|人|次)?/g, (_, n) =>
        new Intl.NumberFormat('en', { notation: 'compact' }).format(Number(n) * 1e4),
      )
      .replace(/热度/g, '')
      .replace(/[\u3400-\u9fff]+/g, '')
      .trim();
  return s.replace(
    /upvotes?|likes?|points?|comments?|searches|views?|boosts?|shares?|reposts?|posts?/gi,
    (w) =>
      ({
        upvote: '赞',
        like: '赞',
        point: '分',
        comment: '评论',
        searche: '搜索',
        view: '次观看',
        boost: '转发',
        share: '分享',
        repost: '转发',
        post: '帖子',
      })[w.toLowerCase().replace(/s$/, '')] || w,
  );
}
