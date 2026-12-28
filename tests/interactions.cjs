/* Exercises only the disposable service created by tests/edge.cjs. */
const assert = require('node:assert/strict');

async function watch(p) {
  await p.waitForSelector('.word');
  await p.evaluate(async () => {
    await document.fonts.ready;
    window.effects = { cuts: 0, checks: 0, max: 0, responses: [] };
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args) {
      const group = this.closest('button,article,section,#breakdown,.flash-stage') || this;
      window.effects.responses.push([group.id, this.className?.baseVal || this.className, args[1]?.duration]);
      return animate.apply(this, args);
    };
    new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const n of m.addedNodes) {
          if (n.classList?.contains('cut-stage')) window.effects.cuts++;
          if (n.classList?.contains('task-confirm')) window.effects.checks++;
        }
      }
      window.effects.max = Math.max(window.effects.max, document.querySelectorAll('.cut-stage').length);
    }).observe(document.body, { subtree: true, childList: true });
  });
}
async function clean(p) {
  await p.waitForFunction(() => !document.querySelector('.cut-stage, .slicing, .leaving, .task-confirm'));
  await p.waitForFunction(
    () => !document.getAnimations().some((a) => !(a instanceof CSSAnimation || a instanceof CSSTransition)),
  );
  assert.ok((await p.evaluate(() => window.effects.max)) <= 1);
}
async function visibility(p, value) {
  await p.evaluate((hidden) => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: hidden });
    document.dispatchEvent(new Event('visibilitychange'));
  }, value);
}
const termAt = (p) => p.locator('.flash-front strong').textContent();
const fire = (p, selector) =>
  p
    .locator(selector)
    .first()
    .evaluate((el) => el.click());

async function cards(p, makePage) {
  const card = p.locator('.word').nth(2);
  const mark = card.locator('[data-learn]');
  const term = await mark.getAttribute('data-learn');
  assert.equal(await mark.getAttribute('aria-pressed'), 'false');
  const action = '**/api/vocab/master';
  const cuts = () => p.evaluate(() => window.effects.cuts);
  // Failed saves leave no effects or false positives. A retry must still work.
  await p.route(action, (route) => route.abort(), { times: 1 });
  await mark.click();
  await p.waitForSelector('#toast:popover-open');
  assert.equal(await cuts(), 0);
  assert.equal(await mark.getAttribute('aria-pressed'), 'false');
  const observer = await makePage('#words');
  await watch(observer);
  await card.locator('[data-expand]').click();
  await card.evaluate((node) => {
    window.retained = node.querySelector('.word-notes');
  });
  let writes = 0;
  const count = (r) => {
    if (r.url().endsWith('/api/vocab/master')) writes++;
  };
  p.on('request', count);
  const result = p.waitForResponse((r) => r.url().endsWith('/api/vocab/master'));
  await mark.evaluate((button) => {
    button.click();
    button.click();
  });
  const response = await result;
  assert.ok(response.request().headers()['x-lexicon-version']);
  assert.equal((await response.json()).all, undefined);
  await p.waitForSelector('.word.mastered .cut-stage');
  assert.equal(await p.locator('.cut-stage .cut-piece').count(), 6);
  assert.equal(await p.getAttribute('.cut-stage', 'aria-hidden'), 'true');
  assert.equal(await card.locator('h2').textContent(), term);
  assert.ok(await p.evaluate(() => window.retained.isConnected));
  assert.equal(await mark.getAttribute('aria-pressed'), 'true');
  assert.equal(writes, 1);
  assert.equal(await cuts(), 1);
  await observer.waitForFunction(() => document.querySelectorAll('.word')[2].classList.contains('mastered'));
  assert.equal(await observer.evaluate(() => window.effects.cuts), 0);
  await observer.close();
  await mark.evaluate((el) => el.click());
  await p.waitForFunction(() => !document.querySelectorAll('.word')[2].classList.contains('mastered'));
  await clean(p);
  assert.equal(await cuts(), 1);
  assert.equal(writes, 2);
  assert.ok(await p.evaluate(() => window.retained.isConnected));
  p.off('request', count);

  // Undo while the fragments are in flight.
  await mark.evaluate((el) => el.click());
  await p.waitForSelector('.cut-stage');
  await mark.evaluate((el) => el.click());
  await p.waitForFunction(() => !document.querySelector('.slicing'));
  assert.equal(await mark.getAttribute('aria-pressed'), 'false');
  await p.check('#review');
  const before = await p.locator('.word').count();
  const successor = await p.locator('.word').nth(1).locator('h2').textContent();
  await p.evaluate(() => {
    window.retained = document.querySelectorAll('.word')[1];
  });
  await p.click('.word [data-learn]');
  await p.waitForSelector('.word.leaving .cut-stage');
  await fire(p, '.leaving [data-learn]');
  await clean(p);
  assert.equal(await p.locator('.word').count(), before - 1);
  assert.ok(await p.evaluate(() => window.retained.isConnected));
  assert.equal(await p.locator('.word h2').first().textContent(), successor);
  assert.ok(await p.evaluate(() => document.activeElement.matches('[data-learn]')));
  await p.click('[data-vtab="all"]');
  await p.waitForSelector('#moreWords');
  await p.click('.word [data-learn]');
  await p.waitForSelector('.word.leaving');
  await clean(p);
  assert.equal(await p.locator('.word').count(), 24);
  assert.equal(
    await p.evaluate(() => {
      const list = [...document.querySelectorAll('.word [data-expand]')].map((b) =>
        b.getAttribute('aria-controls'),
      );
      return list.every((id) => document.getElementById(id)) && new Set(list).size === list.length;
    }),
    true,
  );
  await p.click('[data-vtab="daily"]');
  await p.uncheck('#review');
  console.log('Save failure, double click, remote sync, undo, preserved DOM, filtering and pagination OK');
}

