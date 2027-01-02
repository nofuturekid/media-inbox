import { devices, expect, test, type Locator, type Page } from '@playwright/test';
import type { Folder, Job, Preset } from '../src/lib/api';
import { findLinks } from '../src/lib/links';
import { createAll } from './many';

/** Every test runs on a wide screen in English and on a phone in German. */
const say = (page: Page, english: string, german: string) =>
  page.viewportSize()!.width > 700 ? english : german;

const api = <T = any>(page: Page, method: string, path: string, data?: unknown): Promise<T> =>
  page.request.fetch(`/api${path}`, { method, data }).then((answer) => answer.json());

const unique = (name: string) => `${name}-${Math.random().toString(36).slice(2, 8)}`;
const title = (name: string) => (name[0]!.toUpperCase() + name.slice(1)).replaceAll('-', ' ');

test.beforeEach(async ({ page }) => {
  page.on('pageerror', (error) => expect(error.message).toBe(''));
  await api(page, 'PATCH', '/settings', { parallel: 3 });
  for (const job of await api(page, 'GET', '/jobs')) {
    await page.request.post(`/api/jobs/${job.id}/cancel`);
  }
  for (const entry of await api(page, 'GET', '/inbox')) {
    await page.request.delete(`/api/inbox/${entry.id}`);
  }
  await page.request.delete('/api/always/clips.example');
  // What a test creates would be suggested in the next one.
  for (const folder of await api<Folder[]>(page, 'GET', '/folders')) {
    // What lies deeper goes with it.
    if (!folder.fixed && folder.depth < 2) await page.request.delete(`/api/folders/${folder.id}`);
  }
  const { presets } = await api<{ presets: Preset[] }>(page, 'GET', '/presets');
  for (const { id, auto } of presets) {
    if (!auto) await page.request.delete(`/api/presets/${id}`);
  }
});

async function paste(page: Page, url: string) {
  await page.goto('/');
  await page.getByLabel(say(page, 'Paste a link', 'Link einfügen')).fill(url);
  await page.getByRole('button', { name: say(page, 'Add', 'Hinzufügen'), exact: true }).click();
}

async function choose(page: Page, row: string, english: string, german: string) {
  const label = say(page, `Actions for ${row}`, `Aktionen für ${row}`);
  await page.getByRole('button', { name: label, exact: true }).click();
  await page.getByRole('button', { name: say(page, english, german), exact: true }).click();
}

type Kind = 'video' | 'audio' | 'images';
const kindName = (page: Page, kind: Kind) =>
  ({ video: 'Video', audio: 'Audio', images: say(page, 'Images', 'Bilder') })[kind];

/** Step 1: the big button of a type, or one of its other presets. */
async function pick(page: Page, kind: Kind, preset?: string) {
  const column = page.getByRole('region', { name: kindName(page, kind), exact: true });
  // The preset used last is the big button, wherever another test left it.
  await column
    .getByRole('button')
    .filter({ hasText: preset ?? '' })
    .first()
    .click();
}

/** The big button of step 2. */
const loadButton = (page: Page, kind: Kind) =>
  page.getByRole('button', {
    name: new RegExp(
      `^${say(page, `Load ${kindName(page, kind).toLowerCase()}`, `${kindName(page, kind)} laden`)}`,
    ),
  });

/** Both steps with what is suggested. */
async function load(page: Page, kind: Kind, preset?: string) {
  await pick(page, kind, preset);
  await loadButton(page, kind).click();
}

/** The folder that is chosen in step 2. */
const chosenFolder = (page: Page) => page.locator('.dirs [aria-pressed=true]');

async function mainFolder(page: Page, kind: Kind): Promise<Folder> {
  const all = await api<Folder[]>(page, 'GET', '/folders');
  return all.find((folder) => folder.fixed && folder.kind === kind)!;
}

/** A folder inside the main one of its type. */
async function addFolder(page: Page, name: string, kind: Kind, tags: string[] = []) {
  const { id: parent } = await mainFolder(page, kind);
  return api<Folder>(page, 'POST', '/folders', { name, parent, tags });
}

/** All downloads of a link that are finished. */
const loaded = async (page: Page, link: string) =>
  (await api<Job[]>(page, 'GET', '/jobs?view=history')).filter((job) => job.url.includes(link));

const addList = (page: Page, name: string, parts: number, speed = 'part') =>
  api(page, 'POST', '/groups', {
    url: `https://clips.example/${name}`,
    title: title(name),
    kind: 'video',
    entries: Array.from({ length: parts }, (_, i) => ({
      url: `https://clips.example/${name}/${speed}-${i + 1}`,
      title: `Part ${i + 1}`,
    })),
  });

async function fillPassword(within: Locator, password: string, repeated = password) {
  const fields = within.locator('input[autocomplete="new-password"]');
  await fields.first().fill(password);
  await fields.last().fill(repeated);
}

const addVideo = (page: Page, name: string) =>
  api(page, 'POST', '/jobs', {
    url: `https://clips.example/${name}`,
    title: title(name),
    kind: 'video',
  });

const order = (page: Page) =>
  page
    .locator('tbody tr')
    .evaluateAll((rows) => rows.map((row) => row.querySelector('.t')!.textContent!.trim()));

test('a link is asked about once, then loaded and moved to the history', async ({ page }) => {
  const name = unique('fast');
  await paste(page, `clips.example/${name}`);
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText(title(name))).toBeVisible();
  await pick(page, 'audio', 'MP3 (128 kbit)');
  await expect(dialog).toHaveAccessibleName(say(page, 'Where should it go?', 'Wo soll es hin?'));
  await dialog.getByLabel(say(page, 'Always do this for Clips', 'Bei Clips immer so')).check();
  await loadButton(page, 'audio').click();
  await expect(dialog).toBeHidden();
  await page.goto('/history');
  const row = page.locator('tr', { hasText: title(name) });
  await expect(row).toContainText(say(page, 'Done', 'Fertig'));
  await expect(row).toContainText('music');
  // The next link starts without a question, with both answers, and that can be changed.
  const second = unique('slow');
  await paste(page, `https://clips.example/${second}`);
  const change = page.getByRole('button', { name: say(page, 'Change', 'Ändern'), exact: true });
  await expect(change).toBeVisible();
  expect((await api<Job[]>(page, 'GET', '/jobs'))[0]).toMatchObject({
    kind: 'audio',
    folder: 'music',
    options: { format: 'mp3', bitrate: '128' },
  });
  await change.click();
  await load(page, 'video');
  await page.goto('/downloads');
  await expect(page.locator('tr', { hasText: title(second) })).toContainText('Video');
});

test('step 1 shows every preset, the last one as the big button', async ({ page }) => {
  await paste(page, `clips.example/${unique('fast')}`);
  const video = page.getByRole('region', { name: 'Video', exact: true });
  await expect(video.getByRole('button')).toHaveCount(3);
  await load(page, 'video', '720p');
  await expect(page.getByRole('dialog')).toBeHidden();

  await paste(page, `clips.example/${unique('fast')}`);
  await expect(video.getByRole('button')).toHaveText([/^\s*Video\s*720p\s*$/, '1080p', /MKV/]);
});

test('a new folder is created on the way and used at once', async ({ page }) => {
  const name = unique('My Films');
  const link = unique('fast');
  await paste(page, `clips.example/${link}`);
  const dialog = page.getByRole('dialog');
  await pick(page, 'video');
  // Even with a single folder, this step is not left out.
  await expect(chosenFolder(page)).toBeFocused();
  const add = dialog.getByRole('button', { name: say(page, 'New folder', 'Neuer Ordner') });
  await add.click();
  const field = dialog.getByLabel('Name');
  await expect(field).toBeFocused();
  await expect(loadButton(page, 'video')).toBeHidden();
  // Escape only leaves the small form.
  await page.keyboard.press('Escape');
  await expect(add).toBeFocused();
  await expect(dialog).toBeVisible();

  await add.click();
  await field.fill(name);
  await page.keyboard.press('Enter');
  await expect(chosenFolder(page)).toContainText(name);
  await expect(chosenFolder(page)).toBeFocused();
  const path = `videos/${name.replaceAll(' ', '_')}`;
  await expect(dialog.locator('.target')).toContainText(`${path}/`);

  // Another quality does not lose the folder.
  await dialog.locator('.step').click();
  await expect(dialog.getByRole('button', { name: /^Video/ })).toBeFocused();
  await load(page, 'video');
  await expect(dialog).toBeHidden();
  await expect(page.locator('.toast')).toContainText(`${path}/`);
  await expect.poll(async () => (await loaded(page, link))[0]?.folder).toBe(path);

  // The next link of this site suggests it and says why.
  await paste(page, `clips.example/${unique('fast')}`);
  await pick(page, 'video');
  await expect(chosenFolder(page)).toContainText(name);
  await expect(chosenFolder(page)).toContainText(
    say(page, 'last used for Clips', 'zuletzt für Clips'),
  );
});

test('a folder with a matching tag is suggested, but never replaces a choice', async ({ page }) => {
  const [fits, other] = [unique('Fits'), unique('Other')];
  await addFolder(page, fits, 'video', ['nature']);
  await addFolder(page, other, 'video');
  // The tags are only known after a while.
  await paste(page, `https://clips.example/${unique('single-fast')}`);
  await pick(page, 'video');
  await expect(chosenFolder(page)).not.toContainText(fits);
  await expect(chosenFolder(page)).toContainText(fits);
  await expect(chosenFolder(page)).toContainText(
    say(page, 'fits this link', 'passt zu diesem Link'),
  );
  await page.keyboard.press('Escape');

  await paste(page, `https://clips.example/${unique('single-fast')}`);
  await pick(page, 'video');
  const read = page.waitForResponse('**/api/inspect');
  await page.locator('.dirs').getByRole('button', { name: other }).click();
  await read;
  await expect(page.locator('.dirs .tag')).toBeVisible();
  await expect(chosenFolder(page)).toContainText(other);
});

