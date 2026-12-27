// Editorial policy is isolated from rendering and the globe. Do not impose a source quota on search.
export const domestic = (item) => item.region === 'china' || !!item.domesticSource;
export const rank = (a, b) =>
  (b.hotScore || 0) - (a.hotScore || 0) || Date.parse(b.published) - Date.parse(a.published);
const HOUR = 3600000;
export const fresh = (item, now) =>
  now - Date.parse(item.published) < 24 * HOUR && now - Date.parse(item.published) >= -60000;
export const breaking = (row, now) => row.level === 'critical' && now - Date.parse(row.published) < 6 * HOUR;
function byPlatform(items) {
  const queues = new Map();
  for (const row of items) {
    const key = row.platform === 'official' ? row.source : row.platform || row.source;
    if (!queues.has(key)) queues.set(key, []);
    queues.get(key).push(row);
  }
  const output = [];
  for (let i = 0; queues.size; i++) {
    for (const [key, q] of queues) {
      output.push(q[i]);
      if (i + 1 >= q.length) queues.delete(key);
    }
  }
  return output;
}

export function mix(items, now = Date.now()) {
  const ordered = [...items].sort(rank);
  const lead = ordered.find((r) => breaking(r, now));
  const rest = ordered.filter((r) => r !== lead);
  const wire = byPlatform(rest.filter((r) => r.sourceType !== 'social'));
  const social = rest.filter((r) => r.sourceType === 'social');
  const home = byPlatform(social.filter(domestic));
  const away = byPlatform(social.filter((r) => !domestic(r)));
  const stream = [];
  for (let i = 0; i < Math.max(home.length, away.length); i++) {
    if (home[i]) stream.push(home[i]);
    if (away[i]) stream.push(away[i]);
  }
  const feed = lead ? [lead] : [];
  if (!stream.length) return feed.concat(wire);
  const maxWire = Math.min(wire.length, Math.max(1, Math.round(stream.length / 7)));
  for (let i = 0; i < stream.length; i += 7) {
    feed.push(...stream.slice(i, i + 7));
    if (i / 7 < maxWire) feed.push(wire[i / 7]);
  }
  return feed;
}
