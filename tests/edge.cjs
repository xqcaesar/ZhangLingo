/* Run with node tests/edge.cjs. Use a private temporary service on every run. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright-core');

const layouts = process.argv.includes('--layouts');
const screenshots = process.env.ZHANGLINGO_PREVIEWS;
const pages = {
  map: '.report',
  brief: '.entry',
  words: '.word',
  tasks: '.task-title',
  time: '.bar-slot',
  saved: '.saved-sheet',
};
const errors = [];
let passedScans = 0;
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function openFixture() {
  const args = ['-I', '-X', 'utf8', path.join(__dirname, 'ui_fixture.py')];
  if (process.argv.includes('--sample-seed')) args.push('--sample-seed');
  const proc = spawn(process.env.PYTHON || 'python', args, {
    stdio: ['pipe', 'pipe', 'inherit'],
    windowsHide: true,
  });
  const exited = once(proc, 'exit');
  try {
    const origin = await Promise.race([
      once(proc.stdout, 'data').then(([buf]) => buf.toString().trim()),
      exited.then(([code]) => {
        throw Error('Test service exited with code ' + code);
      }),
    ]);
    assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin) && !origin.endsWith(':17386'), 'Invalid test service URL');
    return {
      origin,
      async stop() {
        proc.stdin.end('\n');
        const [code] = await exited;
        assert.equal(code, 0, 'Test service did not shut down cleanly');
      },
    };
  } catch (e) {
    proc.stdin.end();
    throw e;
  }
}

async function newPage(browser, origin, software = false, hash = '') {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    locale: 'zh-CN',
    reducedMotion: 'no-preference',
  });
  page.setDefaultTimeout(8000);
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('response', (response) => {
    if (response.status() >= 400) errors.push(response.status() + ' ' + response.url());
  });
  await page.route('**/*', (route) => {
    const url = route.request().url();
    if (new URL(url).origin === origin) return route.continue();
    errors.push('Non-local request blocked');
    return route.abort();
  });
  await page.addInitScript((forceCanvas) => {
    // Test native TTS requests silently, including the text passed from a daily card.
    window.spoken = [];
    if (window.speechSynthesis)
      window.speechSynthesis.speak = (utterance) => {
        window.spoken.push({ text: utterance.text, lang: utterance.lang });
        setTimeout(() => utterance.onend?.(), 0);
      };
    window.earthFrames = 0;
    const clear = CanvasRenderingContext2D.prototype.clearRect;
    CanvasRenderingContext2D.prototype.clearRect = function (...args) {
      if (this.canvas.id === 'earth') window.earthFrames++;
      return clear.apply(this, args);
    };
    if (forceCanvas) {
      const get = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (kind, ...args) {
        return kind.startsWith('webgl') ? null : get.call(this, kind, ...args);
      };
    }
  }, software);
  if (layouts) await page.addInitScript({ path: require.resolve('axe-core/axe.min.js') });
  await page.goto(origin + hash);
  if (!hash) {
    await page.waitForSelector('.report');
    await page.waitForSelector('#surface[data-renderer]');
  }
  return page;
}
async function navigate(page, name) {
  await page.locator('#nav-' + name).click();
  await page.locator(pages[name]).first().waitFor();
}
async function action(page, endpoint, fn) {
  const wait = page.waitForResponse((r) => r.url().endsWith('/api/' + endpoint) && r.request().method() === 'POST');
  await fn();
  const response = await wait;
  assert.equal(response.status(), 200, endpoint);
  return response.json();
}
async function read(page, route) {
  return page.evaluate(async (key) => (await fetch('/api/' + key)).json(), route);
}
async function snapshot(page, name) {
  if (!screenshots) return;
  fs.mkdirSync(screenshots, { recursive: true });
  await page.mouse.move(1, 1);
  await page.evaluate(() => document.fonts.ready);
  await pause(580);
  await page.screenshot({ path: path.join(screenshots, name + '.png') });
}
async function accessibility(page, name) {
  if (!layouts) return;
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const issues = await page.evaluate(async () => {
    // Read final contrast after entry and flip transitions. Continuous motion
    // is intentionally ignored so an animated globe cannot block the check.
    const transient = document.getAnimations().filter((a) => a.effect?.getComputedTiming().endTime < 1100);
    await Promise.allSettled(transient.map((a) => a.finished));
    const scan = await window.axe.run(document, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'] },
    });
    return scan.violations.map((v) => [v.id, v.nodes[0].target, v.nodes[0].failureSummary]);
  });
  if (issues.length) errors.push([name, issues]);
  else passedScans++;
}

