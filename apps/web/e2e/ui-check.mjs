// Browser check for the TraceCarbon UI.
//
// Usage: start the API with a seeded database, then run `npm run test:e2e`.
//   .\.venv\Scripts\tracecarbon.exe demo seed --db data/tracecarbon.db --reset
//   .\.venv\Scripts\tracecarbon.exe serve --db data/tracecarbon.db
//   cd apps\web && npm run test:e2e
//
// Options (environment variables):
//   TRACECARBON_BASE_URL                 default http://127.0.0.1:8420
//   TRACECARBON_BROWSERS                 comma-separated list of browsers to run in turn:
//                                        `chromium` / `firefox` use Playwright's own browsers
//                                        (`npx playwright install chromium firefox`), `edge`
//                                        and `chrome` use locally installed executables. When
//                                        unset, a locally installed Edge/Chrome is used if
//                                        found, otherwise Playwright's bundled Chromium.
//   TRACECARBON_BROWSER_EXECUTABLE       explicit Chrome/Edge/Chromium executable (chromium engine)
//   TRACECARBON_SCREENSHOT_DIR           default ../../../docs/screenshots
//   TRACECARBON_E2E_STRICT_A11Y=1        treat moderate axe findings as failures too
//
// With TRACECARBON_BROWSERS set, pass names are prefixed with the browser name (for example
// `firefox-desktop-overview.png`) so several browsers never overwrite each other's
// screenshots or failure labels. The default local Edge/Chrome run keeps the unprefixed
// `desktop-*` / `mobile-*` names used for docs/screenshots.
//
// The check visits every screen at desktop and mobile widths, asserts the synthetic banner,
// fails on console or page errors, checks that form controls have accessible names, runs
// axe-core, and writes screenshots for review. It also captures the top 1600 px of the
// Services page's archived allocation-runs panel (`<pass>-archived-runs.png`).

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, firefox } from 'playwright';
import AxeBuilder from '@axe-core/playwright';

const here = path.dirname(fileURLToPath(import.meta.url));
const baseUrl = (process.env.TRACECARBON_BASE_URL ?? 'http://127.0.0.1:8420').replace(/\/$/, '');
const screenshotDir = path.resolve(here, process.env.TRACECARBON_SCREENSHOT_DIR ?? '../../../docs/screenshots');
const strictA11y = process.env.TRACECARBON_E2E_STRICT_A11Y === '1';
const ENGINES = { chromium, firefox };

function resolveBrowsers() {
  const explicitExe = process.env.TRACECARBON_BROWSER_EXECUTABLE;
  const requested = (process.env.TRACECARBON_BROWSERS ?? '')
    .split(',')
    .map((name) => name.trim().toLowerCase())
    .filter(Boolean);
  if (requested.length === 0) {
    const local = findExecutable();
    return [{ name: 'chromium', engine: 'chromium', executablePath: local, explicit: false }];
  }
  if (explicitExe && !fs.existsSync(explicitExe)) {
    throw new Error(`TRACECARBON_BROWSER_EXECUTABLE does not exist: ${explicitExe}`);
  }
  return requested.map((name) => {
    if (name === 'chromium' || name === 'edge' || name === 'chrome') {
      const executablePath = explicitExe ?? (name === 'chromium' ? undefined : findExecutable());
      if (!executablePath && name !== 'chromium') {
        throw new Error(
          `No local ${name} executable found. Set TRACECARBON_BROWSER_EXECUTABLE or use TRACECARBON_BROWSERS=chromium.`,
        );
      }
      return { name, engine: 'chromium', executablePath, explicit: true };
    }
    if (name === 'firefox') {
      // Firefox always uses Playwright's bundled build; the executable override is for Chromium.
      return { name: 'firefox', engine: 'firefox', executablePath: undefined, explicit: true };
    }
    throw new Error(`Unknown browser "${name}" in TRACECARBON_BROWSERS (supported: chromium, firefox, edge, chrome)`);
  });
}

