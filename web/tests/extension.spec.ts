import {
  chromium,
  expect,
  test,
  type BrowserContext,
  type CDPSession,
  type Page,
  type Worker,
} from '@playwright/test';
import path from 'node:path';
// @ts-expect-error The extension is plain JavaScript.
import { readLink, readPage } from '../../extension/page.js';

/** Loads the browser extension from the repository and uses it against the real server. */
const server = 'http://127.0.0.1:8797';
const folder = path.resolve(import.meta.dirname, '../../extension');
const picture = 'http://127.0.0.1:8796/picture/f0a03c.svg';

let context: BrowserContext;
let worker: Worker;
let browser: CDPSession;
let page: Page;

test.describe.configure({ mode: 'serial' });
test.beforeAll(async () => {
  context = await chromium.launchPersistentContext('', {
    channel: process.env.CHROMIUM_PATH ? undefined : 'chromium',
    executablePath: process.env.CHROMIUM_PATH,
    locale: 'en-US',
    args: [
      `--disable-extensions-except=${folder}`,
      `--load-extension=${folder}`,
      '--enable-unsafe-extension-debugging',
    ],
  });
  worker = context.serviceWorkers()[0] ?? (await context.waitForEvent('serviceworker'));
  browser = await context.browser()!.newBrowserCDPSession();
  page = context.pages()[0]!;
  await context.route('https://clips.example/**', (route) => {
    const name = new URL(route.request().url()).pathname.slice(1);
    const body = `<title>${name} - Clips</title><meta property="og:title" content="Page ${name}">
      <meta property="og:image" content="${picture}">`;
    return route.fulfill({ contentType: 'text/html', body });
  });
});
test.afterAll(() => context.close());

const api = (method: string, path: string, data?: unknown) =>
  page.request.fetch(`${server}/api${path}`, { method, data });

/** The popup is no page for Playwright, so this talks to it directly. */
class Popup {
  private constructor(
    private session: string,
    readonly target: string,
  ) {}

  static async find(): Promise<Popup> {
    let target = '';
    await expect
      .poll(async () => {
        const { targetInfos } = await browser.send('Target.getTargets');
        target = targetInfos.find(({ url }) => url.endsWith('/popup.html'))?.targetId ?? '';
        return target;
      })
      .not.toBe('');
    const options = { targetId: target, flatten: false };
    return new Popup((await browser.send('Target.attachToTarget', options)).sessionId, target);
  }

  async run<T>(expression: string): Promise<T> {
    const message = JSON.stringify({
      id: 1,
      method: 'Runtime.evaluate',
      params: { expression, returnByValue: true, userGesture: true },
    });
    const answer = new Promise<string>((resolve) =>
      browser.once('Target.receivedMessageFromTarget', (event) => resolve(event.message)),
    );
    await browser.send('Target.sendMessageToTarget', { sessionId: this.session, message });
    return JSON.parse(await answer).result?.result?.value as T;
  }

  text = () => this.run<string>('document.body.innerText');
  see = (text: string | RegExp) => expect.poll(this.text).toMatch(text);
  /** Waits for the button, because the popup may still be drawing it. */
  async press(label: string) {
    const button = `[...document.querySelectorAll('button')]
      .find((button) => button.innerText.trim() === ${JSON.stringify(label)})`;
    await expect.poll(() => this.run(`${button}?.disabled`)).toBe(false);
    // Clicks a moment later, because a popup that closes at once would never answer.
    await this.run(`void setTimeout(() => ${button}.click())`);
  }
}

/** A real click on the button of the extension, with the rights that come with it. */
async function click(url: string): Promise<Popup> {
  await closePopup();
  await page.goto(url);
  const filter = [{ type: 'tab' }];
  const { targetInfos } = await browser.send('Target.getTargets', { filter });
  const tab = targetInfos.find((target) => target.url === page.url())!;
  // Newer than the published types.
  const send = browser.send as (method: string, params: object) => Promise<unknown>;
  const id = new URL(worker.url()).host;
  await send.call(browser, 'Extensions.triggerAction', { id, targetId: tab.targetId });
  return Popup.find();
}

async function closePopup() {
  const { targetInfos } = await browser.send('Target.getTargets');
  for (const { url, targetId } of targetInfos) {
    if (url.endsWith('/popup.html')) await browser.send('Target.closeTarget', { targetId });
  }
}

const jobsFor = async (name: string) => {
  const jobs = [
    ...(await (await api('GET', '/jobs')).json()),
    ...(await (await api('GET', '/jobs?view=history')).json()),
  ];
  return jobs.filter((job: { url: string }) => job.url.includes(name));
};