test('a new site starts with the folder used last for the type', async ({ page }) => {
  const sets = await addFolder(page, unique('Sets'), 'audio');
  const url = `https://clips.example/${unique('fast')}`;
  await api(page, 'POST', '/jobs', { url, kind: 'audio', folder: sets.id });
  await paste(page, `https://tunes.example/${unique('fast')}`);
  await pick(page, 'audio');
  await expect(chosenFolder(page)).toContainText(sets.name);
  await expect(chosenFolder(page)).toContainText(say(page, 'last used', 'zuletzt benutzt'));
});

/** Everything for videos, with the last download in the deepest and longest folder. */
async function addMany(page: Page): Promise<Folder> {
  await createAll((folder) => api(page, 'POST', '/folders', folder));
  const all = await api<Folder[]>(page, 'GET', '/folders');
  const deep = all.find(({ name }) => name.startsWith('Narrow gauge'))!;
  const url = `https://clips.example/${unique('fast')}`;
  await api(page, 'POST', '/jobs', { url, kind: 'video', folder: deep.id });
  return deep;
}

test('with many folders, target and button of step 2 stay in sight', async ({ page }) => {
  const phone = page.viewportSize()!.width < 700;
  const deep = await addMany(page);
  // Also on a small phone, and on the page that the share menu opens.
  await page.setViewportSize(phone ? { width: 375, height: 667 } : { width: 1280, height: 800 });
  const link = `https://clips.example/${unique('fast')}`;
  for (const open of [() => paste(page, link), () => page.goto(`/share?url=${link}`)]) {
    await open();
    await pick(page, 'video');
    const parts = [page.locator('.target'), loadButton(page, 'video'), page.locator('.foot .chk')];
    const choices = page.locator('.choices');
    for (const end of ['chosen', 'top', 'bottom']) {
      if (end !== 'chosen') {
        await choices.evaluate(
          (element, top) => element.scrollTo(0, top ? 0 : element.scrollHeight),
          end === 'top',
        );
      }
      for (const part of parts) await expect(part, end).toBeInViewport({ ratio: 1 });
      if (end === 'chosen') await expect(chosenFolder(page)).toBeInViewport({ ratio: 1 });
    }
    // There is one place to scroll, not one inside the other.
    const scrolling = await page
      .locator('.choices, .choices *, .db, .page')
      .evaluateAll(
        (all) =>
          all.filter(
            (one) =>
              one.scrollHeight > one.clientHeight + 1 &&
              ['auto', 'scroll'].includes(getComputedStyle(one).overflowY),
          ).length,
      );
    expect(scrolling).toBe(1);
  }
  // The label takes nothing from the name.
  const [name, label] = [chosenFolder(page).locator('span > span'), page.locator('.dirs .tag')];
  await expect(name).toHaveText(deep.name);
  const [above, below] = [await name.boundingBox(), await label.boundingBox()];
  expect(below!.y).toBeGreaterThanOrEqual(above!.y + above!.height);
});

test('notes about several links leave room for the folders on a low screen', async ({ page }) => {
  const deep = await addMany(page);
  const [known, ...rest] = [unique('fast'), unique('fast'), unique('list')];
  await api(page, 'POST', '/jobs', {
    url: `https://clips.example/${known}`,
    kind: 'video',
    folder: deep.id,
  });
  await expect.poll(async () => (await loaded(page, known!)).length).toBe(1);
  const phone = page.viewportSize()!.width < 700;
  await page.setViewportSize({ width: phone ? 375 : 1280, height: 667 });
  await paste(page, [known, ...rest].map((name) => `https://clips.example/${name}`).join('\n'));
  await pick(page, 'video');
  const dialog = page.getByRole('dialog');
  await expect(chosenFolder(page)).toContainText(deep.name);
  await expect(page.locator('.dirs .tag')).toBeInViewport({ ratio: 1 });
  await expect(chosenFolder(page)).toBeInViewport({ ratio: 1 });
  for (const part of [page.locator('.target'), loadButton(page, 'video')]) {
    await expect(part).toBeInViewport({ ratio: 1 });
  }
  // Another folder is visible as well, so it is clear that there is a choice.
  const room = (await page.locator('.choices').boundingBox())!.height;
  expect(room).toBeGreaterThan(220);
  // The notes are above the folders and still work.
  await dialog.getByLabel(say(page, 'Load them again', 'Nochmal laden')).check();
  await expect(loadButton(page, 'video')).toContainText(say(page, '2 items', '2 Einträge'));
  await expect(dialog).toContainText(say(page, '1 item stays', '1 Eintrag bleibt'));
});

test('a label goes beside a short name, but below it on a phone', async ({ page }) => {
  const { id: folder } = await addFolder(page, 'Short', 'video');
  const url = `https://clips.example/${unique('fast')}`;
  await api(page, 'POST', '/jobs', { url, kind: 'video', folder });
  await paste(page, url);
  await pick(page, 'video');
  const name = (await chosenFolder(page).locator('span > span').boundingBox())!;
  const label = (await page.locator('.dirs .tag').boundingBox())!;
  if (page.viewportSize()!.width < 700) {
    expect(label.y).toBeGreaterThanOrEqual(name.y + name.height);
  } else expect(label.x).toBeGreaterThanOrEqual(name.x + name.width);
  // Few folders need no search.
  await expect(page.getByRole('searchbox')).toHaveCount(0);
});

test('folders are searched by name and path', async ({ page }) => {
  await addMany(page);
  await paste(page, `https://clips.example/${unique('fast')}`);
  await pick(page, 'video');
  const dialog = page.getByRole('dialog');
  const field = dialog.getByRole('searchbox', { name: say(page, 'Search', 'suchen') });
  const names = () => page.locator('.dirs button span > span').allTextContents();
  const height = (await dialog.boundingBox())!.height;
  await field.fill('BREAD');
  // What a hit lies in stays, so that it is clear which one it is.
  await expect.poll(names).toEqual(['Courses and tutorials', 'Cooking', 'Bread']);
  for (const row of await page.locator('.dirs button').all()) {
    await expect(row).toBeInViewport({ ratio: 1 });
  }
  expect((await dialog.boundingBox())!.height).toBe(height);
  await field.fill('talks_and design');
  await expect.poll(names).toEqual(['Talks and conferences', 'Design']);
  await page.locator('.dirs').getByRole('button', { name: 'Design' }).click();
  await expect(page.locator('.target')).toContainText('videos/Talks_and_conferences/Design/');
  await field.fill('nowhere');
  await expect(page.locator('.dirs')).toContainText(say(page, 'Nothing found', 'Nichts gefunden'));
  await field.press('Escape');
  await expect(field).toHaveValue('');
  await expect(dialog).toBeVisible();
  await expect.poll(async () => (await names()).length).toBeGreaterThan(40);
});

test('a dialog opened with the keyboard starts at the first choice', async ({ page }) => {
  await page.goto('/');
  // The answer takes a while; until then, Enter must not close anything.
  let answer!: () => void;
  const waiting = new Promise<void>((resolve) => (answer = resolve));
  await page.route('**/api/share', async (route) => {
    await waiting;
    await route.continue();
  });
  const field = page.getByLabel(say(page, 'Paste a link', 'Link einfügen'));
  await field.fill(`https://clips.example/${unique('fast')}`);
  await field.press('Enter');
  await expect(page.getByRole('dialog')).toBeFocused();
  answer();
  const video = page.getByRole('region', { name: 'Video', exact: true });
  await expect(video.getByRole('button').first()).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(chosenFolder(page)).toBeFocused();
  await loadButton(page, 'video').press('Enter');
  await expect(page.getByRole('dialog')).toBeHidden();

  // The same where the folder of a finished download is changed.
  const name = unique('fast');
  await addVideo(page, name);
  await expect.poll(async () => (await loaded(page, name)).length).toBe(1);
  await page.goto('/history');
  await choose(page, title(name), 'Change folder', 'Ordner ändern');
  await expect(chosenFolder(page)).toBeFocused();
});

test('many folders are folded in the settings', async ({ page }) => {
  await page.goto('/settings/folders');
  await expect(page.locator('tbody tr')).toHaveCount(3);
  await expect(page.locator('.fold')).toHaveCount(0);

  await addMany(page);
  await page.reload();
  // The three that always exist and six more.
  await expect(page.locator('tbody tr')).toHaveCount(9);
  const travel = page.locator('.fold', { hasText: 'Travel' });
  await expect(travel).toContainText(say(page, '5 folders inside', '5 Ordner darin'));
  await expect(travel).toHaveAttribute('aria-expanded', 'false');
  await travel.click();
  await expect(page.locator('tbody tr')).toHaveCount(14);
  await expect(page.locator('tr', { hasText: 'Night trains' })).toBeVisible();
  await travel.click();
  await expect(page.locator('tbody tr')).toHaveCount(9);

  // What was just created is never hidden.
  const name = unique('Ferries');
  await choose(page, 'Travel', 'New folder inside', 'Neuer Ordner darin');
  await page.getByRole('dialog').getByLabel('Name').fill(name);
  await page.keyboard.press('Enter');
  await expect(page.locator('tr', { hasText: name })).toBeVisible();

  // On a phone, name and buttons share one row.
  const row = page.locator('tr', { hasText: name });
  const edit = say(page, `Edit: ${name}`, `Bearbeiten: ${name}`);
  const button = (await row.getByRole('button', { name: edit }).boundingBox())!;
  const text = (await row.locator('.t').boundingBox())!;
  expect(button.x).toBeGreaterThanOrEqual(text.x + text.width);
  expect(Math.abs(button.y + button.height / 2 - text.y - text.height / 2)).toBeLessThan(12);
  expect((await row.boundingBox())!.height).toBeLessThan(80);
});

