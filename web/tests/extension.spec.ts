import {
  chromium,
  expect,
  test,
  type BrowserContext,
  type CDPSession,
  type Page,
  type Worker,
} from '@playwright/test';
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';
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
async function launch(locale: string) {
  context = await chromium.launchPersistentContext('', {
    channel: process.env.CHROMIUM_PATH ? undefined : 'chromium',
    executablePath: process.env.CHROMIUM_PATH,
    locale,
    // The language of the browser itself, which decides on the texts of extensions.
    env: { ...process.env, LANGUAGE: locale },
    args: [
      `--lang=${locale}`,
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
}
test.beforeAll(() => launch('en-US'));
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
  press = (label: string) =>
    this.click(`[...document.querySelectorAll('button')]
      .find((button) => button.innerText.trim() === ${JSON.stringify(label)})`);
  /** The big button of a type in the first step, which names the type and the preset. */
  big = (kind: string) =>
    this.click(`document.querySelector('section[aria-label="${kind}"] .first')`);
  /** Loads with the suggestions; the preset is the one an earlier test used last. */
  load = () => this.click(`document.querySelector('button.go')`);
  /** The rows or buttons that match, as they are read. */
  all = (selector: string) =>
    this.run<string[]>(`[...document.querySelectorAll(${JSON.stringify(selector)})]
      .map((element) => element.innerText.replace(/\\s+/g, ' ').trim())`);
  /** Waits for the button, because the popup may still be drawing it. */
  private async click(button: string) {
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
  await popup.big('Audio');
  await popup.load();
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

test('the tab for a new folder closes itself and leads back to the page', async () => {
  // Without a way back, the browser would show this one, because it is the last.
  const other = await context.newPage();
  const more = async (name: string) => {
    await page.bringToFront();
    const popup = await click(`https://clips.example/${name}`);
    await popup.big('Video');
    const opened = context.waitForEvent('page');
    await popup.press('New folder');
    return opened;
  };
  /** The page of the server asks in the same two steps. */
  const load = async (share: Page) => {
    await share.getByRole('button', { name: /^Video/ }).click();
    await share.getByRole('button', { name: /^Load video/ }).click();
  };
  const inFront = () =>
    worker.evaluate(async () => (await chrome.tabs.query({ active: true }))[0]!.index);

  let share = await more('fast-more');
  // A sign-in on the way leaves more than one page in the history of the tab.
  await share.goto(`${share.url()}&again`);
  let closed = share.waitForEvent('close');
  await load(share);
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
  await load(share);
  await share.getByRole('button', { name: 'Go to downloads' }).click();
  const changed = await more('fast-changed');
  await load(changed);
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
    await popup.big('Video');
    await popup.load();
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

/**
 * A server that answers exactly as the test says, so that every suggestion and every request of the
 * popup can be seen. It speaks the two steps of version 3.0, or the answers of an older one.
 */
class Fake {
  address = '';
  /** What the popup asked for, without the preflights of the browser. */
  requests: { path: string; body: any }[] = [];
  share: object = {};
  /** The full reading answers only when the test lets it. */
  inspect: Promise<object> = new Promise(() => {});
  private server = createServer((request, response) => {
    let text = '';
    request.on('data', (chunk) => (text += chunk));
    request.on('end', () => void this.answer(request, response, text));
  });

  async start() {
    await new Promise<void>((resolve) => this.server.listen(0, '127.0.0.1', resolve));
    this.address = `http://127.0.0.1:${(this.server.address() as AddressInfo).port}`;
  }

  stop() {
    this.server.closeAllConnections();
    this.server.close();
  }

  private async answer(request: IncomingMessage, response: ServerResponse, text: string) {
    response.setHeader('Access-Control-Allow-Origin', request.headers.origin ?? '*');
    response.setHeader('Access-Control-Allow-Headers', 'authorization, content-type');
    if (request.method === 'OPTIONS') return response.writeHead(204).end();
    const { pathname } = new URL(request.url!, this.address);
    if (!pathname.startsWith('/api/')) {
      response.setHeader('Content-Type', 'text/html');
      return response.end('<meta name="application-name" content="Media Inbox">');
    }
    const path = pathname.slice(4);
    if (path !== '/me') this.requests.push({ path, body: JSON.parse(text || '{}') });
    const answers: Record<string, unknown> = {
      '/me': { login: 'off' },
      '/share': this.share,
      '/preview': { title: '', thumbnail: '' },
    };
    const data = path === '/inspect' ? await this.inspect : (answers[path] ?? {});
    response.setHeader('Content-Type', 'application/json');
    response.end(JSON.stringify(data));
  }

  sent = (path: string) => this.requests.filter((entry) => entry.path === path).map((e) => e.body);
}

const folderOf = (id: number, name: string, full_path: string, more: object = {}) => ({
  ...{ id, parent: null, depth: 0, name, path: full_path, full_path, kind: 'video' },
  ...{ shared: false, fixed: false, tags: [], nfo: false, detailed_names: false },
  ...more,
});
const folders = [
  folderOf(1, 'Television', 'videos/TV'),
  folderOf(2, 'Live concerts', 'videos/TV/Concerts', { parent: 1, depth: 1, tags: ['concert'] }),
  folderOf(3, 'Videos', 'videos', { shared: true, fixed: true }),
  folderOf(4, 'Music', 'music', { kind: 'audio', shared: true, fixed: true }),
];
const preset = (id: number, name: string, options: object) => ({ id, name, auto: true, options });
const video = {
  kind: 'video',
  presets: [
    preset(1, '1080p', { height: '1080', container: 'mp4' }),
    preset(2, '720p', { height: '720', container: 'mp4' }),
    preset(3, 'Best (MKV)', { height: 'best', container: 'mkv' }),
  ],
  preset: 2,
  folder: 2,
  reason: 'tag',
};
const audio = {
  kind: 'audio',
  presets: [
    preset(4, 'MP3 (192 kbit)', { format: 'mp3', bitrate: '192' }),
    preset(5, 'MP3 (128 kbit)', { format: 'mp3', bitrate: '128' }),
  ],
  preset: 4,
  folder: 4,
  reason: '',
};
const details = (changes: object = {}) => ({
  action: 'ask',
  url: 'https://clips.example/usual-address',
  title: 'Evening concert',
  thumbnail: '',
  site: 'generic',
  name: 'clips.example',
  kinds: ['video', 'audio'],
  known: [],
  reading: false,
  always: false,
  offers: [video, audio],
  folders,
  entries: [],
  pages: 1,
  open_end: false,
  single_url: '',
  ...changes,
});

test.describe('with the two steps of version 3.0', () => {
  const fake = new Fake();
  test.beforeAll(async () => {
    await fake.start();
    const popup = await click(fake.address);
    await popup.press('Connect');
    await popup.see('Connected');
  });
  test.afterAll(() => fake.stop());
  test.beforeEach(() => {
    fake.requests = [];
    fake.inspect = new Promise(() => {});
  });

  const open = (answer: object) => {
    fake.share = answer;
    return click('https://clips.example/concert');
  };

  test('it asks what and then where, with the suggestions of the server', async () => {
    const popup = await open(details());
    await popup.see('What do you want to load?');
    // The big button is the preset used last, which need not be the first one.
    const column = 'section[aria-label="Video"] button';
    expect(await popup.all(column)).toEqual(['Video 720p', '1080p', 'Best (MKV)']);
    await popup.press('Best (MKV)');

    await popup.see('Where should it go?');
    await popup.see(/Video Best \(MKV\), change[^]*My folders[^]*Television[^]*Shared folders/);
    // Only folders of the chosen type, and the reason beside the suggested one.
    expect(await popup.all('.dir')).toEqual([
      'Television',
      'Live concerts fits this link',
      'Videos',
    ]);
    expect(await popup.all('.dir[aria-pressed="true"]')).toEqual(['Live concerts fits this link']);
    await popup.see(/Goes to\s+videos\/TV\/Concerts\//);
    // Few folders need no search.
    expect(await popup.all('input[type=search]')).toEqual([]);

    await popup.press('Video Best (MKV), change');
    await popup.big('Audio');
    expect(await popup.all('.dir')).toEqual(['Music']);
    await popup.press('Audio MP3 (192 kbit), change');
    await popup.big('Video');
    // A folder chosen for one type must not be sent with the other one.
    await popup.press('Television');
    await popup.press('Video 720p, change');
    await popup.big('Audio');
    await popup.see(/Goes to\s+music\//);
    await popup.press('Audio MP3 (192 kbit), change');
    await popup.big('Video');
    await popup.see(/Goes to\s+videos\/TV\/Concerts\//);
    await popup.press('Load video\n720p');
    await popup.see('Downloading');
    // `always: null` leaves alone what the server remembers about this site.
    expect(fake.sent('/jobs')).toEqual([
      {
        url: 'https://clips.example/usual-address',
        title: 'Evening concert',
        // Until the server has a picture, the one of the page is used.
        thumbnail: picture,
        kind: 'video',
        preset: 2,
        folder: 2,
        always: null,
        again: false,
      },
    ]);
  });

  test('with many folders, the button stays in sight and a search finds them', async () => {
    const many = Array.from({ length: 45 }, (_, n) =>
      n % 5
        ? folderOf(100 + n, `Evening ${n}`, `videos/Year_${n - (n % 5)}/Evening_${n}`, {
            parent: 100 + n - (n % 5),
            depth: 1,
          })
        : folderOf(100 + n, `Year ${n}`, `videos/Year_${n}`),
    );
    const last = { ...video, folder: 142, reason: 'recent' };
    // What else there is to say must not push the button away.
    const popup = await open(
      details({ folders: many, offers: [last, audio], known: ['video', 'audio'] }),
    );
    await popup.big('Video');
    await popup.see('Where should it go?');
    expect(await popup.all('.dir[aria-pressed="true"]')).toEqual(['Evening 42 last used']);
    const box = (selector: string) =>
      popup.run<{ top: number; bottom: number }>(
        `document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect().toJSON()`,
      );
    // Chrome makes no popup higher than 600 pixels.
    expect((await box('footer')).bottom).toBeLessThanOrEqual(600);
    const [chosen, choices] = [await box('.dir[aria-pressed="true"]'), await box('.choices')];
    expect(chosen.top).toBeGreaterThanOrEqual(choices.top);
    expect(chosen.bottom).toBeLessThanOrEqual(choices.bottom);
    expect((await box('.target')).top).toBeGreaterThanOrEqual(choices.bottom);

    const type = (text: string) =>
      popup.run(`{
        const field = document.querySelector('input[type=search]');
        field.value = ${JSON.stringify(text)};
        field.dispatchEvent(new Event('input'));
      }`);
    const found = () => popup.all('.dir:not([hidden])');
    await type('EVENING 31');
    expect(await found()).toEqual(['Year 30', 'Evening 31']);
    await type('year_10/');
    expect(await found()).toEqual(
      [10, 11, 12, 13, 14].map((n) => `${n % 5 ? 'Evening' : 'Year'} ${n}`),
    );
    await type('nowhere');
    await popup.see('Nothing found');
    await type('evening 31');
    await popup.press('Evening 31');
    await popup.see(/Goes to\s+videos\/Year_30\/Evening_31\//);
    // The choice does not end the search.
    expect(await found()).toEqual(['Year 30', 'Evening 31']);
    await popup.press('Load video\n720p');
    await popup.see('Downloading');
    expect(fake.sent('/jobs')[0]).toMatchObject({ folder: 131 });
  });

  test('another folder, "always" and loading again are passed on', async () => {
    const popup = await open(details({ known: ['video'] }));
    await popup.see('Already downloaded: Video');
    await popup.big('Video');
    await popup.press('Videos');
    await popup.see(/Goes to\s+videos\//);
    await popup.run('document.querySelector("input[type=checkbox]").click()');
    await popup.press('Load video\n720p');
    await popup.see('Downloading');
    expect(fake.sent('/jobs')[0]).toMatchObject({ folder: 3, always: true, again: true });
  });

  test('a box that is ticked from the start counts, and unticking it asks again', async () => {
    for (const untick of [false, true]) {
      fake.requests = [];
      const popup = await open(details({ always: true }));
      await popup.big('Audio');
      expect(await popup.run('document.querySelector("input[type=checkbox]").checked')).toBe(true);
      if (untick) await popup.run('document.querySelector("input[type=checkbox]").click()');
      await popup.press('Load audio\nMP3 (192 kbit)');
      await popup.see('Downloading');
      expect(fake.sent('/jobs')[0]).toMatchObject({ always: !untick });
    }
  });

  test('a late answer changes suggestions, but nothing that was chosen', async () => {
    let answer!: (data: object) => void;
    fake.inspect = new Promise((resolve) => (answer = resolve));
    const early = { ...video, folder: 3, reason: '' };
    const popup = await open(details({ reading: true, offers: [early, audio] }));
    await popup.see('Reading the page');
    await popup.big('Video');
    expect(await popup.all('.dir[aria-pressed="true"]')).toEqual(['Videos']);
    answer(details());
    // Nobody had touched the suggestion, so the tags of the page move it.
    await popup.see('fits this link');
    expect(await popup.all('.dir[aria-pressed="true"]')).toEqual(['Live concerts fits this link']);

    fake.inspect = new Promise((resolve) => (answer = resolve));
    const second = await open(details({ reading: true, offers: [early, audio] }));
    await second.big('Video');
    await second.press('Television');
    answer(details());
    await second.see('fits this link');
    expect(await second.all('.dir[aria-pressed="true"]')).toEqual(['Television']);
  });

  test('a type that the page turns out not to have stays in its place', async () => {
    let answer!: (data: object) => void;
    fake.inspect = new Promise((resolve) => (answer = resolve));
    const popup = await open(details({ reading: true }));
    await popup.big('Video');
    await popup.see('Where should it go?');
    answer(details({ kinds: ['audio'], offers: [audio] }));
    // Back to the first step, and the other button does not jump under the pointer.
    await popup.see(/What do you want to load\?[^]*There is no video/);
    const disabled = `[...document.querySelectorAll('.what section')]
      .map((section) => [section.ariaLabel, section.querySelector('button').disabled])`;
    expect(await popup.run(disabled)).toEqual([
      ['Video', true],
      ['Audio', false],
    ]);
  });

  test('new folders are made on the server', async () => {
    const popup = await open(details());
    await popup.big('Video');
    const opened = context.waitForEvent('page');
    await popup.press('New folder');
    const share = await opened;
    const url = new URL(share.url());
    expect(url.origin + url.pathname).toBe(`${fake.address}/share`);
    expect(url.searchParams.get('url')).toBe('https://clips.example/concert');
    expect(url.searchParams.get('extension')).toBe('3.0.0');
    // The key of the extension may only add.
    expect(fake.sent('/folders')).toEqual([]);
    await share.close();
  });

  test('an older server is left to ask on its own page', async () => {
    const popup = await open({
      action: 'ask',
      url: 'https://clips.example/concert',
      title: 'Evening concert',
      name: 'Clips',
      kinds: ['video', 'audio'],
      known: [],
      entries: [],
      reading: true,
      categories: [],
      presets: [],
    });
    await popup.see('older than version 3.0');
    expect(await popup.all('main button')).toEqual(['Choose on the server', 'Decide later']);
    await popup.press('Decide later');
    await popup.see('In the inbox');
    // Nothing is loaded or read again behind its back.
    expect(fake.requests.map(({ path }) => path)).toEqual(['/share', '/inbox']);
  });
});

test('a German browser names the presets as the German app does', async () => {
  await context.close();
  await launch('de-DE');
  // The server names them in English only. A name somebody typed stays as it is.
  const made: number[] = [];
  for (const [name, options] of [
    ['', { format: 'mp3', bitrate: 'best' }],
    ['Best (MKV)', { format: 'flac' }],
  ]) {
    made.push((await (await api('POST', '/presets', { name, kind: 'audio', options })).json()).id);
  }
  try {
    let popup = await click(server);
    await popup.press('Verbinden');
    await popup.see('Verbunden');
    popup = await click('https://clips.example/fast-german');
    await popup.see('Was möchtest Du laden?');
    const names = async (kind: string) =>
      (await popup.all(`section[aria-label="${kind}"] button`)).map((name) =>
        name.replace(/^(Video|Audio) /, ''),
      );
    expect((await names('Video')).sort()).toEqual(['1080p', '720p', 'Beste (MKV)']);
    expect((await names('Audio')).sort()).toEqual([
      'Best (MKV)',
      'MP3 (128 kbit)',
      'MP3 (192 kbit)',
      'MP3 (variabel)',
      'Wie geliefert',
    ]);
    await popup.press('Wie geliefert');
    await popup.see(/Audio Wie geliefert, ändern[^]*Audio laden\s+Wie geliefert/);
  } finally {
    for (const id of made) await api('DELETE', `/presets/${id}`);
  }
});