test('it connects by a click on the server and then sends pages', async () => {
  let popup = await click('https://clips.example/too-early');
  await popup.see('Open your Media Inbox server');

  popup = await click(`${server}/downloads`);
  await popup.see('This is your server');
  await popup.press('Connect');
  await popup.see('Connected');

  popup = await click('https://clips.example/slow-page-from-chrome');
  // Before the server has read anything, the page itself tells its title and picture.
  await popup.see(/Page slow-page-from-chrome\s+Reading the page/);
  await expect.poll(() => popup.run('document.querySelector("img")?.src')).toBe(picture);
  await popup.see(/Slow page from chrome[^]*Video[^]*Audio/);
  await popup.press('Audio');
  await popup.see('Downloading');
  const [job] = await jobsFor('slow-page-from-chrome');
  expect(job).toMatchObject({ kind: 'audio' });
});

test('without a page to send, it leads to the server', async () => {
  const popup = await click('about:blank');
  await popup.see('This page cannot be sent');
  const inMain = '[...document.querySelectorAll("main button")].map((b) => b.innerText)';
  expect(await popup.run(inMain)).toEqual(['Open Media Inbox']);
  await popup.see('Disconnect');
  const opened = context.waitForEvent('page');
  await popup.press('Open Media Inbox');
  const home = await opened;
  await expect(home).toHaveURL(`${server}/`);
  await home.close();

  // On the server itself, its tab is used instead of a second one.
  const tabs = context.pages().length;
  const there = await click(`${server}/downloads`);
  await there.see('Connected');
  await there.press('Open Media Inbox');
  await expect(page).toHaveURL(`${server}/`);
  expect(context.pages()).toHaveLength(tabs);
});

test('a server that is too old is recognized and named as the reason', async () => {
  const old = 'https://old.example';
  await context.route(`${old}/**`, (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/api/me') return route.fulfill({ json: { login: 'password' } });
    if (pathname === '/api/pairings') return route.fulfill({ json: { code: 'x' } });
    // It knows nothing about extensions, so the browser refuses the answer.
    if (pathname.startsWith('/api/')) return route.fulfill({ status: 403, json: {} });
    const body = '<title>Media Inbox</title><link rel="manifest" href="/manifest.webmanifest">';
    return route.fulfill({ contentType: 'text/html', body });
  });
  const popup = await click(old);
  await popup.see('This is your server');
  await popup.press('Connect');
  await popup.see('needs version 2.2 or newer');
});

test('nothing is kept when the popup is closed without a choice', async () => {
  const popup = await click('https://clips.example/fast-closed');
  await popup.see('Fast closed');
  await closePopup();
  expect(await jobsFor('fast-closed')).toEqual([]);
  const inbox = JSON.stringify(await (await api('GET', '/inbox')).json());
  expect(inbox).not.toContain('fast-closed');
});

test('lists are chosen from on the server, and broken pages can be kept', async () => {
  let popup = await click('https://clips.example/a-list');
  await popup.see(/10\+ items/);
  const opened = context.waitForEvent('page');
  await popup.press('Choose items …');
  const share = await opened;
  await expect(share.getByRole('checkbox').first()).toBeVisible();
  await share.close();

  popup = await click('https://clips.example/broken-page');
  await popup.see('This page does not exist');
  await popup.press('Decide later');
  await popup.see('In the inbox');
  const inbox = await (await api('GET', '/inbox')).json();
  const entry = inbox.find(({ url }: { url: string }) => url.includes('broken-page'));
  expect(entry.title).toBe('Page broken-page');
  await api('DELETE', `/inbox/${entry.id}`);
});

test('preset and subfolder are chosen without leaving the page', async () => {
  const body = { name: 'Car', kind: 'audio', options: {}, subfolder: 'Car' };
  const { id } = await (await api('POST', '/presets', body)).json();
  try {
    const tabs = context.pages().length;
    const popup = await click('https://clips.example/slow-page-with-options');
    await popup.see('More …');
    await popup.press('More …');
    await popup.see(/Preset[^]*Additional subfolder/);
    // The site is still being read; its answer must not take away what is entered meanwhile.
    await popup.run(`{
      const select = document.querySelector('select');
      select.value = [...select.options].find((option) => option.text === 'Car (Audio)').value;
      select.dispatchEvent(new Event('change'));
      const field = document.querySelector('input[type=text]');
      window.hint = field.placeholder;
      field.focus();
      field.value = 'Trip';
      field.dispatchEvent(new Event('input'));
      field.setSelectionRange(2, 2);
    }`);
    expect(await popup.run('hint')).toBe('Car');
    await popup.see(/Slow page with options\s+Clips(?! ·)/i);
    const typed = '[document.activeElement.value, document.activeElement.selectionStart]';
    expect(await popup.run(typed)).toEqual(['Trip', 2]);
    // The preset decides on the type, so there is only one way left to start.
    const start = '[...document.querySelectorAll(".kinds button")].map((b) => b.innerText)';
    expect(await popup.run(start)).toEqual(['Download audio']);
    expect(await popup.run('document.querySelector("input[type=checkbox]").disabled')).toBe(true);
    await popup.press('Download audio');
    await popup.see('Downloading');
    const [job] = await jobsFor('slow-page-with-options');
    expect(job).toMatchObject({ kind: 'audio', folder: expect.stringMatching(/\/Trip$/) });
    expect(context.pages()).toHaveLength(tabs);
  } finally {
    await api('DELETE', `/presets/${id}`);
  }
});

