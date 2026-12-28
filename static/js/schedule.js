// Wall clock calculations match tasks.SH (fixed UTC+08:00), even if Windows changes time zone.
const DAY = 86400000,
  OFFSET = 8 * 3600000;
const digits = (n) => String(n).padStart(2, '0');
export const cstDay = (ms = Date.now()) => new Date(ms + OFFSET).toISOString().slice(0, 10);
export const dayNumber = (day) => Date.parse(day + 'T00:00:00Z') / DAY;
export const addDays = (day, n) => new Date((dayNumber(day) + n) * DAY).toISOString().slice(0, 10);
export const weekIndex = (day) => (dayNumber(day) + 3) % 7; // Monday=0
export const monthStart = (day) => day.slice(0, 7) + '-01';
export function moveMonth(day, steps) {
  const d = new Date(monthStart(day) + 'T00:00:00Z');
  d.setUTCMonth(d.getUTCMonth() + steps);
  return d.toISOString().slice(0, 10);
}
export function monthGrid(day) {
  const start = monthStart(day);
  const offset = weekIndex(start);
  const size = Math.ceil((dayNumber(moveMonth(day, 1)) - dayNumber(start) + offset) / 7) * 7;
  return Array.from({ length: size }, (_, i) => addDays(start, i - offset));
}
// Day cursor navigation moves across month boundaries without selecting a date.
export function calendarTarget(day, key) {
  const offset = {
    ArrowLeft: -1,
    ArrowRight: 1,
    ArrowUp: -7,
    ArrowDown: 7,
    Home: -weekIndex(day),
    End: 6 - weekIndex(day),
  };
  if (Object.hasOwn(offset, key)) return addDays(day, offset[key]);
  if (key !== 'PageUp' && key !== 'PageDown') return '';
  const start = moveMonth(day, key === 'PageUp' ? -1 : 1);
  const last = dayNumber(moveMonth(start, 1)) - dayNumber(start);
  return addDays(start, Math.min(Number(day.slice(-2)), last) - 1);
}
function numbered(text) {
  if (!text) return 0;
  if (/^\d+$/.test(text)) return Number(text);
  const val = (t) => '零一二三四五六七八九'.indexOf(t.replace('两', '二'));
  if (!text.includes('十')) return val(text);
  const [tens, units] = text.split('十');
  return (tens ? val(tens) : 1) * 10 + (units ? val(units) : 0);
}

function validDay(year, month, day) {
  const iso = year + '-' + digits(month) + '-' + digits(day);
  if (year < 1971 || year > 9998 || !month || month > 12 || !day || day > 31) return '';
  return addDays(iso, 0) === iso ? iso : '';
}
const weekdays = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const normalize = (s) =>
  s.replace(/[０-９：／－]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xfee0)).replace(/\u3000/g, ' ');