async function wrapCheck(p) {
  const previous = p.viewportSize();
  for (const [width, height] of [
    [320, 390],
    [360, 680],
    [390, 844],
  ]) {
    await p.setViewportSize({ width, height });
    const delta = await p.evaluate(async () => {
      const { cutWord, finishCut } = await import('/static/js/motion.js');
      const face = document.querySelector('.flash-front');
      const title = face.querySelector('strong');
      const original = title.textContent;
      const classes = title.className;
      try {
        title.textContent = 'machine-learning interatomic potential (MLIP)';
        title.classList.add('long-term');
        const before = face.scrollWidth;
        if (!cutWord(title)) throw Error('No effect for wrapped text');
        const frames = title.getAnimations({ subtree: true });
        let extra = 0;
        for (const ms of [60, 140, 210, 300, 380, 440]) {
          for (const a of frames) {
            a.pause();
            a.currentTime = ms;
          }
          extra = Math.max(extra, face.scrollWidth - before);
        }
        return extra;
      } finally {
        finishCut();
        title.textContent = original;
        title.className = classes;
      }
    });
    assert.ok(delta <= 1, 'Horizontal scroll in wrapped flashcard at ' + width);
  }
  await p.setViewportSize(previous);
}
async function flashcards(p) {
  await p.click('#toggleFlash');
  await wrapCheck(p);
  const first = await termAt(p);
  await p.keyboard.press('k');
  await p.waitForSelector('#studyDeck.leaving .flash-front .cut-stage');
  await p.keyboard.press('k');
  await p.keyboard.press('ArrowRight');
  assert.equal(await termAt(p), first);
  await clean(p);
  assert.notEqual(await termAt(p), first);
  await p.keyboard.press('Space');
  await p.waitForSelector('.flipped');
  await p.waitForTimeout(510);
  await p.click('#flashMaster');
  await p.waitForSelector('.flash-back .cut-stage');
  await p.keyboard.press('Escape');
  await p.waitForSelector('.word');
  await clean(p);
  await p.waitForTimeout(500);
  assert.equal(await p.locator('#studyDeck').count(), 0);
  await p.click('#toggleFlash');
  const second = await termAt(p);
  await p.keyboard.press('k');
  await p.waitForSelector('.leaving');
  await visibility(p, true);
  assert.equal(await p.locator('.leaving,.cut-stage').count(), 0);
  assert.notEqual(await termAt(p), second);
  await visibility(p, false);
  await p.keyboard.press('k');
  await p.waitForSelector('.leaving');
  await p.emulateMedia({ reducedMotion: 'reduce' });
  await p.waitForSelector('html.still', { state: 'attached' });
  await clean(p);
  const last = await termAt(p);
  const count = await p.evaluate(() => window.effects.cuts);
  await p.keyboard.press('k');
  await p.waitForFunction((t) => document.querySelector('.flash-front strong')?.textContent !== t, last);
  assert.equal(await p.evaluate(() => window.effects.cuts), count);
  await p.emulateMedia({ reducedMotion: 'no-preference' });
  await p.waitForFunction(() => !document.documentElement.classList.contains('still'));
  await p.keyboard.press('k');
  await p.waitForSelector('.leaving');
  await fire(p, '#nav-tasks');
  await p.waitForSelector('.task-row');
  await clean(p);
  await p.waitForTimeout(510);
  assert.ok(await p.locator('.task-row').count());
  console.log('Both flashcard faces, repeated K, Escape, hidden window, reduced motion and stale route OK');
}

