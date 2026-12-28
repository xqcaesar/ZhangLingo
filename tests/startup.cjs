/* Only use the disposable Edge fixture. No production port, data or browser profile. */
const assert = require('node:assert/strict');

module.exports = async function startup(browser, origin) {
  assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin) && !origin.endsWith(':17386'));
  const fresh = async (options = {}) => {
    const page = await browser.newPage({ locale: 'zh-CN', ...options });
    page.setDefaultTimeout(9000);
    return page;
  };
  const failures = [];
  async function cold(hash, selector) {
    // Playwright routing serializes much of a real browser's initial burst.
    // Use the fixture's local-only CSP and assets directly for these loads.
    const page = await fresh();
    try {
      page.on('pageerror', (e) => failures.push(e.message));
      page.on('requestfailed', (r) => {
        if (r.url().startsWith(origin + '/static/')) failures.push([r.url(), r.failure()?.errorText]);
      });
      await page.goto(origin + '/#' + hash);
      await page.waitForSelector(selector);
      assert.equal(await page.locator('#nav > a').count(), 6);
      assert.equal(await page.locator('#startup').count(), 0);
      assert.equal(await page.evaluate(() => history.state?.zlStartupRetry), undefined);
    } finally {
      await page.close();
    }
  }
  for (let i = 0; i < 6; i++) await Promise.all([cold('tasks', '.task-title'), cold('brief', '.entry')]);
  assert.deepEqual(failures, []);
  console.log('12 cold launches in pairs loaded without a failed static request');

  const transient = await fresh();
  try {
    let attempts = 0;
    const { tasks } = await (await transient.request.get(origin + '/api/tasks')).json();
    const goal = tasks.find((t) => t.kind === 'goal');
    await transient.route('**/static/globe.js', (route) =>
      ++attempts === 1 ? route.abort('connectionrefused') : route.continue(),
    );
    await transient.goto(origin + '/#tasks?edit=' + goal.id);
    await transient.waitForSelector('#edTaskTitle');
    assert.equal(await transient.inputValue('#edTaskTitle'), goal.title);
    assert.equal(new URL(transient.url()).hash, '#tasks');
    assert.equal(attempts, 2);
    assert.equal(await transient.locator('#startup').count(), 0);
    assert.equal(await transient.evaluate(() => history.state?.zlStartupRetry), undefined);
  } finally {
    await transient.close();
  }

  const blocked = await fresh({ viewport: { width: 320, height: 420 }, reducedMotion: 'reduce' });
  try {
    let attempts = 0;
    await blocked.addInitScript(() => {
      localStorage.setItem('zhanglingo.appearance', JSON.stringify({ mode: 'dark', size: 'large' }));
      localStorage.setItem('zhanglingo.prefs', JSON.stringify({ langMode: 'en' }));
    });
    await blocked.route('**/static/js/badges.js', (route) => {
      attempts++;
      return route.abort('connectionrefused');
    });
    await blocked.goto(origin + '/#words');
    await blocked.waitForSelector('#startup[data-failed] #startupRetry:visible');
    assert.equal(await blocked.innerText('#startupTitle'), 'Could not load the interface');
    assert.ok(await blocked.evaluate(() => document.documentElement.hasAttribute('data-night')));
    assert.ok(await blocked.locator('#startup').evaluate((e) => e.scrollWidth === e.clientWidth));
    await blocked.waitForTimeout(950);
    assert.equal(attempts, 2, 'Do not reload in a loop');
    await blocked.unroute('**/static/js/badges.js');
    await blocked.click('#startupRetry');
    await blocked.waitForSelector('.word');
    assert.equal(new URL(blocked.url()).hash, '#words');
    assert.equal(await blocked.locator('#startup').count(), 0);
  } finally {
    await blocked.close();
  }
  const offline = await fresh();
  try {
    await offline.route('**/static/app.js*', (route) => route.abort('connectionrefused'));
    await offline.route('**/api/status', (route) => route.abort('connectionrefused'));
    await offline.goto(origin + '/#brief');
    await offline.waitForSelector('#startup[data-failed] #startupRetry:visible');
    assert.equal(await offline.innerText('#startupTitle'), '本机服务未连接');
    assert.equal(new URL(offline.url()).hash, '#brief');
  } finally {
    await offline.close();
  }
  const noScript = await fresh({ javaScriptEnabled: false });
  try {
    await noScript.goto(origin);
    assert.ok(await noScript.locator('#startupRetry').isVisible());
    assert.match(await noScript.innerText('#startup'), /启用 JavaScript/);
  } finally {
    await noScript.close();
  }
  console.log(
    'Module retry, desktop link, persistent failure, manual recovery, offline and script-free fallback OK',
  );
};