test('a type that does not exist goes away without moving anything', async ({ page }) => {
  // Until the link is read, nobody knows that it is only sound.
  await paste(page, `https://clips.example/${unique('single-sound')}`);
  const video = page.getByRole('region', { name: 'Video', exact: true });
  const audio = page.getByRole('region', { name: 'Audio', exact: true });
  await expect(video.getByRole('button').first()).toBeEnabled();
  const before = await audio.getByRole('button').first().boundingBox();
  await expect(video).toContainText(say(page, 'There is no video.', 'Es gibt kein Video.'));
  await expect(video.getByRole('button').first()).toBeDisabled();
  expect(await audio.getByRole('button').first().boundingBox()).toEqual(before);
  await page.keyboard.press('Escape');

  // Whoever already chose it is asked again.
  await paste(page, `https://clips.example/${unique('single-sound')}`);
  await pick(page, 'video');
  await expect(loadButton(page, 'video')).toBeVisible();
  await expect(video).toContainText(say(page, 'There is no video.', 'Es gibt kein Video.'));
  await expect(audio.getByRole('button').first()).toBeFocused();
});

test('the menu of an inbox item opens its link', async ({ page, context }) => {
  const name = unique('open');
  const url = `https://clips.example/${name}`;
  await context.route(url, (route) => route.fulfill({ body: 'The page' }));
  await api(page, 'POST', '/inbox', { url, title: title(name) });
  await page.goto('/');
  const opened = context.waitForEvent('page');
  await choose(page, title(name), 'Open link', 'Link öffnen');
  await expect(await opened).toHaveURL(url);
  await expect(page).toHaveURL('/');
});

test('closing the question discards the link', async ({ page }) => {
  const inbox = async () => (await api(page, 'GET', '/inbox')).length;
  await paste(page, `https://clips.example/${unique('no')}`);
  await page
    .getByRole('dialog')
    .getByRole('button', { name: say(page, 'Close', 'Schließen') })
    .click();
  const toast = page.locator('.toast');
  await expect(toast).toContainText(say(page, 'discarded', 'verworfen'));
  expect(await inbox()).toBe(0);
  expect(await api(page, 'GET', '/jobs')).toEqual([]);
  // Whoever closed it by accident gets the link back.
  await toast
    .getByRole('button', { name: say(page, 'Decide later', 'Später entscheiden') })
    .click();
  await expect.poll(inbox).toBe(1);

  // The same from the share menu of a phone.
  await page.goto(`/share?url=https://clips.example/${unique('no')}`);
  await page.getByRole('button', { name: say(page, 'Cancel', 'Abbrechen'), exact: true }).click();
  await expect(page).toHaveURL('/');
  expect(await inbox()).toBe(1);
  expect(await api(page, 'GET', '/jobs')).toEqual([]);
});

test('a link can wait in the inbox', async ({ page }) => {
  const name = unique('later');
  await paste(page, `https://clips.example/${name}`);
  const later = say(page, 'Decide later', 'Später entscheiden');
  await page.getByRole('dialog').getByRole('button', { name: later }).click();
  const row = page.locator('tr', { hasText: title(name) });
  await expect(row).toBeVisible();
  await row.getByRole('button', { name: say(page, 'Choose', 'Auswählen') }).click();
  await load(page, 'video');
  await expect(row).toBeHidden();
});

test('links are found in whatever is pasted', () => {
  // A list, a copied message and a note have to work without cleaning them up first.
  const text = `Look at this: https://clips.example/a, and (https://clips.example/b).
    https://clips.example/a
    https://clips.example/wiki_(film) https://clips.example/c?x=1&y=2
    clips.example/d
    nonsense
    just some words`;
  expect(findLinks(text)).toEqual({
    links: [
      'https://clips.example/a',
      'https://clips.example/b',
      'https://clips.example/wiki_(film)',
      'https://clips.example/c?x=1&y=2',
      'https://clips.example/d',
    ],
    broken: ['nonsense'],
  });
  expect(findLinks('https://a.example/1,https://a.example/2').links).toHaveLength(2);
  expect(findLinks('https://a.example/?u=https://b.example/').links).toHaveLength(1);
  expect(findLinks('http://[').broken).toEqual(['http://[']);
});

test('nothing that looks like an address is lost without a word', () => {
  // The field is emptied afterwards, so what is neither taken over nor named would be gone.
  const mixed =
    'https://clips.example/a clips.example/b (www.clips.example/c), clips.example:81/d.';
  expect(findLinks(mixed)).toEqual({
    links: [
      'https://clips.example/a',
      'https://clips.example/b',
      'https://www.clips.example/c',
      'https://clips.example:81/d',
    ],
    broken: [],
  });
  // Another scheme cannot be loaded, and "https://ftp://" even less.
  const other =
    'ftp://clips.example/f\nhttps://clips.example/a ftp://clips.example/g\nann@clips.example';
  expect(findLinks(other)).toEqual({
    links: ['https://clips.example/a'],
    broken: ['ftp://clips.example/f', 'ftp://clips.example/g', 'ann@clips.example'],
  });
  // Ordinary words stay text, and a server in the own network has no dot in its name.
  const text = 'Rated 3.5/10, e.g. and/or, by ann@clips.example/x: http://server:8080/a';
  expect(findLinks(text)).toEqual({ links: ['http://server:8080/a'], broken: [] });
});

test('several links are pasted at once and decided on together', async ({ page }) => {
  const [first, second, waiting] = [unique('fast'), unique('fast'), unique('fast')];
  const known = unique('fast');
  await api(page, 'POST', '/jobs', { url: `https://clips.example/${known}`, kind: 'video' });
  await expect.poll(async () => (await loaded(page, known)).length).toBe(1);

  await paste(
    page,
    `My list:\nhttps://clips.example/${first}\nnonsense\nhttps://clips.example/${second}
https://clips.example/${first} https://clips.example/${known}`,
  );
  const dialog = page.getByRole('dialog');
  const video = page.getByRole('region', { name: 'Video', exact: true });
  await expect(video.getByRole('button').first()).toContainText(say(page, '3 items', '3 Einträge'));
  // Closing it loses nothing.
  await page.keyboard.press('Escape');
  await expect(page.getByRole('alert')).toContainText('nonsense');
  await expect(page.locator('tbody tr')).toHaveCount(3);

  await api(page, 'POST', '/inbox', { url: `https://tunes.example/${waiting}` });
  await expect(page.locator('tbody tr')).toHaveCount(4);
  await page.getByRole('checkbox', { name: say(page, 'Select all', 'Alle markieren') }).isVisible();
  for (const link of [first, second, known, waiting]) {
    const label = say(page, `Select ${title(link)}`, `${title(link)} markieren`);
    await page.getByRole('checkbox', { name: label, exact: true }).check();
  }
  await page
    .locator('.selbar')
    .getByRole('button', { name: say(page, 'Choose', 'Auswählen') })
    .click();
  await expect(video.getByRole('button').first()).toContainText(say(page, '3 items', '3 Einträge'));
  await pick(page, 'video');
  // Two sites, so there is nothing to remember for "this" one.
  await expect(dialog.getByRole('checkbox')).toHaveCount(1);
  // What was loaded before is pointed out and only loaded again on purpose.
  const again = dialog.getByLabel(say(page, 'Load them again', 'Nochmal laden'));
  await expect(again).not.toBeChecked();
  await expect(loadButton(page, 'video')).toContainText(say(page, '2 items', '2 Einträge'));
  await expect(dialog).toContainText(say(page, '2 items stay', '2 Einträge bleiben'));
  await again.check();
  await expect(loadButton(page, 'video')).toContainText(say(page, '3 items', '3 Einträge'));
  await expect(dialog).toContainText(say(page, '1 item stays', '1 Eintrag bleibt'));
  await again.uncheck();
  await loadButton(page, 'video').click();
  await expect(dialog).toBeHidden();
  await expect(page.locator('tbody tr')).toHaveCount(2);
  for (const link of [first, second]) {
    await expect.poll(async () => (await loaded(page, link)).length).toBe(1);
  }
  expect(await loaded(page, known)).toHaveLength(1);
});

test('several links in the inbox are decided on together', async ({ page }) => {
  const [first, second] = [unique('fast'), unique('fast')];
  const tune = unique('fast');
  const list = unique('list');
  const folder = unique('Techno');
  for (const url of [
    `https://clips.example/${first}`,
    `https://clips.example/${second}`,
    `https://tunes.example/${tune}`,
    `https://clips.example/${list}`,
  ]) {
    await api(page, 'POST', '/inbox', { url });
  }
  await page.goto('/');
  for (const link of [first, second, tune, list]) {
    const label = say(page, `Select ${title(link)}`, `${title(link)} markieren`);
    await page.getByRole('checkbox', { name: label, exact: true }).check();
  }
  await page
    .locator('.selbar')
    .getByRole('button', { name: say(page, 'Choose', 'Auswählen') })
    .click();

  const dialog = page.getByRole('dialog');
  // The list has a choice of its own, and not every link has a video.
  await expect(dialog).toContainText(say(page, '1 item stays', '1 Eintrag bleibt'));
  await expect(dialog.getByRole('button', { name: /^Video/ })).toContainText('2');
  await expect(dialog.getByRole('button', { name: /^Audio/ })).toContainText('3');

  // Once a type is chosen, the link without it is one of those that stay.
  await pick(page, 'video');
  await expect(dialog).toContainText(say(page, '2 items stay', '2 Einträge bleiben'));
  await dialog.getByRole('button', { name: say(page, ', change', ', ändern') }).click();
  await expect(dialog).toContainText(say(page, '1 item stays', '1 Eintrag bleibt'));
  await pick(page, 'audio', 'MP3 (128 kbit)');
  await dialog.getByRole('button', { name: say(page, 'New folder', 'Neuer Ordner') }).click();
  await dialog.getByLabel('Name').fill(folder);
  await page.keyboard.press('Enter');
  await expect(chosenFolder(page)).toContainText(folder);
  await loadButton(page, 'audio').click();
  await expect(dialog).toBeHidden();

  await expect(page.locator('tbody tr')).toHaveCount(1);
  await expect(page.locator('tbody tr')).toContainText(title(list));
  for (const link of [first, second, tune]) {
    await expect
      .poll(async () => (await loaded(page, link))[0], { timeout: 20_000 })
      .toMatchObject({
        kind: 'audio',
        folder: `music/${folder}`,
        options: { format: 'mp3', bitrate: '128' },
      });
  }
});