function findExecutable() {
  const explicit = process.env.TRACECARBON_BROWSER_EXECUTABLE;
  if (explicit && fs.existsSync(explicit)) return explicit;
  const candidates =
    process.platform === 'win32'
      ? [
          'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
          'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
          'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
          'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
          path.join(process.env.LOCALAPPDATA ?? '', 'Google\\Chrome\\Application\\chrome.exe'),
        ]
      : process.platform === 'darwin'
        ? [
            '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
            '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
            '/Applications/Chromium.app/Contents/MacOS/Chromium',
          ]
        : ['/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/microsoft-edge'];
  return candidates.find((candidate) => candidate && fs.existsSync(candidate));
}

async function api(pathname) {
  const response = await fetch(`${baseUrl}${pathname}`);
  if (!response.ok) throw new Error(`API ${pathname} returned HTTP ${response.status}`);
  return response.json();
}

const failures = [];
function check(condition, message) {
  if (!condition) failures.push(message);
}

/** Wait until no skeleton/loading panel is on screen (every panel's data has arrived). */
async function settle(page) {
  await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0, undefined, {
    timeout: 20000,
  });
}

async function scanControls(page, route) {
  return page.evaluate((routeName) => {
    const results = [];
    const visible = (el) => {
      const style = window.getComputedStyle(el);
      const rect = el.getBoundingClientRect();
      return style.visibility !== 'hidden' && style.display !== 'none' && rect.width > 0 && rect.height > 0;
    };
    const describe = (el) => {
      const id = el.getAttribute('id');
      const tag = el.tagName.toLowerCase();
      const type = el.getAttribute('type');
      return `${tag}${type ? `[type=${type}]` : ''}${id ? `#${id}` : ''}`;
    };
    for (const el of document.querySelectorAll('input, select, textarea')) {
      if (!visible(el)) continue;
      if (el.getAttribute('type') === 'hidden') continue;
      const labelled =
        el.getAttribute('aria-label') ||
        el.getAttribute('aria-labelledby') ||
        el.getAttribute('title') ||
        (el.getAttribute('id') && document.querySelector(`label[for="${CSS.escape(el.getAttribute('id'))}"]`)) ||
        el.closest('label');
      if (!labelled) results.push(`${routeName}: form control without a label: ${describe(el)}`);
    }
    for (const el of document.querySelectorAll('button, a[href]')) {
      if (!visible(el)) continue;
      const name = (el.getAttribute('aria-label') ?? el.textContent ?? '').trim();
      if (!name && !el.getAttribute('title')) results.push(`${routeName}: control without a name: ${describe(el)}`);
    }
    return results;
  }, route);
}