async function scanLayouts(page) {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const widths = [
    320, 360, 390, 416, 480, 540, 560, 600, 660, 720, 768, 820, 850, 851, 885, 930, 990, 991, 1024, 1100, 1131,
    1170, 1200, 1280, 1366, 1440, 1600, 1920, 2560,
  ];
  const sizes = [
    ...widths.map((w) => [w, w < 600 ? 800 : w <= 1280 ? 720 : 900]),
    ...[320, 430, 568, 740, 840, 920, 990, 1130, 1280].map((w) => [w, 390]),
  ];
  for (const lang of ['bi', 'en', 'zh']) {
    await page.setViewportSize({ width: 1440, height: 900 });
    if (lang !== 'bi') await page.click('[data-lang=' + lang + ']');
    for (const name of Object.keys(pages)) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await navigate(page, name);
      await page.evaluate(() => document.fonts.ready);
      await accessibility(page, lang + '-' + name);
      for (const [width, height] of sizes) {
        await page.setViewportSize({ width, height });
        const result = await page.evaluate(() => {
          const problems = [];
          for (const el of document.querySelectorAll(
            '#reading,#bar,#nav,#status,#main,#world,.tabline,.hero,.time-date,.actions',
          )) {
            if (el.offsetWidth && el.scrollWidth > el.clientWidth + 2) problems.push(el.id || el.className);
          }
          const box = (sel) => document.querySelector(sel).getBoundingClientRect();
          const last = box('#nav-saved'),
            tools = box('#tools');
          if (last.right > innerWidth || (last.right > tools.x && last.top < tools.bottom - 3))
            problems.push('navigation collides');
          return problems;
        });
        if (result.length) errors.push([lang, name, width, height, result]);
      }
    }
    console.log(lang, sizes.length * 6, 'layout checks and 6 accessibility scans');
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.click('[data-lang=bi]');
  await navigate(page, 'map');
}

