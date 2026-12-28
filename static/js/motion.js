import { listen, motion, state } from './state.js';

// One short response per target. Never keep a tick loop or retain detached views.
const active = new Map();
const canPlay = () => !state.closed && !document.hidden && motion();
function play(target, frames, duration, delay = 0) {
  if (!target?.isConnected || !target.animate || !canPlay()) return;
  active.get(target)?.cancel();
  if (active.size >= 12) {
    const first = active.keys().next().value;
    active.get(first).cancel();
    active.delete(first);
  }
  const effect = target.animate(frames, {
    duration,
    delay,
    fill: 'backwards',
    easing: 'cubic-bezier(.22,.72,.26,1)',
  });
  active.set(target, effect);
  effect.oncancel = effect.onfinish = () => {
    if (active.get(target) === effect) active.delete(target);
  };
  return effect;
}

export function pop(target) {
  play(target, { scale: ['.78', '1.14', '.98', '1'], rotate: ['-7deg', '4deg', '0deg', '0deg'] }, 340);
}

export function arrive(target, direction = 0) {
  play(target, { translate: [direction ? direction * 18 + 'px 0' : '0 8px', '0 0'], opacity: [0.55, 1] }, 230);
}

export function revealRows(root) {
  if (!root || !canPlay()) return;
  // Restrict compositing to the first visible rows, never the whole list.
  for (let i = 0; i < Math.min(3, root.children.length); i++) {
    play(root.children[i], { translate: ['0 7px', '0 0'], opacity: [0.65, 1] }, 210, 36 * i);
  }
}

export function closeGap(card) {
  if (!canPlay()) return;
  let { left } = card.getBoundingClientRect();
  let next = card.nextElementSibling;
  for (let i = 0; next && i < 4; i++, next = next.nextElementSibling) {
    const { left: x, top } = next.getBoundingClientRect();
    if (top > innerHeight) break;
    // Avoid sliding an entire row across the viewport at column breaks.
    play(next, { translate: [x > left ? '18px 0' : '0 12px', '0 0'] }, 235, i * 22);
    left = x;
  }
}

export function progressFrom(bar, previous) {
  if (!bar || previous == null || bar.style.width === previous) return;
  play(bar, { width: [previous, bar.style.width] }, 380);
}

// The row itself may already have moved into a collapsed "Completed" group.
let check;
export function confirmTask(checkbox) {
  if (!checkbox?.isConnected || !canPlay() || !checkbox.animate) return;
  const rect = checkbox.getBoundingClientRect();
  if (!rect.width || rect.bottom < 0 || rect.top > innerHeight) return;
  check?.remove();
  const badge = document.createElement('span');
  badge.className = 'task-confirm';
  badge.setAttribute('aria-hidden', 'true');
  badge.style.left = rect.left + rect.width / 2 + 'px';
  badge.style.top = rect.top + rect.height / 2 + 'px';
  badge.append(checkbox.querySelector('svg').cloneNode(true));
  document.body.append(badge);
  check = badge;
  const effect = play(
    badge,
    [
      { transform: 'scale(.57)', opacity: 0 },
      { transform: 'scale(1.08)', opacity: 1, offset: 0.26 },
      { transform: 'scale(1)', opacity: 1, offset: 0.6 },
      { transform: 'translateY(-14px) scale(.87)', opacity: 0 },
    ],
    455,
  );
  const remove = () => {
    badge.remove();
    if (check === badge) check = null;
  };
  effect.addEventListener('finish', remove, { once: true });
  effect.addEventListener('cancel', remove, { once: true });
}

// A single cut across the application, even during fast keyboard input.
// State is already committed. Only presentation may be deferred.
let endCut;
export function finishCut() {
  endCut?.();
}
export function clearMotion() {
  finishCut();
  check?.remove();
  check = null;
  for (const effect of active.values()) effect.cancel();
  active.clear();
}
export function bindMotion() {
  document.addEventListener(
    'click',
    (e) => {
      const button = e.target.closest(
        'button:is(.btn,.square,.known,.example-toggle,.bookmark), .segment button, .mapcontrols button',
      );
      if (!button || button.matches(':disabled,[aria-disabled="true"],.spin')) return;
      play(button, { scale: ['.955', '1.018', '1'] }, 210);
    },
    true,
  );
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) clearMotion();
  });
  window.addEventListener('pagehide', clearMotion);
  listen('shutdown', clearMotion);
  listen('prefs', () => {
    if (!motion()) clearMotion();
  });
}

// Top and bottom share the same diagonal. Each piece uses the heading's
// font and wrapping, so no rasterized text, font measurements or canvas.
const shards = [
  ['0 0, 35% 0, 29% 58%, 0 70%', -0.68, -0.57, -13],
  ['35% 0, 63% 0, 69% 42%, 29% 58%', -0.08, -0.88, 8],
  ['63% 0, 100% 0, 100% 30%, 69% 42%', 0.62, -0.69, 14],
  ['0 70%, 29% 58%, 38% 100%, 0 100%', -0.54, 0.7, 10],
  ['29% 58%, 69% 42%, 62% 100%, 38% 100%', 0.14, 0.88, -7],
  ['69% 42%, 100% 30%, 100% 100%, 62% 100%', 0.71, 0.53, -12],
];
export function cutWord(heading, leaving = null, onDone) {
  finishCut();
  if (!canPlay() || !heading?.isConnected || !CSS.supports('clip-path', 'polygon(0 0, 100% 0, 0 100%)'))
    return false;
  const { width, height, top, bottom } = heading.getBoundingClientRect();
  if (!width || !height || bottom <= 0 || top >= innerHeight) return false;
  const stage = document.createElement('span');
  stage.className = 'cut-stage';
  stage.setAttribute('aria-hidden', 'true');
  const face = heading.closest('.flash-front');
  if (face) {
    const margin = Math.floor((face.clientWidth - heading.offsetWidth) / 2);
    stage.style.overflowClipMargin = Math.max(0, margin - 1) + 'px';
  }
  const word = heading.textContent;
  const angle = -Math.atan2(0.4 * heading.offsetHeight, heading.offsetWidth);
  stage.style.setProperty('--cut-angle', angle + 'rad');
  const distance = heading.closest('.flash-stage') ? 1 : 0.61;
  for (const [polygon, x, y, rotation] of shards) {
    const shard = document.createElement('span');
    shard.className = 'cut-piece';
    shard.dataset.text = word;
    shard.style.clipPath = 'polygon(' + polygon + ')';
    shard.style.setProperty(
      '--scatter',
      `translate(${x * distance}em, ${y * distance}em) rotate(${rotation * distance}deg)`,
    );
    stage.append(shard);
  }
  const slash = document.createElement('span');
  slash.className = 'cut-slash';
  stage.append(slash);
  heading.classList.add('slicing');
  heading.append(stage);
  leaving?.classList.add('leaving');
  const finish = () => {
    if (endCut !== finish) return;
    endCut = null;
    clearTimeout(timer);
    stage.remove();
    heading.classList.remove('slicing');
    leaving?.classList.remove('leaving');
    if (heading.isConnected) onDone?.();
  };
  endCut = finish;
  // Also completes when CSS animations are suppressed or interrupted.
  const timer = setTimeout(finish, 465);
  return true;
}