async function runPass(browser, passName, viewport) {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const page = await context.newPage();

  const consoleErrors = [];
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });
  page.on('pageerror', (error) => consoleErrors.push(`pageerror: ${error.message}`));
  page.on('requestfailed', (request) => {
    // In-flight requests cancelled by fast navigation are reported as errors by both engines:
    // Chromium uses net::ERR_ABORTED, Firefox uses NS_BINDING_ABORTED. Only report real failures.
    const errorText = request.failure()?.errorText ?? '';
    if (errorText !== 'net::ERR_ABORTED' && errorText !== 'NS_BINDING_ABORTED') {
      consoleErrors.push(`requestfailed: ${request.url()} ${errorText}`);
    }
  });

  const overview = await api('/api/v1/overview');
  const traces = await api('/api/v1/traces?limit=1');
  if (!traces.traces?.length) throw new Error('No traces stored. Seed the demo first: tracecarbon demo seed --db data/tracecarbon.db --reset');
  const traceId = traces.traces[0].trace_id;

  const routes = [
    { name: 'overview', hash: '#/overview', waitFor: '.kpi' },
    { name: 'services', hash: '#/services', waitFor: 'table tbody tr' },
    { name: 'traces', hash: '#/traces', waitFor: 'table tbody tr' },
    { name: 'trace-detail', hash: `#/traces/${traceId}`, waitFor: '.waterfall-row' },
    { name: 'measurements', hash: '#/measurements', waitFor: 'table tbody tr' },
    { name: 'sci', hash: '#/sci', waitFor: '.history-item' },
    { name: 'integrations', hash: '#/integrations', waitFor: '.adapter-card' },
  ];

  for (const route of routes) {
    await page.goto(`${baseUrl}/${route.hash}`, { waitUntil: 'domcontentloaded' });
    await page.waitForSelector(route.waitFor, { timeout: 15000 });
    // Wait for every data-driven panel to finish loading, not just the first one.
    await settle(page);
    await page.waitForTimeout(200);

    const headerText = (await page.locator('main').innerText()).slice(0, 400);
    check(headerText.length > 0, `${passName} ${route.name}: main content is empty`);

    if (overview.synthetic_data_present) {
      const stripText = await page.locator('.synthetic-strip').innerText().catch(() => '');
      check(/synthetic/i.test(stripText), `${passName} ${route.name}: synthetic banner missing`);
    }

    for (const problem of await scanControls(page, `${passName}/${route.name}`)) failures.push(problem);

    await page.screenshot({ path: path.join(screenshotDir, `${passName}-${route.name}.png`), fullPage: true });
  }

  // Trace detail interaction: select a non-root span and confirm the panel updates.
  await page.goto(`${baseUrl}/#/traces/${traceId}`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.waterfall-row');
  await settle(page);
  const rows = page.locator('.waterfall-row');
  const rowCount = await rows.count();
  check(rowCount >= 2, `${passName} trace-detail: expected at least two spans in the demo trace, found ${rowCount}`);
  if (rowCount >= 2) {
    await rows.nth(1).click();
    await page.waitForTimeout(200);
    const selectedName = await page.locator('.waterfall-row[aria-pressed="true"] .wf-title').innerText();
    const panelText = await page.locator('.span-detail').innerText();
    check(panelText.includes(selectedName), `${passName} trace-detail: selected span "${selectedName}" is not shown in the detail panel`);
    await page.screenshot({ path: path.join(screenshotDir, `${passName}-trace-detail-selected.png`), fullPage: true });
  }

  // Archived allocation-runs panel on the Services page: it opens the latest run by default.
  await page.goto(`${baseUrl}/#/services`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#archived-run-totals', { timeout: 15000 });
  await settle(page);
  await page.waitForTimeout(150);
  for (const problem of await scanControls(page, `${passName}/archived-runs`)) failures.push(problem);
  const archivedPanel = page
    .locator('.panel')
    .filter({ has: page.getByRole('heading', { name: 'Archived allocation runs' }) });
  const archivedBox = await archivedPanel.evaluate((element) => {
    const rect = element.getBoundingClientRect();
    return { x: rect.left + window.scrollX, y: rect.top + window.scrollY, width: rect.width, height: rect.height };
  });
  // Top 1600px of the panel: the full share table is many screens tall (paginated, up to 50 rows).
  await page.screenshot({
    path: path.join(screenshotDir, `${passName}-archived-runs.png`),
    fullPage: true,
    clip: { x: archivedBox.x, y: archivedBox.y, width: archivedBox.width, height: Math.min(archivedBox.height, 1600) },
  });

  // Measurements interaction: select the first observation.
  await page.goto(`${baseUrl}/#/measurements`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('table tbody tr');
  await page.locator('table tbody tr').first().click();
  await page.waitForSelector('.detail-drawer', { timeout: 10000 });
  await settle(page);
  await page.waitForTimeout(150);
  for (const problem of await scanControls(page, `${passName}/measurement-detail`)) failures.push(problem);
  await page.screenshot({ path: path.join(screenshotDir, `${passName}-measurement-detail.png`), fullPage: true });

  // SCI interaction: incomplete example must refuse a result, complete example must produce one.
  await page.goto(`${baseUrl}/#/sci`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('form');
  await page.getByRole('button', { name: 'Load missing-M example' }).click();
  await page.getByRole('button', { name: 'Calculate and record SCI' }).click();
  await page.waitForSelector('.result-card.is-incomplete', { timeout: 10000 });
  const incompleteText = await page.locator('.result-card').innerText();
  check(/No SCI result produced/i.test(incompleteText), `${passName} sci: missing-M report should produce no result`);
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(screenshotDir, `${passName}-sci-incomplete.png`), fullPage: true });

  await page.getByRole('button', { name: 'Load synthetic complete example' }).click();
  await page.getByRole('button', { name: 'Calculate and record SCI' }).click();
  await page.waitForFunction(
    () => {
      const card = document.querySelector('.result-card');
      return card !== null && !card.classList.contains('is-incomplete') && /derived result/.test(card.textContent ?? '');
    },
    undefined,
    { timeout: 10000 },
  );
  const completeText = await page.locator('.result-card').innerText();
  check(/0\.25/.test(completeText), `${passName} sci: complete synthetic example should show 0.25`);
  for (const problem of await scanControls(page, `${passName}/sci-result`)) failures.push(problem);
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(screenshotDir, `${passName}-sci-result.png`), fullPage: true });

  // Accessibility scan (axe-core, WCAG 2.0/2.1 A + AA rules).
  const axeRoutes = [
    ['overview', '#/overview'],
    ['services', '#/services'],
    ['traces', '#/traces'],
    ['trace-detail', `#/traces/${traceId}`],
    ['measurements', '#/measurements'],
    ['sci', '#/sci'],
    ['integrations', '#/integrations'],
  ];
  for (const [name, hash] of axeRoutes) {
    await page.goto(`${baseUrl}/${hash}`, { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('main h1', { timeout: 15000 });
    await settle(page);
    await page.waitForTimeout(150);
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze();
    for (const violation of results.violations) {
      const line = `${passName} a11y ${name}: [${violation.impact}] ${violation.id} — ${violation.help} (${violation.nodes.length} node${violation.nodes.length === 1 ? '' : 's'})`;
      const blocking = violation.impact === 'critical' || violation.impact === 'serious' || (strictA11y && violation.impact === 'moderate');
      if (blocking) {
        const targets = violation.nodes.slice(0, 3).map((node) => node.target.join(' ')).join(' | ');
        failures.push(`${line} → ${targets}`);
      } else {
        console.log(`  note ${line}`);
      }
    }
  }

  for (const message of consoleErrors) failures.push(`${passName}: console error: ${message}`);

  await context.close();
}

async function main() {
  fs.mkdirSync(screenshotDir, { recursive: true });
  const health = await api('/api/v1/health').catch((error) => {
    throw new Error(`Cannot reach ${baseUrl}: ${error.message}. Start the API first.`);
  });
  const browsers = resolveBrowsers();
  console.log(`TraceCarbon UI check · ${baseUrl} · API ${health.version} · schema ${health.schema_version}`);
  console.log(
    `Browsers: ${browsers
      .map((browser) => `${browser.name}${browser.executablePath ? ` (${browser.executablePath})` : ' (Playwright bundled)'}`)
      .join(', ')}`,
  );
  console.log(`Screenshots: ${screenshotDir}`);

  for (const browser of browsers) {
    const engine = ENGINES[browser.engine];
    const options = { headless: true };
    if (browser.executablePath) options.executablePath = browser.executablePath;
    const instance = await engine.launch(options);
    const prefix = browser.explicit ? `${browser.name}-` : '';
    try {
      await runPass(instance, `${prefix}desktop`, { width: 1440, height: 1000 });
      await runPass(instance, `${prefix}mobile`, { width: 390, height: 844 });
    } finally {
      await instance.close();
    }
  }

  if (failures.length > 0) {
    console.error(`\nUI check failed with ${failures.length} problem${failures.length === 1 ? '' : 's'}:`);
    for (const failure of failures) console.error(` - ${failure}`);
    process.exitCode = 1;
  } else {
    console.log('\nUI check passed: routes rendered, interactions worked, no console errors, no serious/critical axe violations.');
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