async function mapAndReading(p) {
  const click = (sel) => p.locator(sel).first().click();
  assert.equal((await p.locator('#surface').getAttribute('data-renderer')) !== null, true);
  await p.waitForFunction(() => window.earthFrames > 0);
  await snapshot(p, 'map');
  if (screenshots) {
    await p.setViewportSize({ width: 390, height: 844 });
    await snapshot(p, 'compact');
    await p.setViewportSize({ width: 1440, height: 900 });
  }
  await click('#sources');
  await p.waitForSelector('.source-row');
  await accessibility(p, 'sources');
  await p.check('#failedOnly');
  assert.equal(await p.locator('.source-row').count(), 0);
  await p.keyboard.press('Escape');
  await click('#options');
  await p.waitForSelector('#autoStart');
  await accessibility(p, 'preferences');
  await p.keyboard.press('Escape');
  await click('#quitBtn');
  assert.equal(await p.evaluate(() => document.activeElement.id), 'cancelQuit');
  await accessibility(p, 'quit');
  await p.click('#cancelQuit');
  assert.equal(await p.evaluate(() => document.activeElement.id), 'quitBtn');
  await p.evaluate(() => (location.hash = 'map?story=story-0'));
  await p.waitForSelector('#storyTitle');
  assert.match(await p.innerText('#storyTitle'), /Tokyo/);
  await click('#back');
  await click('[data-scope=china]');
  assert.match(await p.locator('.report').first().innerText(), /地图|湿地|芯片|茶园/);
  await click('[data-scope=world]');
  await p.keyboard.press('/');
  await p.fill('#query', 'Tokyo');
  assert.equal(await p.locator('.report').count(), 1);
  await click('.report [data-story]');
  await p.waitForSelector('#storyTitle');
  await click('#detail [data-save]');
  await p.waitForSelector('#detail [data-save][aria-pressed="true"]');
  await accessibility(p, 'story');
  await click('#back');
  await p.keyboard.press('Escape');
  await click('[data-scope=hot]');
  await navigate(p, 'brief');
  const frames = await p.evaluate(() => window.earthFrames);
  await pause(180);
  assert.equal(await p.evaluate(() => window.earthFrames), frames, 'Globe drew after leaving Explore');
  assert.equal(
    await p.getAttribute('#story-0 [data-save]', 'aria-pressed'),
    'true',
    'Matching edition lost its bookmark',
  );
  await snapshot(p, 'brief');
  await click('.overview .gloss');
  await p.waitForSelector('#dialog[open]');
  assert.match(await p.innerText('#dialog'), /通量/);
  await accessibility(p, 'glossary');
  await p.keyboard.press('Escape');
  await click('[data-jump=quiz]');
  await click('[data-reveal]');
  await click('[data-quiz]');
  assert.match(await p.innerText('#quiz'), /1 \/ 1/);
  await click('#story-1 [data-save]');
  await navigate(p, 'saved');
  assert.equal(await p.locator('.saved-entry').count(), 2);
  assert.ok(
    await p
      .locator('.saved-entry .badge')
      .first()
      .innerText()
      .then((s) => s.includes('知')),
  );
  await snapshot(p, 'saved');
  await click('.saved-entry [data-save]');
  await click('#toast button');
  assert.equal(await p.locator('.saved-entry').count(), 2);
  await p.fill('#savedSearch', 'Tokyo');
  assert.equal(await p.locator('.saved-entry').count(), 1);
  await p.fill('#savedSearch', '');
  await navigate(p, 'brief');
  const doc = {
    ...(await read(p, 'state')).editions[0],
    title: 'Edited edition',
    titleZh: '修订版',
    overview: 'User text',
    overviewZh: '手工译文',
  };
  const attach = () =>
    p.setInputFiles('#issueFile', {
      name: 'example.json',
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify(doc)),
    });
  await attach();
  await accessibility(p, 'import');
  await p.click('#dialog [data-close]');
  assert.doesNotMatch(await p.innerText('.hero'), /Edited edition/);
  await attach();
  await action(p, 'import', () => click('#confirmImport'));
  await p.waitForSelector('text=修订版');
  assert.match(await p.innerText('.overview'), /手工译文/);
  assert.match(await p.innerText('#quiz'), /1 \/ 1/);
  await click('[data-lang=en]');
  assert.doesNotMatch(await p.innerText('.brief-sheet'), /手工译文|修订版/);
  await click('[data-lang=zh]');
  assert.doesNotMatch(await p.innerText('.brief-sheet'), /User text|Edited edition/);
  await click('[data-lang=bi]');
  console.log('Explore, bookmarks, brief import, glossary, quiz and language switching OK');
}

