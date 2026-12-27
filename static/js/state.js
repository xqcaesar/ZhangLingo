// Only persistent client data lives here. Keep backward compatibility with the pre-rename profile.
export function load(key, fallback) {
  try {
    return (
      JSON.parse(localStorage.getItem('zhanglingo.' + key) ?? localStorage.getItem('dispatch.' + key)) ?? fallback
    );
  } catch {
    return fallback;
  }
}
export function save(key, value) {
  try {
    localStorage.setItem('zhanglingo.' + key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}
const initial = load('prefs', {});
export const prefs = {
  motion: initial.motion !== false,
  grid: initial.grid !== false,
  autoSpin: initial.autoSpin === true,
  sfx: initial.sfx !== false,
  rate: [0.75, 0.9, 1, 1.15, 1.3].includes(initial.rate) ? initial.rate : 0.9,
  langMode: ['en', 'zh', 'bi'].includes(initial.langMode) ? initial.langMode : 'bi',
};
export const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
export const motion = () => prefs.motion && !reduceMotion.matches;
export const pages = ['map', 'brief', 'words', 'tasks', 'time', 'saved'];
export const state = {
  page: '',
  online: false,
  ready: false,
  closed: false,
  data: { items: [], chinaItems: [], editions: [], health: [], options: {} },
  tasks: null,
  vocab: null,
  time: null,
  summary: null,
};
export const events = new EventTarget();
export const emit = (name, detail) => events.dispatchEvent(new CustomEvent(name, { detail }));
export const listen = (name, fn, signal) => events.addEventListener(name, (e) => fn(e.detail), { signal });
export function changePrefs(patch) {
  Object.assign(prefs, patch);
  if (!save('prefs', prefs)) emit('storageError');
  emit('prefs', patch);
}