test('a broken link explains itself', async ({ page }) => {
  await paste(page, 'https://clips.example/broken');
  await expect(page.getByRole('alert')).toContainText('This page does not exist.');
});

test('entries of a list are chosen and stay together', async ({ page }) => {
  const name = unique('list');
  await paste(page, `https://clips.example/${name}`);
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: /Load all pages|Alle Seiten laden/ }).click();
  await expect(dialog.getByText(/20 (of|von) 20/)).toBeVisible();
  const all = dialog.getByRole('checkbox', { name: say(page, 'Select all', 'Alle markieren') });
  await expect(all).toBeChecked();
  await all.click();
  await expect(dialog.getByText(/0 (of|von) 20/)).toBeVisible();
  for (const part of ['Part 2', 'Part 12', 'Part 20']) {
    await dialog.getByLabel(part, { exact: true }).check();
  }
  await expect(all).toBeChecked({ indeterminate: true });
  // Nobody has to scroll past a long list to choose what to load.
  await expect(all).toBeInViewport();
  await expect(dialog.getByRole('button', { name: /^Video/ })).toBeInViewport();
  await pick(page, 'video');
  await expect(dialog).toContainText(say(page, '3 items', '3 Einträge'));
  await loadButton(page, 'video').click();
  await expect(dialog).toBeHidden();
  await page.goto('/downloads');
  await expect(page.locator('tbody tr')).toHaveCount(1);
  await page
    .getByRole('button', { name: new RegExp(title(name)) })
    .first()
    .click();
  expect(await order(page)).toEqual([title(name), 'Part 2', 'Part 12', 'Part 20']);
});

test('a list without an end is read page by page, or only its one item', async ({ page }) => {
  await paste(page, `https://clips.example/${unique('endless-both-list')}`);
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText(/10 (of|von) 10/)).toBeVisible();
  // Loading all of it would never stop.
  await expect(dialog.getByRole('button', { name: /Load all pages|Alle Seiten/ })).toBeHidden();
  for (const count of [20, 30]) {
    await dialog.getByRole('button', { name: say(page, 'Load more', 'Mehr laden') }).click();
    await expect(dialog.getByText(new RegExp(`${count} (of|von) ${count}`))).toBeVisible();
  }
  await dialog.getByRole('button', { name: /Only this item|Nur diesen Eintrag/ }).click();
  await expect(dialog.getByText('Fast only')).toBeVisible();
  await load(page, 'video');
  await expect(dialog).toBeHidden();
  await expect.poll(async () => (await loaded(page, 'fast-only')).length).toBeGreaterThan(0);
});

test('the choice does not wait for a slow site', async ({ page }) => {
  const name = unique('single-fast');
  await paste(page, `https://clips.example/${name}`);
  const dialog = page.getByRole('dialog');
  const video = dialog.getByRole('button', { name: /^Video/ });
  await expect(video).toBeEnabled({ timeout: 1000 });
  await expect(dialog.getByRole('status')).toBeVisible();
  const before = await video.boundingBox();
  // The title appears later and does not move the button somebody is about to press.
  await expect(dialog.getByText(title(name))).toBeVisible();
  expect(await video.boundingBox()).toEqual(before);
  await page.keyboard.press('Escape');

  // Nobody has to wait for the title at all.
  const hasty = unique('single-fast');
  await paste(page, `https://clips.example/${hasty}`);
  await video.click({ timeout: 1000 });
  await loadButton(page, 'video').click({ timeout: 1000 });
  await expect(dialog).toBeHidden();
  await page.goto('/history');
  await expect(page.locator('tr', { hasText: title(hasty) })).toBeVisible();
});

test('a shared title is shown while the site is read', async ({ page }) => {
  const query = new URLSearchParams({
    url: `https://clips.example/${unique('slow-page')}`,
    title: 'My shared title',
  });
  await page.goto(`/share?${query}`);
  const reading = page.getByRole('status');
  await expect(reading.getByText('My shared title')).toBeVisible({ timeout: 1000 });
  await expect(page.getByRole('button', { name: /^Video/ })).toBeVisible();

  // Some apps have no field for the title and write it into the text.
  const text = `Title in the text: https://clips.example/${unique('slow-page')}`;
  await page.goto(`/share?${new URLSearchParams({ text })}`);
  await expect(reading.getByText('Title in the text', { exact: true })).toBeVisible({
    timeout: 1000,
  });
});

test('a quick preview brings the title before the site is read', async ({ page }) => {
  const name = unique('single-fast-preview');
  await paste(page, `https://clips.example/${name}`);
  const read = page.waitForResponse('**/api/inspect');
  await expect(page.getByRole('dialog').getByText(title(name))).toBeVisible({ timeout: 1000 });
  // The full reading still completes the rest, such as what was loaded before.
  await read;
  await expect(page.getByRole('dialog').getByText(title(name))).toBeVisible();
});

test('a single link can turn out to be a list or broken', async ({ page }) => {
  await paste(page, `https://clips.example/${unique('single-list')}`);
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('button', { name: /^Video/ })).toBeEnabled({ timeout: 1000 });
  await expect(dialog.getByText(/10 (of|von) 10/)).toBeVisible();
  await page.keyboard.press('Escape');

  await paste(page, `https://clips.example/${unique('single-broken')}`);
  await expect(dialog.getByText('This page does not exist.')).toBeVisible();
});

test('a long list starts empty and is filtered by words', async ({ page }) => {
  const link = `https://clips.example/${unique('long')}`;
  await paste(page, link);
  const dialog = page.getByRole('dialog');
  const filter = dialog.getByRole('searchbox');
  const all = dialog.getByRole('checkbox', {
    name: page.viewportSize()!.width > 700 ? /^Select/ : /markieren/,
  });
  const shown = dialog.locator('.ents.long label');
  const selected = (n: number) =>
    expect(dialog.getByText(new RegExp(`^${n} (of|von) 60`))).toBeVisible();
  // Nobody loads hundreds of entries by accident.
  await selected(0);
  await expect(shown).toHaveCount(60);

  // Accents do not matter, a minus hides, and only what is shown gets selected.
  await filter.fill('ame -mix');
  await expect(shown).toHaveCount(10);
  await all.check();
  await selected(10);
  // The next search keeps the first selection.
  await filter.fill('MIX solomun');
  await expect(shown).toHaveCount(10);
  await expect(all).not.toBeChecked();
  await all.check();
  await selected(20);
  await all.uncheck();
  await selected(10);

  await filter.fill('nothing like this');
  await expect(shown).toHaveCount(0);
  await expect(all).toBeDisabled();
  await filter.press('Escape');
  await expect(dialog).toBeVisible();
  await expect(shown).toHaveCount(60);

  const sent = page.waitForRequest((request) => request.url().endsWith('/api/groups'));
  await load(page, 'audio');
  const titles = (await sent).postDataJSON().entries.map((entry: { title: string }) => entry.title);
  expect(titles).toHaveLength(10);
  for (const name of titles) expect(name).toMatch(/^Âme live/);

  await expect(dialog).toBeHidden();

  // "Select all" does not load again what is already there.
  await expect
    .poll(async () => (await api(page, 'GET', '/jobs')).length, { timeout: 25_000 })
    .toBe(0);
  await paste(page, link);
  await all.check();
  await selected(50);
});

test('the failed entries of a list are one click away', async ({ page }) => {
  const name = unique('partly');
  const entry = (part: string) => ({ url: `https://clips.example/${name}/${part}`, title: part });
  await addVideo(page, unique('broken-other'));
  await api(page, 'POST', '/groups', {
    url: `https://clips.example/${name}`,
    title: title(name),
    kind: 'video',
    entries: ['broken-1', 'fast-2', 'broken-3', 'slow-4'].map(entry),
  });
  await page.goto('/downloads');
  await page.getByRole('button', { name: say(page, '2 failed', '2 fehlgeschlagen') }).click();
  await expect(page).toHaveURL('/history');
  await expect
    .poll(async () => (await order(page)).sort())
    .toEqual([title(name), 'broken-1', 'broken-3'].sort());

  // Only this list is repeated, not everything that ever failed.
  const groups: { id: number; title: string }[] = await api(page, 'GET', '/groups');
  const { id } = groups.find((group) => group.title === title(name))!;
  const retried: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST') retried.push(new URL(request.url()).pathname);
  });
  await page.getByRole('button', { name: say(page, 'Retry all', 'Alle wiederholen') }).click();
  await expect.poll(() => retried).toEqual([`/api/groups/${id}/retry`]);

  await page
    .getByRole('button', { name: title(name), exact: true })
    .first()
    .click();
  await expect(page.getByLabel(say(page, 'Status', 'Status'), { exact: true })).toHaveValue('');
});