async function extras(p) {
  await p.click('.task-row:not(.complete) .tickbox');
  await p.waitForFunction(() => window.effects.checks > 0);
  await clean(p);
  await p.click('#nav-time');
  await p.waitForSelector('[data-radial=hourly]');
  await p.click('[data-radial=hourly]');
  assert.ok(await p.evaluate(() => window.effects.responses.some(([id]) => id === 'breakdown')));
  await p.click('#nav-brief');
  await p.waitForSelector('.overview .gloss');
  await p.click('.overview .gloss');
  await p.click('#glossMark');
  await p.waitForSelector('#dialogTitle .cut-stage');
  await p.waitForSelector('#dialog', { state: 'hidden' });
  await p.click('#story-0 [data-save]');
  assert.ok(
    await p.evaluate(() =>
      window.effects.responses.some(([, cls, duration]) => cls === 'icon i-BookmarkCheck' && duration === 340),
    ),
  );
  await p.click('[data-jump=quiz]');
  await p.click('[data-reveal]');
  await p.click('[data-quiz]');
  assert.ok(await p.evaluate(() => window.effects.responses.some(([, cls]) => cls === 'solved')));
  await p.click('#nav-words');
  await p.waitForSelector('.word');
  const toggleMotion = async () => {
    await p.click('#options');
    await fire(p, '#motionOpt');
    await p.click('#dismiss');
  };
  await toggleMotion();
  await p.waitForSelector('html.still', { state: 'attached' });
  const before = await p.evaluate(() => [window.effects.cuts, window.effects.responses.length]);
  await p.click('#toggleFlash');
  await p.waitForSelector('#studyDeck');
  // Finish the remaining set without adding timers or entrance window.effects.
  while (await p.locator('#flashMaster').count()) {
    const old = await termAt(p);
    await p.keyboard.press('k');
    await p.waitForFunction((t) => document.querySelector('.flash-front strong')?.textContent !== t, old);
  }
  assert.ok(await p.locator('.study-done').isVisible());
  await p.click('#toggleFlash');
  await p.check('#review');
  await p.waitForSelector('#clearWords');
  assert.deepEqual(await p.evaluate(() => [window.effects.cuts, window.effects.responses.length]), before);
  await toggleMotion();
  await p.click('#clearWords');
  await p.waitForSelector('.word.mastered');
  await p.click('.word.mastered [data-learn]');
  await p.waitForSelector('.word:not(.mastered)');
  await p.click('#toggleFlash');
  await p.keyboard.press('k');
  await p.waitForSelector('.leaving');
  await p.waitForSelector('.study-done');
  await clean(p);
  assert.equal(await p.evaluate(() => document.activeElement.id), 'toggleFlash');
  console.log('Task completion, charts, glossary, save, quiz, app preference and final flashcard OK');
}

module.exports = async (makePage) => {
  const p = await makePage('#words');
  try {
    await watch(p);
    await cards(p, makePage);
    await flashcards(p);
    await extras(p);
    console.log('All interaction checks passed');
  } finally {
    await p.close();
  }
};
