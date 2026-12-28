// Run before the app paints. Appearance is shared by local windows, independently
// of a window's language, speech playback and other active controls.
import { keepReadingPlace } from './readingPosition.js';
import { load, save, emit } from './state.js';

const system = matchMedia('(prefers-color-scheme: dark)');
export const looks = ['light', 'dark', 'auto'];
export const scales = ['standard', 'roomy', 'large'];
export let appearance;
export const isNight = () => document.documentElement.hasAttribute('data-night');

function apply(input) {
  const mode = looks.includes(input?.mode) ? input.mode : looks[0];
  const size = scales.includes(input?.size) ? input.size : scales[0];
  const restore = appearance && appearance.size !== size ? keepReadingPlace() : null;
  appearance = { mode, size };
  const night = mode === 'dark' || (mode === 'auto' && system.matches);
  const html = document.documentElement;
  html.toggleAttribute('data-night', night);
  html.dataset.size = size;
  document.querySelector('meta[name="theme-color"]').content = night ? '#101c30' : '#f6f8fc';
  restore?.();
  emit('appearance', appearance);
}

export function setAppearance(entry) {
  apply({ ...appearance, ...entry });
  if (!save('appearance', appearance)) emit('storageError');
  // Persist only explicit choices for future native notifications. Never
  // repost storage events, automatic OS changes or reading size adjustments.
  if (entry.mode) emit('nativeAppearance', appearance.mode);
}
system.addEventListener('change', () => {
  if (appearance.mode === 'auto') apply(appearance);
});
window.addEventListener('storage', (e) => {
  if (e.key === 'zhanglingo.appearance' || e.key === null) apply(load('appearance', {}));
});
apply(load('appearance', {}));