async function words(p) {
  await navigate(p, 'words');
  await snapshot(p, 'words');
  const card = p.locator('.word:not(.mastered)').first();
  const word = await card.locator('.word-term').textContent();
  await card.locator('[data-say]').first().click();
  assert.equal(await p.evaluate(() => window.spoken.at(-1)?.text), word);
  await card.locator('[data-expand]').click();
  assert.ok(await card.locator('.word-notes').isVisible());
  await p.click('#toggleFlash');
  await p.keyboard.press('Space');
  await p.waitForSelector('#flashCard3d.flipped');
  await accessibility(p, 'flash');
  assert.ok(await p.locator('.flash-front').evaluate((el) => el.inert));
  await snapshot(p, 'flash');
  await p.keyboard.press('ArrowRight');
  assert.notEqual(await p.textContent('.flash-front strong'), word);
  await p.keyboard.press('ArrowLeft');
  const marked = await action(p, 'vocab/master', () => p.keyboard.press('k'));
  assert(marked.mastered.includes(word));
  await p.waitForFunction((before) => document.querySelector('.flash-front strong')?.textContent !== before, word);
  await p.keyboard.press('Escape');
  await p.keyboard.press('/');
  await p.fill('#vocabSearch', '热');
  assert.equal(await p.evaluate(() => document.activeElement.id), 'vocabSearch');
  await p.fill('#vocabSearch', '');
  await p.click('[data-vtab=papers]');
  if ((await p.locator('[data-expand]').first().getAttribute('aria-expanded')) !== 'true')
    await p.locator('[data-expand]').first().click();
  assert.equal(await p.locator('.word-notes .link').first().getAttribute('href'), 'https://example.org/paper');
  await p.click('[data-vtab=daily]');
  const refill = await action(p, 'vocab/refill', () => p.click('#vocabRefill'));
  assert.ok(refill.replacedCount > 0);
  await p.click('#vocabCfgBtn');
  await accessibility(p, 'vocab-config');
  await p.click('[data-cfg-mode=extreme]');
  const changed = await action(p, 'vocab/config', () => p.click('#saveVocabCfg'));
  assert.ok(changed.daily.every((row) => row.level === 3));
  assert.equal(changed.profile.weights['3'], 100);
  await p.waitForSelector('#dialog', { state: 'hidden' });
  await p.click('#vocabNext');
  await p.waitForSelector('#vocabNext:not([disabled])');
  await action(p, 'vocab/stream', () => p.click('#vocabStreamBtn'));
  console.log('Words, spoken text, flip, refill and difficulty settings OK');
}

async function tasks(p) {
  await navigate(p, 'tasks');
  await snapshot(p, 'tasks');
  const original = await read(p, 'tasks');
  const goalLink = original.tasks.find((t) => t.kind === 'goal');
  await p.evaluate((id) => (location.hash = 'tasks?edit=' + id), goalLink.id);
  await p.waitForSelector('#edTaskProg');
  await accessibility(p, 'editor');
  assert.equal(await p.inputValue('#edTaskTitle'), goalLink.title);
  await p.keyboard.press('Escape');
  await p.keyboard.press('n');
  assert.equal(await p.evaluate(() => document.activeElement.id), 'taskNewTitle');
  await p.fill('#taskNewTitle', '明天下午3点 核对实验安排');
  await p.waitForSelector('#taskPreview');
  await snapshot(p, 'quick-add');
  await p.click('#moreTask');
  assert.match(await p.inputValue('#edTaskTime'), /^15:00/);
  await p.fill('#edTaskNotes', '实验楼 302');
  const result = await action(p, 'tasks', () => p.click('#saveTaskEdit'));
  assert.equal(result.activeCount, original.activeCount + 1);
  const id = result.createdId;
  const row = p.locator('[data-task-id="' + id + '"]');
  await row.waitFor();
  assert.match(await row.innerText(), /核对实验安排/);
  const update = (selector) => action(p, 'tasks/update', () => row.locator(selector).click());
  const snoozed = await update('[data-task-snooze]');
  assert.ok(snoozed.tasks.find((r) => r.id === id).snoozeUntil);
  await row.locator('.i-BellOff').waitFor();
  const awake = await update('[data-task-snooze]');
  assert.ok(!awake.tasks.find((r) => r.id === id).snoozeUntil);
  await row.locator('.task-title').click();
  await p.fill('#edTaskTitle', '更新实验安排');
  await action(p, 'tasks/update', () => p.click('#saveTaskEdit'));
  await row.locator('text=更新实验安排').waitFor();
  await row.locator('[data-task-del]').click();
  await accessibility(p, 'delete');
  await p.click('#cancelDelete');
  assert(await row.isVisible());
  await row.locator('[data-task-del]').click();
  await action(p, 'tasks/delete', () => p.click('#confirmDelete'));
  await row.waitFor({ state: 'detached' });
  await action(p, 'tasks/restore', () => p.click('#toast button'));
  await row.waitFor();
  await update('[data-task-toggle]');
  await row.waitFor({ state: 'detached' });
  await p.click('#toggleDoneTasks');
  await row.waitFor();
  await p.click('[data-tfilter=goal]');
  const goal = p.locator('[data-task-bump]').first();
  await action(p, 'tasks/update', () => goal.click());
  await p.click('[data-tfilter=all]');
  await p.click('#taskSearchBtn');
  await p.fill('#taskSearch', '更新实验');
  assert.equal(await p.locator('.task-row').count(), 1);
  await p.keyboard.press('Escape');
  await p.click('#nextMonth');
  await p.click('#thisMonth');
  console.log('Tasks, natural date, snooze, edit, cancel, delete, restore and goals OK');
}

