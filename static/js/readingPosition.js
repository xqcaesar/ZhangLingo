// A scroll offset alone drifts to another story when translations arrive or
// the text reflows. Keep the same item and position within its reading area.
export function keepReadingPlace(
  root = document.querySelector('#detail:not([hidden])') || document.getElementById('reading'),
) {
  if (!root?.scrollTop) return;
  const items = Array.from(root.querySelectorAll('[data-reading-key]'));
  if (!items.length) return;
  const padding = parseFloat(getComputedStyle(root).scrollPaddingTop) || 0;
  const margin = parseFloat(getComputedStyle(items[0]).scrollMarginTop) || 0;
  const boundary = root.getBoundingClientRect().top + padding + margin;
  const item = items.find((node) => node.getBoundingClientRect().bottom > boundary);
  if (!item) return;
  const before = item.getBoundingClientRect();
  const offset = before.top - boundary;
  const key = item.dataset.readingKey;
  return () => {
    const next = root.querySelector(`[data-reading-key="${CSS.escape(key)}"]`);
    if (!next) return;
    const after = next.getBoundingClientRect();
    const delta = offset < 0 && before.height ? (offset * after.height) / before.height : offset;
    root.scrollTop += after.top - boundary - delta;
  };
}