test('something urgent overtakes a long list', async ({ page }) => {
  await api(page, 'PATCH', '/settings', { parallel: 2 });
  const [list, urgent] = [unique('course'), unique('urgent')];
  await addList(page, list, 5);
  await addVideo(page, urgent);
  await page.goto('/downloads');
  await expect(page.locator('tbody tr')).toHaveCount(2);
  await choose(page, title(urgent), 'Download now', 'Jetzt laden');
  const row = page.locator('tr', { hasText: title(urgent) });
  await expect(row).toContainText(say(page, 'Downloading', 'Lädt'));
  await expect.poll(() => order(page)).toEqual([title(urgent), title(list)]);
  await expect(page.locator('tr.grp')).toContainText(say(page, '1 active', '1 aktiv'));
});

test('the order changes by dragging and with the keyboard', async ({ page }) => {
  await api(page, 'PATCH', '/settings', { parallel: 1 });
  const names = [unique('one'), unique('two')];
  await addVideo(page, names[0]!);
  const list = unique('course');
  await addList(page, list, 3);
  await addVideo(page, names[1]!);
  await page.goto('/downloads');
  const [one, two, group] = [title(names[0]!), title(names[1]!), title(list)];
  await expect.poll(() => order(page)).toEqual([one, group, two]);
  await page.getByRole('button', { name: say(page, 'Order', 'Reihenfolge') }).click();
  const handle = (name: string) =>
    page.getByRole('button', { name: say(page, `Move ${name}`, `${name} verschieben`) });

  await handle(two).scrollIntoViewIfNeeded();
  const from = (await handle(two).boundingBox())!;
  const to = (await page.locator('tr', { hasText: group }).boundingBox())!;
  await page.mouse.move(from.x + 15, from.y + 15);
  await page.mouse.down();
  await page.mouse.move(from.x + 15, (from.y + to.y) / 2, { steps: 5 });
  await page.mouse.move(from.x + 15, to.y + 5, { steps: 5 });
  await page.mouse.up();
  await expect.poll(() => order(page)).toEqual([one, two, group]);

  await handle(group).press('ArrowUp');
  await expect.poll(() => order(page)).toEqual([one, group, two]);
  await expect(handle(group)).toBeFocused();

  await page.locator('.fold', { hasText: group }).click();
  await handle('Part 3').press('ArrowUp');
  await expect.poll(() => order(page)).toEqual([one, group, 'Part 1', 'Part 3', 'Part 2', two]);
});

test('pausing and resuming a list', async ({ page }) => {
  const name = unique('course');
  await addList(page, name, 4);
  await page.goto('/downloads');
  const row = page.locator('tr.grp');
  await row.getByRole('button', { name: say(page, 'Pause', 'Pausieren') }).click();
  await expect(row).toContainText(say(page, 'Paused', 'Pausiert'));
  await row.getByRole('button', { name: say(page, 'Resume', 'Fortsetzen') }).click();
  await expect(row).toContainText(say(page, '3 active', '3 aktiv'));
});

test('the history shows lists the same way, moves and deletes them', async ({ page }) => {
  const name = unique('course');
  const folder = unique('Techno');
  await addList(page, name, 3, 'fast');
  await page.goto('/history');
  const row = page.locator('tr.grp', { hasText: title(name) });
  await expect(row).toContainText(say(page, '3 of 3 done', '3 von 3 fertig'), { timeout: 20_000 });
  await row
    .getByRole('button', { name: new RegExp(title(name)) })
    .first()
    .click();
  await expect(page.locator('tr.subr')).toHaveCount(3);

  await choose(page, title(name), 'Change folder', 'Ordner ändern');
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: say(page, 'New folder', 'Neuer Ordner') }).click();
  await dialog.getByLabel('Name').fill(folder);
  await page.keyboard.press('Enter');
  await expect(chosenFolder(page)).toContainText(folder);
  await dialog.getByRole('button', { name: say(page, 'Change', 'Ändern'), exact: true }).click();
  await expect(row).toContainText(`videos/${folder}`);

  // The filter finds what lies in a folder.
  if (page.viewportSize()!.width < 700) {
    await page.getByRole('button', { name: 'Filter' }).click();
  }
  const filter = page.getByLabel(say(page, 'Folder', 'Ordner'), { exact: true });
  await filter.selectOption(`videos/${folder}`);
  await expect(page.locator('tr.subr')).toHaveCount(3);
  await expect(page.locator('tr.grp')).toHaveCount(1);
  await filter.selectOption('');

  await page.getByLabel(say(page, 'Search', 'Suchen')).fill('nothing like this');
  await expect(page.getByText(say(page, 'Nothing found', 'Nichts gefunden'))).toBeVisible();
  await page.getByLabel(say(page, 'Search', 'Suchen')).fill('');
  await expect(row).toBeVisible();

  await choose(page, title(name), 'Delete …', 'Löschen …');
  await expect(dialog).toContainText('3');
  await dialog.getByText(say(page, 'Entry and files', 'Eintrag und Dateien')).click();
  await dialog.getByRole('button', { name: say(page, 'Delete files', 'Dateien löschen') }).click();
  await expect(row).toBeHidden();
});

test('a download without a folder in the app is asked about again', async ({ page }) => {
  // Everything loaded with version 2 is like this, and so is what lay in a deleted folder.
  const link = unique('fast');
  const { id } = await addFolder(page, unique('Gone'), 'video');
  await api(page, 'POST', '/jobs', {
    url: `https://clips.example/${link}`,
    title: title(link),
    kind: 'video',
    folder: id,
  });
  await expect.poll(async () => (await loaded(page, link)).length).toBe(1);
  await page.request.delete(`/api/folders/${id}`);
  await page.goto('/history');
  await choose(page, title(link), 'Download again', 'Erneut laden');
  await load(page, 'video');
  await expect(page.getByRole('dialog')).toBeHidden();
  await expect
    .poll(async () => (await loaded(page, link)).map((job) => job.folder))
    .toContain('videos');
});

test('folders are created, changed and removed', async ({ page }) => {
  await page.goto('/settings/folders');
  const dialog = page.getByRole('dialog');
  const row = (name: string) => page.locator('tr', { hasText: name });
  const button = (english: string, german: string) =>
    dialog.getByRole('button', { name: say(page, english, german), exact: true });
  const edit = (name: string) =>
    page.getByRole('button', { name: say(page, `Edit: ${name}`, `Bearbeiten: ${name}`) }).click();

  // The three main folders always exist, so their menu does not offer to delete them.
  const actions = say(page, 'Actions for Videos', 'Aktionen für Videos');
  await page.getByRole('button', { name: actions, exact: true }).click();
  await expect(page.locator('.menu')).toContainText(
    say(page, 'New folder inside', 'Neuer Ordner darin'),
  );
  await expect(page.locator('.menu')).not.toContainText(say(page, 'Delete', 'Löschen'));
  await page.keyboard.press('Escape');

  const [main, child] = [unique('Late Films'), unique('Noir')];
  await page.getByRole('button', { name: say(page, 'New folder', 'Neuer Ordner') }).click();
  await dialog.getByLabel('Name').fill(main);
  await button('Create', 'Anlegen').click();
  const path = `videos/${main.replaceAll(' ', '_')}`;
  await expect(row(main)).toContainText(path);

  // What lies inside takes its type from there.
  await choose(page, main, 'New folder inside', 'Neuer Ordner darin');
  await expect(dialog.getByLabel(say(page, 'Type', 'Art'))).toBeHidden();
  await dialog.getByLabel('Name').fill(child);
  await button('Create', 'Anlegen').click();
  await expect(row(child)).toContainText(`${path}/${child}`);

  await edit(child);
  await expect(dialog.getByLabel(/\.nfo/)).toHaveCount(0);
  await dialog.getByLabel(/Tags|tags/).fill('Night, City');
  await button('Save', 'Speichern').click();
  await expect(row(child)).toContainText(
    say(page, 'suggested for: city, night', 'vorgeschlagen bei: city, night'),
  );

  await edit(main);
  await dialog.getByLabel(/\.nfo/).check();
  const onDisk = dialog.getByLabel(say(page, 'Folder on disk', 'Ordner auf der Festplatte'));
  await onDisk.fill('../outside');
  await button('Save', 'Speichern').click();
  await expect(dialog.getByRole('alert')).toBeVisible();
  await onDisk.fill('cinema');
  await button('Save', 'Speichern').click();
  await expect(row(main)).toContainText(say(page, '.nfo files', '.nfo-Dateien'));
  await expect(row(child)).toContainText(`cinema/${child}`);

  // It says how much goes, and that files stay.
  await choose(page, main, 'Delete', 'Löschen');
  await expect(dialog).toContainText(say(page, '1 folder inside', '1 Ordner darin'));
  await expect(dialog).toContainText(say(page, 'stay on the disk', 'bleiben auf der Festplatte'));
  await button('Delete', 'Löschen').click();
  await expect(row(main)).toBeHidden();
  await expect(row(child)).toBeHidden();
});

