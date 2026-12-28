// Optional local diagnostic. Measure real overlay paints, not just callback
// frequency. Only assert activity and suspension, never a hardware-specific FPS.
const assert = require('node:assert/strict');

module.exports = async function measure(open) {
  const setups = [
    [1440, 900, 1, 'light'],
    [1366, 768, 1.5, 'dark'],
    [1920, 1080, 2, 'light'],
    [1440, 900, 1, 'canvas'],
  ];
  for (const [width, height, deviceScaleFactor, mode] of setups) {
    const page = await open(mode === 'canvas', { viewport: { width, height }, deviceScaleFactor });
    try {
      await page.evaluate(async (dark) => {
        const { setAppearance } = await import('/static/js/appearance.js');
        setAppearance({ mode: dark ? 'dark' : 'light' });
        await document.fonts.ready;
      }, mode === 'dark');
      await page.waitForTimeout(500);
      const data = await page.evaluate(async () => {
        const spin = document.querySelector('#spinBtn');
        const surface = document.querySelector('#surface');
        const samples = (window.earthSamples = []);
        spin.click();
        const start = performance.now();
        do {
          await new Promise(requestAnimationFrame);
        } while (samples.length < 192 && performance.now() - start < 8000);
        spin.click();
        window.earthSamples = null;
        const times = samples.slice(11);
        if (times.length < 2) return null;
        const elapsed = times.at(-1) - times[0];
        const gaps = times
          .slice(1)
          .map((t, i) => t - times[i])
          .sort((a, b) => a - b);
        return {
          renderer: surface.dataset.renderer,
          intervals: gaps.length,
          fps: Number(((1000 * gaps.length) / elapsed).toFixed(2)),
          p90ms: Number(gaps[Math.floor(0.9 * gaps.length)].toFixed(2)),
        };
      });
      assert.ok(data, 'Globe did not animate');
      await page.waitForTimeout(600);
      const idle = await page.evaluate(() => window.earthFrames);
      await page.waitForTimeout(900);
      const idleDraws = (await page.evaluate(() => window.earthFrames)) - idle;
      console.log(JSON.stringify({ width, height, deviceScaleFactor, mode, ...data, idleDraws }));
      assert.equal(idleDraws, 0, 'Globe continued painting when still');
    } finally {
      await page.close();
    }
  }
};
