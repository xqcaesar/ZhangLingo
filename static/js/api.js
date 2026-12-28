export class ApiError extends Error {
  constructor(status, message) {
    super(message || String(status));
    this.status = status;
  }
}
async function request(route, init, timeout, previous) {
  // Reuse only this request's own verified copy, even if another window
  // changes the vocabulary or the user leaves the page while fetching.
  const version = previous?.lexiconVersion;
  if (version) init.headers = { ...init.headers, 'X-Lexicon-Version': version };
  const response = await fetch('/api/' + route, {
    cache: 'no-store',
    credentials: 'same-origin',
    signal: AbortSignal.timeout(timeout),
    ...init,
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new ApiError(response.status, detail.error);
  }
  const data = await response.json();
  if (version && version === data.lexiconVersion) {
    data.all ??= previous.all;
    data.daily ??= previous.daily;
  }
  return data;
}
export const get = (route, previous) => request(route, {}, 15000, previous);
export const post = (route, body = {}, previous) =>
  request(
    route,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    },
    route === 'vocab/stream' ? 600000 : 30000,
    previous,
  );