test('a preset explains itself and names itself', async ({ page }) => {
  await page.goto('/settings/presets');
  const add = page.getByRole('button', { name: say(page, 'New preset', 'Neue Vorgabe') });
  await add.click();
  const dialog = page.getByRole('dialog');
  const save = dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') });
  const name = dialog.getByLabel(say(page, 'Name on the button', 'Name auf dem Knopf'));
  const [format, bitrate] = [dialog.getByLabel('Format'), dialog.getByLabel('Bitrate')];
  await dialog.getByLabel(say(page, 'Type', 'Art')).selectOption('audio');
  await expect(name).toHaveValue(say(page, 'MP3 (variable)', 'MP3 (variabel)'));
  // Car radios are a matter of MP3 only.
  await expect(dialog).toContainText(/car radios then|Autoradios zeigen/);
  await format.selectOption('opus');
  await expect(dialog).not.toContainText(/car radios then|Autoradios zeigen/);
  await bitrate.selectOption('320');
  await expect(name).toHaveValue('Opus (320 kbit)');
  // A bitrate is only offered for formats that have one, and comes back with them.
  await format.selectOption('flac');
  await expect(bitrate).toBeHidden();
  await expect(name).toHaveValue('FLAC');
  await format.selectOption('mp3');
  await expect(bitrate).toHaveValue('320');

  // A name of one's own stays, until it is taken away again.
  const own = unique('Car');
  await name.fill(own);
  await bitrate.selectOption('256');
  await expect(name).toHaveValue(own);
  await save.click();
  const row = page.locator('tr', { hasText: own });
  await expect(row).toContainText('256 kbit/s');
  await page.getByRole('button', { name: new RegExp(`: ${own}$`) }).click();
  await expect(name).toHaveValue(own);
  await name.fill('');
  await name.blur();
  await expect(name).toHaveValue('MP3 (256 kbit)');
  await save.click();
  await expect(row).toBeHidden();
  await choose(page, 'MP3 (256 kbit)', 'Delete', 'Löschen');
  await expect(page.locator('tr', { hasText: 'MP3 (256 kbit)' })).toBeHidden();
});

test('the language can be changed', async ({ page }) => {
  await page.goto('/settings/general');
  await page.getByLabel(say(page, 'Language', 'Sprache')).selectOption('en');
  await expect(page.getByRole('heading', { name: 'General' })).toBeVisible();
  await page.getByLabel('Language').selectOption('de');
  await expect(page.getByRole('heading', { name: 'Allgemein' })).toBeVisible();
  // Presets nobody named follow the language as well.
  await page.goto('/settings/presets');
  await expect(page.locator('tbody')).toContainText('Wie geliefert');
  await page.goto('/settings/general');
  await page.getByLabel('Sprache').selectOption('auto');
});

