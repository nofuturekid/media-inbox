import { chromium, expect, test, type BrowserContext, type Worker } from '@playwright/test';
import path from 'node:path';

/** Loads the browser extension from the repository and uses it against the real server. */
const server = 'http://127.0.0.1:8797';
const folder = path.resolve(import.meta.dirname, '../../extension');

let context: BrowserContext;
let worker: Worker;

test.beforeAll(async () => {
  context = await chromium.launchPersistentContext('', {
    channel: process.env.CHROMIUM_PATH ? undefined : 'chromium',
    executablePath: process.env.CHROMIUM_PATH,
    args: [`--disable-extensions-except=${folder}`, `--load-extension=${folder}`],
  });
  worker = context.serviceWorkers()[0] ?? (await context.waitForEvent('serviceworker'));
});
test.afterAll(() => context.close());

/** Click the button of the extension while a page is open. */
const click = (url: string, title: string) =>
  worker.evaluate(
    (tab) => {
      // Exists in every extension, but is not part of the published types.
      const event = chrome.action.onClicked as unknown as { dispatch(tab: unknown): void };
      event.dispatch(tab);
    },
    { url, title },
  );

test('the extension connects by a click on the server and then sends pages', async () => {
  let opened = context.waitForEvent('page');
  await click(`${server}/downloads`, 'Media Inbox');
  const setup = await opened;
  await expect(setup.locator('input')).toHaveValue(server);
  await expect(setup.locator('footer')).toHaveText(/^Extension \d+\.\d+/);
  await setup.locator('button').click();
  await expect(setup.locator('output')).toContainText('Connected');

  opened = context.waitForEvent('page');
  await click('https://clips.example/from-the-extension?a=1&b=2', 'Some page');
  const share = await opened;
  await expect(share.getByText('From the extension')).toBeVisible();
  await expect(share.getByText(/Extension \d+\.\d+.* · Media Inbox \d+\.\d+/)).toBeVisible();
  await share.getByRole('button', { name: /^Video/ }).click();
  await expect(share.getByRole('heading', { level: 1 })).toContainText('Downloading');
  // The window closes by itself.
  await share.waitForEvent('close', { timeout: 6000 });
});

test('wrong addresses and pages of the browser are refused', async () => {
  const setup = await context.newPage();
  await setup.goto(worker.url().replace('background.js', 'setup.html'));
  await expect(setup.locator('input')).toHaveValue(server);
  await setup.locator('input').fill('not an address');
  await setup.locator('button').click();
  await expect(setup.locator('output')).toContainText('Please enter an address');
  const pages = context.pages().length;
  await click('chrome://settings', 'Settings');
  await setup.waitForTimeout(300);
  expect(context.pages().length).toBe(pages);
});