function calendar(text, today) {
  const full = /(?<![\d./-])(?:(\d{4})\s*[-/年]\s*)?(\d{1,2})\s*[-/月]\s*(\d{1,2})(?:日|号)?(?![\d./-])/.exec(text);
  if (full) {
    // Do not turn fractions, chip dimensions, version numbers or ordinary ranges into dates.
    if (!full[1] && !full[0].includes('月') && (full.index !== 0 || !/^\s/.test(text.slice(full[0].length))))
      return null;
    const year = Number(full[1] || today.slice(0, 4));
    let day = validDay(year, Number(full[2]), Number(full[3]));
    if (day && !full[1] && day < today) day = validDay(year + 1, Number(full[2]), Number(full[3]));
    return { match: full, day };
  }
  const relative = /(大后天|后天|明天|明日|今天|今日|明(?=[早晚])|今(?=[早晚]))|\b(today|tomorrow)\b/i.exec(text);
  if (relative) {
    const key = relative[0].toLowerCase();
    const days = key === '大后天' ? 3 : key === '后天' ? 2 : /^明|tomorrow/.test(key) ? 1 : 0;
    return { match: relative, day: addDays(today, days) };
  }
  const weekly =
    /(下下|下|这|本|每)?(?:周|星期|礼拜)([一二三四五六日天])|\b(?:(this|next|every)\s+)?(mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\b/i.exec(
      text,
    );
  if (!weekly) return null;
  const prefix = (weekly[1] || weekly[3] || '').toLowerCase();
  const weekday = weekly[2]
    ? '一二三四五六日'.indexOf(weekly[2].replace('天', '日'))
    : weekdays.indexOf(weekly[4].toLowerCase().slice(0, 3));
  const diff = weekday - weekIndex(today);
  const explicit = ['下下', '下', '本', '这', 'this', 'next'].includes(prefix);
  const weeks = prefix === '下下' ? 2 : ['下', 'next'].includes(prefix) ? 1 : 0;
  return {
    day: addDays(today, explicit ? diff + weeks * 7 : (diff + 7) % 7),
    match: weekly,
    advance: explicit ? 0 : 7,
    weekly: ['每', 'every'].includes(prefix),
  };
}
function timeOfDay(text, hasDate) {
  const match =
    /(?<!\d)(凌晨|清晨|早上|上午|中午|下午|傍晚|晚上|晚|早|\bat\s+)?\s*([零一二两三四五六七八九十]{1,3}|\d{1,2})(?::(\d{2})(?!\d)|[点时](半|一刻|三刻|[零一二三四五六七八九十]{1,3}分|\d{1,2}分?)?|(?=\s*[ap]m\b))(\s*[ap]m\b)?/i.exec(
      text,
    );
  if (!match) return null;
  let hour = numbered(match[2]);
  const minutes = match[4]?.replace('分', '');
  const minute = match[3]
    ? Number(match[3])
    : minutes === '半'
      ? 30
      : minutes === '一刻'
        ? 15
        : minutes === '三刻'
          ? 45
          : numbered(minutes);
  const part = (match[5] || match[1] || '').trim().toLowerCase();
  if (/时$/.test(match[0]) && !part && !hasDate) return null;
  if (!part && !hasDate && match.index !== 0 && !match[3]) return null;
  if (
    !part &&
    !match[3] &&
    /^([个项条滴钟-]|问题|要求|注意|几|几率|[一二三四五六七八九十])/.test(text.slice(match.index + match[0].length))
  )
    return null;
  if (hour > 23 || hour < 0 || minute > 59 || minute < 0 || (/^[ap]m$/.test(part) && (hour > 12 || hour === 0)))
    return { match, time: '' };
  if (/^(下午|傍晚|晚|晚上|pm)$/.test(part) && hour < 12) hour += 12;
  if (part === '中午' && hour < 8) hour += 12;
  if (/^(凌晨|早上|上午|am)$/.test(part) && hour === 12) hour = 0;
  return { match, time: digits(hour) + ':' + digits(minute) };
}
function omit(text, m) {
  if (!m) return text;
  return text.slice(0, m.index) + ' ' + text.slice(m.index + m[0].length);
}
const tidy = (text) => text.replace(/^[\s,，、|;；:：]+|[\s,，、|;；:：]+$/g, '').replace(/\s+/g, ' ');
export function parseTask(raw, now = Date.now()) {
  const original = raw.trim(),
    text = normalize(original);
  if (!text) return null;
  const today = cstDay(now);
  const date = calendar(text, today);
  if (date && !date.day) return null;
  const dateFree = omit(text, date?.match);
  const clock = timeOfDay(dateFree, !!date);
  if (clock && !clock.time) return null;
  if (!clock && /(?:[0-9]:(?![0-9]{2})|(?:上午|下午|凌晨|晚上|早上|中午)\s*\d)/.test(dateFree)) return null;
  if (!date && !clock) return null;
  const remaining = omit(dateFree, clock?.match);
  if (calendar(remaining, today) || timeOfDay(remaining, !!date)) return null;
  const daily = /(每天|每日|\bdaily\b|\bevery day\b)/i.exec(remaining);
  const week = /(每周|每星期|\bweekly\b)/i.exec(remaining);
  if (daily && date?.weekly) return null;
  let day = date?.day || today;
  const time = clock?.time;
  const dueMs = Date.parse(day + 'T' + (time || '23:59') + ':00+08:00');
  if (dueMs + 59999 < now && (!date || date.advance)) day = addDays(day, date?.advance || 1);
  let title = tidy(omit(remaining, daily || week));
  let notes = '';
  const location =
    /(?:\s+[@＠]|(?:\s+|^)(?:地点|教室|位置)\s*:?\s*|\s+in\s+(?=(?:Room|Lab|Hall|Building)\b))((?:\S.*))$/i.exec(
      title,
    ) ||
    /\s+((?:主楼|理科|教学楼|会议室|实验楼|教室|逸夫|room\s*|lab\s*)[\u4e00-\u9fffA-Za-z ]{0,8}[-\d]{1,6}\s*[东南西北AB]?)$/i.exec(
      title,
    );
  if (location && location.index > 0) {
    notes = tidy(location[1]);
    title = tidy(title.slice(0, location.index));
  }
  if (!title || /^[早晚]$/.test(title) || (!time && /^(早|晚|上午|下午|中午)/.test(title))) return null;
  const kind = /(长期目标|长期任务|长期计划|\bgoal\b)/i.test(title)
    ? 'goal'
    : /(组会|会议|例会|开会|答辩|研讨会|讲座|上课|课程|监考|考试|面试|\b(?:meet(?:ing)?|class|lecture|seminar|interview|webinar|standup|exam)\b)/i.test(
          title,
        )
      ? 'event'
      : 'todo';
  return {
    title,
    notes,
    kind,
    dueAt: day + (time ? 'T' + time : ''),
    repeat: daily ? 'daily' : date?.weekly || week ? 'weekly' : 'none',
  };
}