test('sharing from another app opens the same question', async ({ page }) => {
  const name = unique('shared');
  await page.goto(`/share?text=${encodeURIComponent(`Look: https://clips.example/${name}`)}`);
  await expect(page.getByText(title(name))).toBeVisible();
  await load(page, 'video');
  await expect(page.getByRole('heading', { level: 1 })).toContainText('videos/');
  await expect(page.getByText(say(page, 'You can close', 'Du kannst dieses'))).toBeVisible();
});

const requirePassword = (page: Page) =>
  page.getByLabel(say(page, 'Require password', 'Passwort-Pflicht'));

async function turnOnSignIn(page: Page) {
  await page.goto('/settings/sign-in');
  await requirePassword(page).selectOption('password');
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel(say(page, 'Username', 'Benutzername')).fill('admin');
  await fillPassword(dialog, 'correct horse');
  await dialog.getByRole('button', { name: say(page, 'Turn on', 'einschalten') }).click();
  await expect(dialog).toBeHidden();
}

async function turnOffSignIn(page: Page) {
  await page.goto('/settings/sign-in');
  await requirePassword(page).selectOption('off');
  await expect(requirePassword(page)).toHaveValue('off');
}

/** The groups of the settings with their pages, as far as the user can see them. */
async function settingsMenu(page: Page) {
  await page.goto('/settings');
  await expect(page.locator('.sub button').first()).toBeVisible();
  return page
    .locator('.sub section')
    .evaluateAll((groups) =>
      groups.map((group) =>
        [...group.querySelectorAll('h2, button')].map((entry) => entry.textContent!.trim()),
      ),
    );
}

test('the version is always visible', async ({ page }) => {
  const { version } = await api(page, 'GET', '/me');
  if (page.viewportSize()!.width > 700) {
    for (const path of ['/', '/downloads', '/settings/general']) {
      await page.goto(path);
      await expect(page.locator('nav .version')).toHaveText(version);
      await expect(page.locator('nav .version')).toBeVisible();
    }
  } else {
    // There is no sidebar, so it stands below the list of settings.
    await page.goto('/settings');
    await expect(page.locator('.sub .version')).toHaveText(`Media Inbox ${version}`);
  }
});

const everyoneText = (page: Page) =>
  say(page, 'Changes here apply to all users.', 'Änderungen hier gelten für alle Benutzer.');

test('settings without sign-in are one plain list', async ({ page }) => {
  expect(await settingsMenu(page)).toEqual([
    page.viewportSize()!.width > 700
      ? ['General', 'Folders', 'Presets', 'Sign-in', 'Packages', 'Updates']
      : ['Allgemein', 'Ordner', 'Vorgaben', 'Anmeldung', 'Pakete', 'Updates'],
  ]);
  const everyone = page.getByText(everyoneText(page));
  await page.goto('/settings/general');
  await expect(page.getByLabel(say(page, 'Language', 'Sprache'))).toBeVisible();
  await expect(
    page.getByLabel(say(page, 'Simultaneous downloads', 'Gleichzeitige Downloads')),
  ).toBeVisible();
  await expect(everyone).toBeHidden();
  // One person has one list, and nothing is "mine" or "shared".
  for (const path of ['folders', 'presets']) {
    await page.goto(`/settings/${path}`);
    await expect(page.locator('table')).toHaveCount(1);
    await expect(page.locator('.pane')).not.toContainText(/shared|gemeinsam/i);
  }
  // Pages that make no sense now lead to the first one.
  await page.goto('/settings/users');
  await expect(
    page.getByRole('heading', { name: say(page, 'General', 'Allgemein') }),
  ).toBeVisible();
});

test('administrators and other users see different settings', async ({ page, browser }) => {
  await turnOnSignIn(page);
  const desktop = page.viewportSize()!.width > 700;
  const mine = desktop
    ? ['My account', 'Profile', 'Appearance', 'My folders', 'My presets', 'My devices']
    : ['Mein Konto', 'Profil', 'Darstellung', 'Meine Ordner', 'Meine Vorgaben', 'Meine Geräte'];
  const administration = desktop
    ? 'Administration, General, Sign-in, Users, Shared folders, Shared presets, Packages, Updates'
    : 'Verwaltung, Allgemein, Anmeldung, Benutzer, Gemeinsame Ordner, Gemeinsame Vorgaben, Pakete, Updates';
  expect(await settingsMenu(page)).toEqual([mine, administration.split(', ')]);

  // Every page says whom it concerns.
  const everyone = page.getByText(everyoneText(page));
  const forAll = [
    ...['general', 'sign-in', 'users', 'shared-folders', 'shared-presets'],
    ...['packages', 'updates'],
  ];
  for (const name of forAll) {
    await page.goto(`/settings/${name}`);
    await expect(everyone, name).toBeVisible();
  }
  for (const name of ['profile', 'appearance', 'my-folders', 'my-presets', 'devices']) {
    await page.goto(`/settings/${name}`);
    await expect(page.locator('.pane h1')).toBeVisible();
    await expect(everyone, name).toBeHidden();
  }

  // Shared folders and presets are made on their own pages.
  const dialog = page.getByRole('dialog');
  const shared = { folder: unique('Together'), preset: unique('Shared') };
  await page.goto('/settings/shared-folders');
  const sharedFolder = say(page, 'New shared folder', 'Neuer gemeinsamer Ordner');
  await page.getByRole('button', { name: sharedFolder }).click();
  await dialog.getByLabel('Name').fill(shared.folder);
  await dialog.getByRole('button', { name: say(page, 'Create', 'Anlegen') }).click();
  await expect(page.locator('tr', { hasText: shared.folder })).toBeVisible();
  await page.goto('/settings/shared-presets');
  const sharedPreset = say(page, 'New shared preset', 'Neue gemeinsame Vorgabe');
  await page.getByRole('button', { name: sharedPreset }).click();
  await dialog
    .getByLabel(say(page, 'Name on the button', 'Name auf dem Knopf'))
    .fill(shared.preset);
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(page.locator('tr', { hasText: shared.preset })).toBeVisible();

  const username = unique('kim');
  await api(page, 'POST', '/users', { username, password: 'battery staple' });
  const context = await browser.newContext({
    locale: desktop ? 'en-US' : 'de-DE',
    viewport: page.viewportSize(),
  });
  const kim = await context.newPage();
  await context.request.post('/api/login', { data: { username, password: 'battery staple' } });
  expect(await settingsMenu(kim)).toEqual([mine]);
  for (const name of forAll) {
    await kim.goto(`/settings/${name}`);
    await expect(kim.locator('.pane h1'), name).toHaveText(mine[1]!);
  }
  // What is shared can be copied, but not changed.
  await kim.goto('/settings/my-presets');
  const presets = kim.getByRole('region', {
    name: say(page, 'Shared presets', 'Gemeinsame Vorgaben'),
  });
  const copyButton = say(page, 'Copy for me', 'Für mich kopieren');
  await expect(presets.getByRole('button', { name: /^(Edit|Bearbeiten)/ })).toHaveCount(0);
  await presets.getByRole('button', { name: `${copyButton}: ${shared.preset}` }).click();
  const editCopy = say(page, `Edit: ${shared.preset}`, `Bearbeiten: ${shared.preset}`);
  await expect(kim.getByRole('button', { name: editCopy })).toBeVisible();

  await kim.goto('/settings/my-folders');
  await expect(kim.getByRole('button', { name: /^(Edit|Bearbeiten)/ })).toHaveCount(0);
  await choose(kim, shared.folder, 'Copy for me', 'Für mich kopieren');
  const editFolder = say(page, `Edit: ${shared.folder}`, `Bearbeiten: ${shared.folder}`);
  await expect(kim.getByRole('button', { name: editFolder })).toBeVisible();

  // While loading, they create own folders only.
  await kim.goto(`/share?url=https://clips.example/${unique('fast')}`);
  await pick(kim, 'video');
  await kim.getByRole('button', { name: say(page, 'New folder', 'Neuer Ordner') }).click();
  await expect(kim.locator('.new optgroup')).toHaveCount(1);
  const personal = unique('Personal');
  await kim.getByLabel('Name').fill(personal);
  await kim.keyboard.press('Enter');
  await expect(chosenFolder(kim)).toContainText(personal);
  const own = kim.getByRole('group', { name: say(page, 'My folders', 'Meine Ordner') });
  await expect(own.getByRole('button', { name: personal })).toBeVisible();
  await page.goto('/settings/my-folders');
  await expect(page.locator('tr', { hasText: shared.folder })).toBeVisible();
  await expect(page.locator('tr', { hasText: personal })).toBeHidden();

  // Administrators hand a main folder over in both directions.
  await page.goto('/settings/shared-folders');
  await choose(page, shared.folder, 'Move to my folders', 'Zu meinen Ordnern');
  await expect(page).toHaveURL('/settings/my-folders');
  await expect(page.getByRole('button', { name: editFolder })).toBeVisible();
  await choose(page, shared.folder, 'Move to shared folders', 'Zu den gemeinsamen Ordnern');
  await expect(page).toHaveURL('/settings/shared-folders');
  await expect(page.getByRole('button', { name: editFolder })).toBeVisible();

  // New rights show at once, without loading the page again.
  const user = (await api(page, 'GET', '/users')).find(
    (user: { username: string }) => user.username === username,
  );
  // That includes changes while the page is still connecting to the live updates.
  await kim.route('**/api/events', async (route) => {
    await new Promise((done) => setTimeout(done, 600));
    await route.continue();
  });
  await kim.goto('/settings/profile');
  await expect(kim.locator('.pane h1')).toBeVisible();
  const users = kim.locator('.sub button', { hasText: administration.split(', ')[3] });
  await expect(users).toHaveCount(0);
  await api(page, 'PATCH', `/users/${user.id}`, { is_admin: true });
  await expect(users).toHaveCount(1);
  await api(page, 'PATCH', `/users/${user.id}`, { is_admin: false });
  await expect(users).toHaveCount(0);
  await context.close();
  await turnOffSignIn(page);
});

test('what is remembered for a site can be undone in the presets', async ({ page }) => {
  await api(page, 'POST', '/jobs', {
    url: `https://clips.example/${unique('fast')}`,
    kind: 'audio',
    always: true,
  });
  await page.goto('/settings/presets');
  const askAgain = page.getByRole('button', { name: /^clips\.example: / });
  await expect(page.locator('.row', { has: askAgain })).toContainText('music/');
  await askAgain.click();
  await expect(askAgain).toBeHidden();
  expect(await api(page, 'GET', '/always')).toEqual([]);
});

test('sign-in, a phone connected by code, and turning it off again', async ({ page, browser }) => {
  await turnOnSignIn(page);
  // Another page of the settings is open, and the own name changes to the profile.
  const own = page.locator('nav.main').getByRole('link').last();
  if (page.viewportSize()!.width < 700) await expect(own).toBeHidden();
  else {
    await own.click();
    await expect(page).toHaveURL('/settings/profile');
    await expect(page.getByRole('heading', { name: say(page, 'Profile', 'Profil') })).toBeVisible();
    await page.goto('/settings/sign-in');
  }
  const dialog = page.getByRole('dialog');
  await page.goto('/settings/profile');

  // The name others see and the one for signing in are separate.
  const shown = page.getByLabel(say(page, 'Display name', 'Anzeigename'));
  await shown.fill('Sam Example');
  await shown.press('Enter');
  await expect(page.locator('.toast')).toBeHidden({ timeout: 10_000 });
  await page.getByRole('button', { name: /Change username|Benutzername ändern/ }).click();
  await dialog.getByLabel(say(page, 'Username', 'Benutzername')).fill('two words');
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(dialog.getByRole('alert')).toContainText(say(page, 'spaces', 'Leerzeichen'));
  await dialog.getByLabel(say(page, 'Username', 'Benutzername')).fill('sam@mail.example');
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(dialog).toBeHidden();
  await page.goto('/settings/users');
  await expect(page.locator('tr', { hasText: 'Sam Example' })).toContainText('sam@mail.example');

  // Usernames are unique, and a new password is entered twice.
  await page.getByRole('button', { name: say(page, 'New user', 'Neuer Benutzer') }).click();
  const save = dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') });
  const username = dialog.getByLabel(say(page, 'Username', 'Benutzername')).first();
  const taken = say(page, 'already taken', 'schon vergeben');
  await username.fill('SAM@mail.example');
  await expect(dialog).toContainText(taken);
  await fillPassword(dialog, 'battery staple');
  await save.click();
  await expect(dialog.getByRole('alert')).toContainText(taken);
  const kim = unique('kim');
  await username.fill(kim);
  await expect(dialog.locator('.f').first()).not.toContainText(taken);
  await fillPassword(dialog, 'battery staple', 'battery stable');
  await save.click();
  await expect(dialog.getByRole('alert')).toContainText(say(page, 'not the same', 'nicht überein'));
  await expect(dialog.locator('input[type=password]')).toHaveCount(2);
  await dialog
    .getByRole('button', { name: say(page, 'Show', 'Anzeigen') })
    .first()
    .click();
  await expect(dialog.locator('input[type=password]')).toHaveCount(0);
  await fillPassword(dialog, 'battery staple');
  await save.click();
  await expect(page.locator('tr', { hasText: kim })).toBeVisible();

  await page.goto('/settings/devices');
  const pairing = page.waitForResponse('**/api/pairings');
  await page.getByRole('button', { name: say(page, 'Connect phone', 'Handy verbinden') }).click();
  const { url } = await (await pairing).json();
  await expect(dialog.getByRole('img', { name: 'QR' })).toBeVisible();

  let device = unique('Phone');
  const { userAgent } = devices['Pixel 7'];
  const context = await browser.newContext({ locale: 'en-US', userAgent });
  // Only sites with https learn the model.
  await context.addInitScript(() => {
    const data = { getHighEntropyValues: async () => ({ model: 'Pixel 8 Pro' }) };
    Object.defineProperty(navigator, 'userAgentData', { value: data });
  });
  const phone = await context.newPage();
  await phone.goto('/');
  await expect(phone.getByRole('button', { name: 'Sign in' })).toBeVisible();
  await phone.goto(url);
  await expect(phone.getByLabel('Device name')).toHaveValue('Pixel 8 Pro');
  await phone.getByLabel('Device name').fill(device);
  await phone.getByRole('button', { name: 'Connect' }).click();
  await expect(phone.getByRole('heading', { name: 'Inbox' })).toBeVisible();

  await dialog.getByRole('button', { name: say(page, 'Done', 'Fertig') }).click();
  const known = await api(page, 'GET', '/devices');
  expect(known.find(({ name }: { name: string }) => name === device).phone).toBe(true);
  // The old name is selected, so typing replaces it without a click.
  await choose(page, device, 'Rename', 'Umbenennen');
  const nameField = dialog.getByRole('textbox');
  await expect(nameField).toBeFocused();
  await expect(nameField).toHaveValue(device);
  device = unique('Renamed');
  await page.keyboard.type(device);
  await page.keyboard.press('Enter');
  await expect(page.locator('tr', { hasText: device })).toBeVisible();
  // The app needs full access, so a browser cannot be limited to adding links.
  await page
    .getByRole('button', { name: `${say(page, 'Actions for', 'Aktionen für')} ${device}` })
    .click();
  await expect(page.getByRole('button', { name: say(page, 'Remove', 'Entfernen') })).toBeVisible();
  await expect(
    page.getByRole('button', { name: say(page, 'Add links only', 'Nur Links hinzufügen') }),
  ).toBeHidden();
  await page.keyboard.press('Escape');
  await choose(page, device, 'Lock for now', 'Vorerst sperren');
  await expect(page.locator('tr', { hasText: device })).toContainText(
    say(page, 'Locked', 'Gesperrt'),
  );
  await phone.reload();
  await expect(phone.getByRole('button', { name: 'Sign in' })).toBeVisible();
  await phone.getByLabel('Username').fill('sam@mail.example');
  await phone.locator('input[type=password]').fill('wrong');
  await phone.getByRole('button', { name: 'Sign in' }).click();
  await expect(phone.getByRole('alert')).toHaveText('Username or password is wrong.');
  await context.close();

  await turnOffSignIn(page);
});

test('signing in with an external provider', async ({ page, browser }) => {
  await turnOnSignIn(page);
  const dialog = page.getByRole('dialog');
  await page.getByRole('button', { name: say(page, 'Set up', 'Einrichten') }).click();
  await dialog.getByLabel(say(page, 'Address', 'Adresse')).fill('http://127.0.0.1:8796/provider');
  await dialog.getByLabel('Client').first().fill('inbox');
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(dialog).toBeHidden();

  // Somebody who is not linked and in no allowed group is told what to do.
  const context = await browser.newContext({ locale: 'en-US' });
  const phone = await context.newPage();
  const shared = `/share?text=${encodeURIComponent('Look: https://clips.example/holiday')}`;
  await phone.goto(shared);
  await phone.getByRole('link', { name: 'Sign in with Authentik' }).click();
  await expect(phone.getByRole('alert')).toContainText('is not linked');

  await page.goto('/settings/profile');
  await page.getByRole('button', { name: say(page, 'Link', 'Verknüpfen'), exact: true }).click();
  await expect(page.getByText(say(page, 'Linked to your', 'Mit Deinem Konto'))).toBeVisible();
  await expect(page.locator('.toast')).toContainText(say(page, 'is linked', 'ist verknüpft'));

  // Groups of the provider decide who is an administrator; the user list says so.
  await page.goto('/settings/sign-in');
  await page.getByRole('button', { name: say(page, 'Change', 'Ändern'), exact: true }).click();
  await dialog.getByLabel(say(page, 'Administrator groups', 'Admin-Gruppen')).fill('family');
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(dialog).toBeHidden();
  await page.goto('/settings/users');
  await expect(page.locator('tbody')).toContainText(
    say(page, 'through Authentik', 'über Authentik'),
  );
  await page.locator('tbody .men button').first().click();
  await page.getByRole('button', { name: say(page, 'Edit', 'Bearbeiten'), exact: true }).click();
  await expect(dialog).toContainText(say(page, 'decides through its groups', 'über seine Gruppen'));
  await dialog.getByLabel('Administrator').uncheck();
  await expect(dialog).toContainText(say(page, 'The rights come back', 'Das Recht kommt'));
  await page.keyboard.press('Escape');
  await page.goto('/settings/profile');

  // Now the phone gets in, and what was shared is still there.
  await phone.getByRole('link', { name: 'Sign in with Authentik' }).click();
  await expect(phone.getByText('Holiday')).toBeVisible();
  await expect
    .poll(async () => (await api(phone, 'GET', '/me')).device.name)
    .toMatch(/^Chrome \(\w+\)$/);
  expect(new URL(phone.url()).pathname + new URL(phone.url()).search).toBe(shared);
  await context.close();

  await page.getByRole('button', { name: say(page, 'Unlink', 'Verknüpfung lösen') }).click();
  await expect(page.getByText(say(page, 'Link it to', 'Verknüpfen, um'))).toBeVisible();
  await page.goto('/settings/sign-in');
  await page.getByRole('button', { name: say(page, 'Change', 'Ändern'), exact: true }).click();
  await dialog.getByRole('button', { name: say(page, 'Turn off', 'Ausschalten') }).click();
  await expect(dialog).toBeHidden();
  await turnOffSignIn(page);
});

test('the folder of a download is readable beside a running list', async ({ page }) => {
  test.skip(page.viewportSize()!.width < 1200, 'Narrow screens have no column for it.');
  const { id: folder } = await addFolder(page, unique('Trip'), 'video');
  const list = unique('slow-list');
  const single = unique('slow-concert-in-the-courtyard-of-the-old-castle');
  await addList(page, list, 2);
  const job = { url: `https://clips.example/${single}`, kind: 'video', folder };
  await api(page, 'POST', '/jobs', job);
  await page.goto('/downloads');
  // Its status is wide and used to squeeze the path until the words broke.
  await expect(page.locator('tr', { hasText: title(list) }).locator('.col .bar')).toBeVisible();
  const path = page.locator('tr', { hasText: title(single) }).locator('.col .path');
  expect((await path.boundingBox())!.height).toBeLessThan(30);
});

test('statistics name sites only after a click and keep long names off the bars', async ({
  page,
}) => {
  const site = `${unique('a-host-with-a-very-long-name')}.example`;
  const stat = { day: '2999-01-01', kind: 'video', downloads: 1, failed: 0, seconds: 1 };
  const { user } = await api(page, 'GET', '/me');
  await page.route('**/api/stats?*', (route) =>
    route.fulfill({
      json: [
        { ...stat, user_id: user.id, site_name: site, bytes: 2e6 },
        { ...stat, user_id: user.id + 1000, site_name: '', bytes: 3e6 },
      ],
    }),
  );
  await page.goto('/statistics');
  // The total covers everyone.
  await expect(page.locator('.big')).toContainText('5 MB');
  const name = page.getByText(site);
  await expect(page.getByText(say(page, 'Your sites', 'Deine Seiten'))).toBeVisible();
  await expect(name).toBeHidden();
  await page.getByText(say(page, 'Your sites', 'Deine Seiten')).click();
  await expect(name).toBeVisible();
  // What others loaded is not listed as a site of one's own.
  await expect(page.locator('details .hb')).toHaveCount(1);
  expect(await name.evaluate((element) => element.scrollWidth - element.clientWidth)).toBeLessThan(
    2,
  );
});

test('no page is wider than the screen', async ({ page }) => {
  await addList(page, unique('a-list-with-a-rather-long-name-that-needs-space'), 2);
  const settings = ['general', 'folders', 'presets', 'sign-in', 'packages', 'updates'];
  const paths = ['/', '/downloads', '/history', '/statistics', '/settings'];
  for (const path of [...paths, ...settings.map((name) => `/settings/${name}`)]) {
    await page.goto(path);
    await expect(page.getByRole('heading').first()).toBeVisible();
    const main = page.locator('main');
    expect(
      await main.evaluate((element) => element.scrollWidth - element.clientWidth),
      path,
    ).toBeLessThan(2);
  }
  // The smallest phones, with folders as deep and names as long as they get.
  await page.setViewportSize({ width: 360, height: 700 });
  let parent = (await mainFolder(page, 'video')).id;
  for (let depth = 0; depth < 3; depth++) {
    const name = unique('A_folder_with_a_name_that_never_seems_to_end');
    parent = (await api<Folder>(page, 'POST', '/folders', { name, parent })).id;
  }
  const link = unique('slow');
  const deep = { url: `https://clips.example/${link}`, kind: 'video', folder: parent };
  await api(page, 'POST', '/jobs', deep);
  const wider = (element: Element) => element.scrollWidth - element.clientWidth;
  for (const path of ['/settings/folders', '/downloads']) {
    await page.goto(path);
    await expect(page.locator('tbody tr').first()).toBeVisible();
    expect(await page.locator('main').evaluate(wider), path).toBeLessThan(2);
  }
  await page.goto(`/share?url=https://clips.example/${unique('fast')}`);
  for (const step of [1, 2]) {
    if (step === 2) await page.locator('.what .first').first().click();
    await expect(page.locator(step === 1 ? '.what' : '.dirs')).toBeVisible();
    expect(await page.locator('.page').evaluate(wider), `step ${step}`).toBeLessThan(2);
    const heights = await page
      .locator('.page button')
      .evaluateAll((all) => all.map((button) => button.getBoundingClientRect().height));
    expect(Math.min(...heights)).toBeGreaterThanOrEqual(44);
  }
});

test('deleting many entries shows how far it is and can be stopped', async ({ page }) => {
  const name = unique('many');
  await addList(page, name, 6, 'fast');
  await page.goto('/history');
  await expect(page.locator('tr', { hasText: title(name) })).toContainText(/6 (of|von) 6/);
  const left = async () =>
    (await api(page, 'GET', '/jobs?view=history')).filter((job: { url: string }) =>
      job.url.includes(name),
    ).length;
  await page.route('**/api/jobs/*', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 400));
    await route.continue();
  });
  await choose(page, title(name), 'Delete …', 'Löschen …');
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('radio')).toHaveCount(3);
  // A long text beside it must not squeeze a radio button.
  const widths = await dialog
    .getByRole('radio')
    .evaluateAll((all) => all.map((radio) => radio.getBoundingClientRect().width));
  expect(widths).toEqual([20, 20, 20]);
  // On a phone, the sheet fills the whole width.
  if (page.viewportSize()!.width < 700) {
    expect((await dialog.boundingBox())!.width).toBe(page.viewportSize()!.width);
  }
  await dialog.getByRole('button', { name: say(page, 'Delete', 'Löschen'), exact: true }).click();
  await expect(dialog.getByRole('button', { name: /\d (of|von) 6/ })).toBeDisabled();
  await dialog.getByRole('button', { name: say(page, 'Cancel', 'Abbrechen') }).click();
  await page.waitForTimeout(1200);
  const rest = await left();
  expect(rest).toBeGreaterThan(1);
  expect(rest).toBeLessThan(6);
});

