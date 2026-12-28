import { $, all, delegate, esc, showTip, hideTip } from './ui.js';

// Keep the dial, its readout and the corresponding legend in sync while
// still allowing a click to apply a persistent filter to the ranking.
function highlight(point, active) {
  const panel = point.closest('.split-body');
  if (!panel) return;
  const readout = panel.querySelector('.ring-title');
  const entry = active ? point.dataset : readout.dataset;
  readout.querySelector('b').textContent = entry.value;
  readout.querySelector('span').textContent = entry.caption;
  panel.classList.toggle('inspecting', active);
  for (const other of all('[data-point]', panel)) {
    other.classList.toggle('highlight', active && other.dataset.point === point.dataset.point);
  }
}

function moveFocus(el, event) {
  const group = el.closest('[data-chart-keys]');
  if (!group || event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
  const points = all('[tabindex]', group);
  const row = group.matches('.heatmap') ? getComputedStyle(group).gridTemplateColumns.split(' ').length : 1;
  const index = points.indexOf(el);
  const moves = {
    ArrowLeft: index - 1,
    ArrowRight: index + 1,
    ArrowUp: index - row,
    ArrowDown: index + row,
    Home: 0,
    End: points.length - 1,
  };
  if (!Object.hasOwn(moves, event.key)) return;
  event.preventDefault();
  const next = points[Math.min(points.length - 1, Math.max(0, moves[event.key]))];
  if (next && next !== el) next.focus();
}

export function bindCharts(root, signal) {
  const focusItems = '[data-chart-keys] [tabindex]';
  delegate(root, 'keydown', focusItems, moveFocus, signal);
  delegate(
    root,
    'focusin',
    focusItems,
    (el) => {
      const group = el.closest('[data-chart-keys]');
      const previous = group.querySelector('[tabindex="0"]');
      if (previous !== el) {
        previous?.setAttribute('tabindex', '-1');
        el.setAttribute('tabindex', '0');
      }
    },
    signal,
  );
  for (const event of ['pointerover', 'focusin']) {
    delegate(
      root,
      event,
      '[data-hint],[data-point]',
      (el, e) => {
        if (el.contains(e.relatedTarget)) return;
        if (el.hasAttribute('data-point')) highlight(el, true);
        if (!el.dataset.hint) return;
        const [head, ...detail] = el.dataset.hint.split(' · ');
        const tipHtml = esc(head) + (detail.length ? '<span>' + esc(detail.join(' · ')) + '</span>' : '');
        const show = () => {
          if (signal.aborted || !el.isConnected) return;
          const ring = el.closest('.dial')?.getBoundingClientRect();
          const pos = ring ? { x: ring.left + ring.width / 2, y: ring.top > 90 ? ring.top : ring.bottom } : null;
          showTip(el, tipHtml, pos);
        };
        // Browser scrolling caused by focus finishes before we position the label.
        if (event === 'focusin')
          requestAnimationFrame(() => {
            if (document.activeElement === el && !$('dialog').open) show();
          });
        else show();
      },
      signal,
    );
  }
  for (const event of ['pointerout', 'focusout']) {
    delegate(
      root,
      event,
      '[data-hint],[data-point]',
      (el, e) => {
        if (el.contains(e.relatedTarget)) return;
        if (el.hasAttribute('data-point')) highlight(el, false);
        hideTip();
      },
      signal,
    );
  }
  root.addEventListener('scroll', hideTip, { signal, passive: true });
  window.addEventListener('resize', hideTip, { signal, passive: true });
}