async function multipleWindows(browser, origin, main) {
  const other = await newPage(browser, origin);
  await navigate(other, 'tasks');
  await other.fill('#taskNewTitle', '保留我正在输入的内容');
  const create = async (title) => {
    await main.fill('#taskNewTitle', title);
    return action(main, 'tasks', () => main.press('#taskNewTitle', 'Enter'));
  };
  const see = (id) => other.locator('[data-task-id="' + id + '"]').waitFor();
  const a = await create('双窗口自动同步检查');
  await see(a.createdId);
  assert.equal(await other.inputValue('#taskNewTitle'), '保留我正在输入的内容');
  // Hidden tabs suspend the stream. Visibility restoration obtains a fresh snapshot.
  const visibility = (hidden) =>
    other.evaluate((value) => {
      Object.defineProperty(document, 'hidden', { configurable: true, value });
      document.dispatchEvent(new Event('visibilitychange'));
    }, hidden);
  await visibility(true);
  const b = await create('在窗口隐藏时添加');
  await pause(300);
  assert.equal(await other.locator('[data-task-id="' + b.createdId + '"]').count(), 0);
  await visibility(false);
  await see(b.createdId);
  assert.equal(await other.inputValue('#taskNewTitle'), '保留我正在输入的内容');
  await other.close();
  console.log('Live task sync, hidden window, resume and draft persistence OK');
}

async function time(p) {
  await navigate(p, 'time');
  assert.equal(await p.locator('.heatmap button').count(), 31);
  assert.equal(await p.locator('.bar-slot').count(), 7);
  await snapshot(p, 'time');
  await p.click('[data-range="14"]');
  assert.equal(await p.locator('.bar-slot').count(), 14);
  await p.click('[data-radial=hourly]');
  assert.equal(await p.locator('.dial [data-hint]').count(), 24);
  await snapshot(p, 'hourly');
  await accessibility(p, 'hourly');
  await p.locator('.heatmap button').first().click();
  await p.waitForSelector('#timeSession[hidden]', { state: 'attached' });
  const historyDate = await p.inputValue('#stDateSel');
  assert.equal(await p.locator('.bar-slot').last().getAttribute('data-st-date'), historyDate);
  await p.selectOption('#stDateSel', { index: 0 });
  await p.locator('#timeSession').waitFor();
  await p.click('#timePrefs');
  await accessibility(p, 'time-preferences');
  await p.selectOption('#restInterval', '45');
  const cfg = await action(p, 'screentime/config', () => p.click('#saveTimeCfg'));
  assert.equal(cfg.config.remindMinutes, 45);
  await p.keyboard.press('/');
  await p.fill('#stSearchInput', 'Code');
  assert.equal(await p.locator('.app-row').count(), 1);
  assert.equal(await p.evaluate(() => document.activeElement.id), 'stSearchInput');
  await action(p, 'screentime/category', () => p.selectOption('[data-classify="Code.exe"]', 'media'));
  await p.waitForFunction(() => document.querySelector('[data-classify="Code.exe"]')?.value === 'media');
  const data = await read(p, 'screentime');
  assert.equal(data.apps.find((a) => a.exe === 'Code.exe').category, 'media');
  assert.equal(data.daysCount, 31);
  const csv = await p.evaluate(async () => (await fetch('/api/screentime/export.csv')).text());
  assert.equal(csv.trim().split('\n').length, 32);
  await p.click('#alerts');
  await accessibility(p, 'notices');
  await p.click('[data-rest-settings]');
  assert.equal(await p.inputValue('#restInterval'), '45');
  await p.keyboard.press('Escape');
  console.log('Usage, hourly dial, history, preferences, app categories and CSV OK');
}