/** The labels of all selects that show nothing, although one of their options is stored. */
const emptySelects = (page: Page) =>
  page
    .locator('select')
    .evaluateAll((all) =>
      (all as HTMLSelectElement[])
        .filter((select) => select.selectedIndex < 0)
        .map((select) => select.ariaLabel ?? select.closest('label')?.textContent),
    );

test('every select shows what is stored', async ({ page }) => {
  await addVideo(page, unique('waiting'));
  await page.goto('/settings/general');
  const parallel = page.getByLabel(say(page, 'Simultaneous downloads', 'Gleichzeitige Downloads'));
  await expect(parallel).toHaveValue('3');
  await expect(parallel.locator('option:checked')).toHaveText('3');
  await parallel.selectOption('7');
  await expect.poll(async () => (await api(page, 'GET', '/settings')).parallel).toBe(7);
  await page.reload();
  await expect(parallel).toHaveValue('7');

  for (const path of ['/downloads', '/history', '/settings/general', '/settings/updates']) {
    await page.goto(path);
    await expect(page.locator('select').first()).toBeAttached();
    expect(await emptySelects(page), path).toEqual([]);
  }
  const dialog = page.getByRole('dialog');
  await page.goto('/settings/presets');
  await page.getByRole('button', { name: say(page, 'New preset', 'Neue Vorgabe') }).click();
  for (const kind of ['video', 'audio', 'images']) {
    await dialog.locator('select').first().selectOption(kind);
    expect(await emptySelects(page), kind).toEqual([]);
  }
  await page.goto(`/share?url=https://clips.example/${unique('options')}`);
  await pick(page, 'video');
  await page.getByRole('button', { name: say(page, 'New folder', 'Neuer Ordner') }).click();
  await expect(page.locator('select')).toHaveCount(1);
  expect(await emptySelects(page), 'share').toEqual([]);
});

test('the name in the sidebar leads to the inbox', async ({ page }) => {
  await page.goto('/settings/folders');
  const home = page.getByRole('link', { name: 'Media Inbox' });
  // Phones have no room for it beside the three entries.
  if (page.viewportSize()!.width < 700) return expect(home).toBeHidden();
  await home.click();
  await expect(page).toHaveURL('/');
  await expect(page.getByRole('heading', { name: 'Inbox' })).toBeVisible();
});
