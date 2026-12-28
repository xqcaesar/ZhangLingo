// Optional isolated Edge run. Keep the device-dependent numbers informational.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');

async function rendererMemory(session) {
  if (process.platform !== 'win32') return {};
  const { processInfo } = await session.send('SystemInfo.getProcessInfo');
  const ids = processInfo.filter((r) => r.type === 'renderer').map((r) => String(r.id));
  // The test browser has a single page plus an optional spare renderer.
  const script = `
import json, sys, win32api, win32process
samples = []
for pid in sys.argv[1:]:
    try:
        counters = win32process.GetProcessMemoryInfo(win32api.OpenProcess(0x410, False, int(pid)))
        samples.append([round(counters[k]/1048576, 2) for k in ('PagefileUsage', 'WorkingSetSize', 'PeakWorkingSetSize')])
    except win32api.error:
        pass
print(json.dumps(max(samples)))
`;
  const [privateMiB, workingMiB, peakWorkingMiB] = JSON.parse(
    execFileSync(process.env.PYTHON || 'python', ['-I', '-c', script, ...ids], {
      windowsHide: true,
      encoding: 'utf8',
    }),
  );
  return { privateMiB, workingMiB, peakWorkingMiB };
}

module.exports = async function measure(browser, origin) {
  const page = await browser.newPage({
    viewport: { width: 1366, height: 768 },
    locale: 'zh-CN',
    deviceScaleFactor: 2,
    reducedMotion: 'no-preference',
  });
  const errors = [];
  page.on('pageerror', (err) => errors.push(err.message));
  try {
    const system = await browser.newBrowserCDPSession();
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Performance.enable');
    await page.addInitScript(() => {
      localStorage.setItem('zhanglingo.prefs', JSON.stringify({ sfx: false }));
      performance.setResourceTimingBufferSize(1200);
    });
    await page.goto(origin + '/#words');
    // Locator waits do not keep a JS handle to the old card after removal.
    await page.locator('.word').first().waitFor();
    await page.evaluate(() => document.fonts.ready);
    async function sample(step) {
      await page.waitForTimeout(920);
      await cdp.send('HeapProfiler.collectGarbage');
      await page.waitForTimeout(120);
      await cdp.send('HeapProfiler.collectGarbage');
      const { metrics } = await cdp.send('Performance.getMetrics');
      const { nodes, jsEventListeners } = await cdp.send('Memory.getDOMCounters');
      const perf = Object.fromEntries(metrics.map((m) => [m.name, m.value]));
      const ui = await page.evaluate(() => ({
        effects: document.querySelectorAll('.cut-stage,.slicing,.leaving,.task-confirm').length,
        running: document.getAnimations().filter((a) => a.playState === 'running').length,
        vocabKiB: Math.round(
          performance
            .getEntriesByType('resource')
            .filter((r) => r.name.includes('/api/vocab'))
            .reduce((n, r) => n + r.decodedBodySize, 0) / 1024,
        ),
      }));
      assert.equal(ui.effects, 0);
      assert.equal(ui.running, 0);
      const sample = {
        step,
        ...(await rendererMemory(system)),
        heapMiB: +(perf.JSHeapUsedSize / 1048576).toFixed(3),
        nodes,
        jsEventListeners,
        layouts: perf.LayoutCount,
        ...ui,
      };
      console.log(JSON.stringify(sample));
      return sample;
    }
    const toggles = (steps, delay) =>
      page.evaluate(
        async ({ steps, delay }) => {
          const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
          const button = () => document.querySelector('.word [data-learn]');
          for (let i = 0; i < steps; i++) {
            const before = button().getAttribute('aria-pressed');
            const term = button().dataset.learn;
            button().click();
            const start = performance.now();
            while (!button() || button().getAttribute('aria-pressed') === before) {
              if (performance.now() - start > 4000) throw Error('No confirmation');
              await wait(10);
            }
            if (button().dataset.learn !== term) throw Error('Unexpected word change');
            await wait(delay);
          }
        },
        { steps, delay },
      );
    await toggles(4, 200);
    const warm = await sample('warm');
    for (let i = 1; i <= 6; i++) {
      await toggles(40, 85);
      await sample('edits-' + 40 * i);
    }
    for (let i = 1; i <= 4; i++) {
      await page.click('#toggleFlash');
      await page.locator('#flashCard3d').waitFor();
      await page.evaluate(async () => {
        for (let j = 0; j < 40; j++) {
          document.querySelector(j % 2 ? '#flashPrev' : '#flashNext').click();
          await new Promise((r) => setTimeout(r, 45));
        }
      });
      await page.click('#toggleFlash');
      await page.locator('.word').first().waitFor();
      await sample('flash-' + 40 * i);
    }
    const idle = await sample('idle');
    assert.equal(idle.jsEventListeners, warm.jsEventListeners);
    assert.ok(idle.nodes < warm.nodes + 100, 'Previous cards were retained');
    assert.ok(idle.heapMiB < warm.heapMiB + 2, 'Unexpected script heap growth');
    const { detachedNodes } = await cdp.send('DOM.getDetachedDomNodes');
    console.log('Detached trees:', detachedNodes.length);
    assert.deepEqual(errors, []);
    await system.detach();
  } finally {
    await page.close();
  }
};