async function coldStart(browser, origin, p) {
  const task = (await read(p, 'tasks')).tasks.find((r) => r.kind === 'goal');
  const goal = await newPage(browser, origin, false, '#tasks?edit=' + task.id);
  await goal.waitForSelector('#edTaskTitle');
  assert.equal(await goal.inputValue('#edTaskTitle'), task.title);
  assert.equal(new URL(goal.url()).hash, '#tasks');
  await goal.close();
  const report = await newPage(browser, origin, false, '#map?story=story-0');
  await report.waitForSelector('#storyTitle');
  assert.match(await report.innerText('#storyTitle'), /Tokyo/);
  assert.equal(new URL(report.url()).hash, '#map');
  await report.close();
  console.log('Cold starts from task and breaking-news desktop actions OK');
}

async function dock(p) {
  // Only the disposable fixture is connected to this page.
  const row = await p.evaluate(async () => {
    const send = async (key, body) =>
      (
        await fetch('/api/' + key, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        })
      ).json();
    await send('tasks', {
      kind: 'event',
      title: '测试日程 '.repeat(25),
      notes: '地点'.repeat(240),
      dueAt: new Date(Date.now() + 8 * 60000).toISOString(),
    });
    const data = await send('tasks/check', {});
    return data.pendingAlerts[0];
  });
  assert.ok(row.pendingPrompt?.subject);
  await p.locator('.dock-card').waitFor();
  assert.equal(await p.innerText('.dock-card h3'), row.title);
  await accessibility(p, 'reminder-dock');
  for (const width of [320, 390, 768, 1380]) {
    await p.setViewportSize({ width, height: 650 });
    const overflow = await p
      .locator('.dock-card')
      .evaluate((el) => el.scrollWidth > el.clientWidth + 2 || el.offsetHeight > 400);
    assert.equal(overflow, false, 'Reminder overflow at ' + width);
  }
  await p.click('[data-rem="collapse"]');
  await p.click('[data-rem="expand"]');
  const later = await action(p, 'tasks/update', () => p.click('[data-rem="later"]'));
  assert.ok(later.tasks.find((t) => t.id === row.id).snoozeUntil);
  console.log('Desktop reminder dock layout and actions OK');
}

async function fallback(browser, origin) {
  const p = await newPage(browser, origin, true);
  assert.equal(await p.locator('#surface').getAttribute('data-renderer'), 'canvas');
  await p.click('#plus');
  await p.click('#home');
  await p.click('[data-scope=china]');
  await p.emulateMedia({ reducedMotion: 'reduce' });
  await pause(400);
  const idle = await p.evaluate(() => window.earthFrames);
  await pause(280);
  assert.equal(await p.evaluate(() => window.earthFrames), idle, 'Reduced motion still drawing');
  await p.close();
  console.log('Canvas fallback and reduced-motion idle OK');
}

async function run() {
  const fixture = await openFixture();
  let browser;
  try {
    browser = await chromium.launch({
      channel: process.env.BROWSER_CHANNEL || 'msedge',
      headless: true,
      args: [
        '--disable-background-networking',
        '--disable-component-update',
        '--disable-sync',
        '--mute-audio',
        '--enable-unsafe-swiftshader',
      ],
    });
    const p = await newPage(browser, fixture.origin);
    if (layouts) await scanLayouts(p);
    await mapAndReading(p);
    await words(p);
    await tasks(p);
    await multipleWindows(browser, fixture.origin, p);
    await time(p);
    await coldStart(browser, fixture.origin, p);
    await fallback(browser, fixture.origin);
    await dock(p);
    if (layouts) console.log(passedScans, 'accessibility scans passed');
    assert.deepEqual(errors, []);
    console.log('All browser checks passed');
  } finally {
    try {
      await browser?.close();
    } finally {
      await fixture.stop();
    }
  }
}
run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
