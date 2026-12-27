export class ApiError extends Error {
  constructor(status, message) {
    super(message || String(status));
    this.status = status;
  }
}
async function request(route, init, timeout) {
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
  return response.json();
}
export const get = (route) => request(route, {}, 15000);
export const post = (route, body = {}) =>
  request(
    route,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    },
    route === 'vocab/stream' ? 600000 : 30000,
  );
