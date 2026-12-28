import { get, post } from './api.js';
import { state, emit } from './state.js';

// A version per collection prevents a slow read from undoing a newer edit.
const version = { news: 0, tasks: 0, vocab: 0, time: 0 };
const route = { news: 'state', tasks: 'tasks', vocab: 'vocab' };
const timers = {};
let source,
  fallback,
  watchdog,
  poll,
  clockTimer,
  retry,
  timeDay = '',
  newsVersion = '';
let lastActive = 0;
const visible = () => !document.hidden && !state.closed;
function onScreen(key) {
  if (key === 'time') return state.page === 'time';
  // An open reader can still mark terms in a vocabulary popup.
  if (key === 'vocab')
    return state.page === 'words' || (!!state.vocab && ['map', 'brief', 'saved'].includes(state.page));
  return true;
}

function delayed(key, ms = 80) {
  clearTimeout(timers[key]);
  if (key === 'vocab' && !onScreen(key)) state.vocab = null;
  if (!visible() || !onScreen(key)) return;
  timers[key] = setTimeout(() => refresh(key), ms);
}
function accept(key, payload, action) {
  if (key === 'news') {
    const previous = state.data;
    state.data = payload;
    state.online = state.ready = true;
    if (payload.screentimeSummary) setSummary(payload.screentimeSummary);
    const stamp = [
      payload.checked,
      payload.translationsPending,
      payload.items.length,
      payload.chinaItems.length,
      ...payload.editions.map((ed) => ed.date + ed.asOf + ed.title),
    ].join('|');
    if (newsVersion !== stamp || !previous.now) {
      newsVersion = stamp;
      emit('news');
    }
    emit('status');
  } else {
    state[key] = payload;
    if (key === 'time') timeDay = payload.isToday ? '' : payload.selectedDate;
    if (key === 'tasks') {
      state.data.tasksSummary = payload;
      emit('status');
    } else if (key === 'time' && payload.isToday) {
      setSummary({ ...state.summary, ...payload, today: payload.today });
    }
    emit(key, action);
  }
}
export async function refresh(key = 'news', day) {
  if (state.closed) return;
  if (day !== undefined && key === 'time') timeDay = day;
  const path = key === 'time' ? 'screentime' + (timeDay ? '?date=' + encodeURIComponent(timeDay) : '') : route[key];
  const id = ++version[key];
  clearTimeout(timers[key]);
  try {
    const payload = await get(path, key === 'vocab' ? state.vocab : undefined);
    if (id === version[key] && !state.closed) accept(key, payload);
    return payload;
  } catch (error) {
    if (id !== version[key] || state.closed) return;
    if (key === 'news') {
      state.online = false;
      state.ready = true;
      emit('status');
    }
    if (key === 'time') timeDay = state.time?.isToday ? '' : state.time?.selectedDate || '';
    emit('failed', { key, error });
  }
}
export async function mutate(key, path, body) {
  const id = ++version[key];
  try {
    const data = await post(path, body, key === 'vocab' ? state.vocab : undefined);
    // Concurrent windows may have edited different records during the request.
    // Display the confirmed change immediately, then reconcile via the event stream.
    if (!state.closed) {
      const concurrent = id !== version[key];
      ++version[key];
      accept(key, data, { path, body });
      // The normal event already schedules a single consolidated read.
      if (concurrent || !source || source.readyState !== EventSource.OPEN) delayed(key, 180);
    }
    return data;
  } catch (error) {
    delayed(key);
    throw error;
  }
}

function setSummary({ today, activeSec, idleSec, isIdle, isLocked, fgApp, sessionSec, ramMB, saveError }) {
  state.summary = { today, activeSec, idleSec, isIdle, isLocked, fgApp, sessionSec, ramMB, saveError };
  lastActive = performance.now();
  emit('summary');
}
export function elapsed() {
  if (!state.online || !state.summary || state.summary.isIdle || state.summary.isLocked) return 0;
  return Math.min(16, Math.max(0, Math.floor((performance.now() - lastActive) / 1000)));
}

function handle({ data }) {
  const update = JSON.parse(data);
  if ('news' in update || 'day' in update) {
    newsVersion = '';
    delayed('news');
  }
  if ('scan' in update) state.data.scanning = update.scan;
  if ('options' in update) state.data.options = update.options;
  if ('tasks' in update || 'day' in update) delayed('tasks');
  // Batch consecutive confirmations into one read without dropping concurrent edits.
  if ('vocab' in update || 'day' in update) delayed('vocab', 260);
  if ('rest' in update) state.data.restAlert = update.rest;
  if (update.summary) {
    setSummary(update.summary);
    if (!timeDay) delayed('time', 180);
  }
  if ('time' in update || 'day' in update) delayed('time');
  emit('status');
}
export function shutdown() {
  if (state.closed) return;
  state.closed = true;
  state.online = false;
  pause();
  emit('shutdown');
}
function reconcile() {
  refresh();
  if (state.page === 'tasks') refresh('tasks');
  if (state.page === 'time') refresh('time');
  if (onScreen('vocab')) refresh('vocab');
  else state.vocab = null;
}
function connect() {
  if (!visible()) return;
  const degraded = () => {
    if (!visible()) return;
    source?.close();
    source = null;
    clearTimeout(watchdog);
    if (!fallback) {
      reconcile();
      fallback = setInterval(reconcile, 15000);
    }
    clearTimeout(retry);
    retry = setTimeout(connect, 20000);
  };
  if (!window.EventSource) {
    degraded();
    return;
  }
  const client = (source = new EventSource('/api/events'));
  watchdog = setTimeout(degraded, 2500);
  client.addEventListener('ready', () => {
    if (client !== source || !visible()) return;
    clearTimeout(watchdog);
    clearInterval(fallback);
    fallback = 0;
    reconcile();
  });
  client.addEventListener('shutdown', () => {
    if (source === client) shutdown();
  });
  client.onmessage = (event) => {
    if (source === client) handle(event);
  };
  client.onerror = () => {
    if (source === client) degraded();
  };
}
function pause() {
  source?.close();
  source = null;
  clearTimeout(watchdog);
  clearTimeout(retry);
  clearInterval(poll);
  clearInterval(fallback);
  clearInterval(clockTimer);
  Object.values(timers).forEach(clearTimeout);
  poll = fallback = 0;
}
function resume() {
  if (!visible() || poll) return;
  connect();
  let minutes = 0;
  poll = setInterval(() => {
    if (++minutes % 5 === 0 || !state.online) refresh();
    if (state.page === 'tasks') refresh('tasks');
    emit('minute');
    emit('status');
  }, 60000);
  clockTimer = setInterval(() => emit('tick'), 1000);
}
export function startSync() {
  document.addEventListener('visibilitychange', () => (document.hidden ? pause() : resume()));
  window.addEventListener('pageshow', resume);
  window.addEventListener('pagehide', pause);
  resume();
}