test('the tab for more options closes itself and leads back to the page', async () => {
  // Without a way back, the browser would show this one, because it is the last.
  const other = await context.newPage();
  const more = async (name: string) => {
    await page.bringToFront();
    const popup = await click(`https://clips.example/${name}`);
    await popup.see('More …');
    const opened = context.waitForEvent('page');
    await popup.press('More …');
    await popup.see('New …');
    await popup.press('New …');
    return opened;
  };
  const inFront = () =>
    worker.evaluate(async () => (await chrome.tabs.query({ active: true }))[0]!.index);

  let share = await more('fast-more');
  // A sign-in on the way leaves more than one page in the history of the tab.
  await share.goto(`${share.url()}&again`);
  let closed = share.waitForEvent('close');
  await share.getByRole('button', { name: 'Video' }).click();
  await closed;
  expect(await inFront()).toBe(0);
  expect(await jobsFor('fast-more')).toHaveLength(1);

  share = await more('fast-cancelled');
  closed = share.waitForEvent('close');
  await share.getByRole('button', { name: 'Cancel' }).click();
  await closed;
  expect(await inFront()).toBe(0);

  // Whoever goes on in the tab keeps it.
  share = await more('fast-queue');
  await share.getByRole('button', { name: 'Video' }).click();
  await share.getByRole('button', { name: 'Go to downloads' }).click();
  const changed = await more('fast-changed');
  await changed.getByRole('button', { name: 'Video' }).click();
  await changed.getByRole('button', { name: 'Change' }).click();
  await changed.waitForTimeout(3000);
  expect([share.isClosed(), changed.isClosed()]).toEqual([false, false]);
  await Promise.all([share, changed, other].map((tab) => tab.close()));
});

test('a link of the context menu is sent instead of the page', async () => {
  await closePopup();
  await page.goto('https://clips.example/around-it');
  await worker.evaluate(async () => {
    const [tab] = await chrome.tabs.query({ active: true });
    // Exists in every extension, but is not part of the published types.
    const event = chrome.contextMenus.onClicked as unknown as {
      dispatch(info: object, tab: unknown): void;
    };
    event.dispatch({ menuItemId: 'send', linkUrl: 'https://clips.example/fast-link' }, tab);
  });
  const popup = await Popup.find();
  await popup.see('Fast link');
  expect(await popup.text()).not.toContain('around-it');
});

test('with sign-in, it has its own key that can be removed', async () => {
  const password = 'correct horse';
  await api('PUT', '/login', { mode: 'password', password });
  try {
    // The connection from before has no key.
    let popup = await click('https://clips.example/fast-no-key');
    await popup.see('no longer connected');
    popup = await click(server);
    await popup.press('Connect');
    await popup.see('Connected');
    const devices = await (await api('GET', '/devices')).json();
    const device = devices.find(({ kind }: { kind: string }) => kind === 'key');
    expect(device.scope).toBe('add');

    popup = await click('https://clips.example/fast-with-key');
    await popup.see(/Fast with key[^]*Video/);
    await popup.press('Video');
    await popup.see('Downloading');
    expect(await jobsFor('fast-with-key')).toHaveLength(1);

    await api('DELETE', `/devices/${device.id}`);
    popup = await click('https://clips.example/fast-removed');
    await popup.see('no longer connected');
  } finally {
    await api('POST', '/confirm', { password });
    await api('PUT', '/login', { mode: 'off' });
  }
});

test('pages and links tell their title and picture', async () => {
  await page.goto('https://clips.example/one');
  await page.setContent(`
    <link rel="canonical" href="https://clips.example/one?v=1">
    <meta property="og:title" content="One"><meta property="og:image" content="/one.jpg">
    <a href="/two"><img src="${picture}" alt="">12:03</a><a href="/two">The second video</a>`);
  // The texts belong to another page of the site, which was opened first.
  expect(await page.evaluate(readPage)).toMatchObject({ title: '', thumbnail: '' });
  await page.evaluate(() => history.pushState(null, '', '/one?v=1&t=5'));
  expect(await page.evaluate(readPage)).toMatchObject({
    title: 'One',
    thumbnail: 'https://clips.example/one.jpg',
  });
  expect(await page.evaluate(readLink, 'https://clips.example/two')).toEqual({
    title: 'The second video',
    thumbnail: picture,
  });
});
