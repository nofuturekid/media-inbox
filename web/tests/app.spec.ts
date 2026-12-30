import { devices, expect, test, type Locator, type Page } from '@playwright/test';

/** Every test runs on a wide screen in English and on a phone in German. */
const say = (page: Page, english: string, german: string) =>
  page.viewportSize()!.width > 700 ? english : german;

const api = (page: Page, method: string, path: string, data?: unknown) =>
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
  await page.request.delete('/api/sites/always/demo/clips');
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
  await dialog.getByText(say(page, 'Always do this for Clips', 'Bei Clips immer so')).click();
  await dialog.getByRole('button', { name: /^Audio/ }).click();
  await expect(dialog).toBeHidden();
  await page.goto('/history');
  await expect(page.locator('tr', { hasText: title(name) })).toContainText(
    say(page, 'Done', 'Fertig'),
  );
  // The next link starts without a question, and that can be changed.
  const second = unique('slow');
  await paste(page, `https://clips.example/${second}`);
  await page.getByRole('button', { name: say(page, 'Change', 'Ändern'), exact: true }).click();
  await dialog.getByRole('button', { name: /^Video/ }).click();
  await page.goto('/downloads');
  await expect(page.locator('tr', { hasText: title(second) })).toContainText('Video');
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

test('a marked preset has a button of its own', async ({ page }) => {
  const name = unique('Car');
  const body = { name, kind: 'audio', options: { format: 'mp3' }, subfolder: 'Car', quick: false };
  await api(page, 'POST', '/presets', body);
  await page.goto('/settings/presets');
  await choose(page, name, 'Edit', 'Bearbeiten');
  const dialog = page.getByRole('dialog');
  await dialog.getByText(say(page, 'Show as a button', 'als eigenen Knopf')).click();
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(page.locator('tr', { hasText: name })).toContainText(
    say(page, 'own button', 'eigener Knopf'),
  );

  const link = unique('fast');
  await paste(page, `clips.example/${link}`);
  const button = dialog.getByRole('button', { name });
  await expect(button).toBeEnabled();
  // A site only remembers the kind, so the preset would be lost next time.
  const always = dialog.getByText(say(page, 'Always do this for Clips', 'Bei Clips immer so'));
  await always.click();
  await expect(button).toBeDisabled();
  await always.click();
  await button.click();
  await expect(dialog).toBeHidden();
  const jobs = async () =>
    (await api(page, 'GET', '/jobs?view=history')).filter((job: { url: string }) =>
      job.url.includes(link),
    );
  await expect.poll(async () => (await jobs()).length).toBe(1);
  expect((await jobs())[0]).toMatchObject({ kind: 'audio', folder: 'music/Car' });

  await page.goto('/settings/presets');
  await choose(page, name, 'Delete', 'Löschen');
  await expect(page.locator('tr', { hasText: name })).toBeHidden();
});

test('a chosen preset leaves one way to start', async ({ page }) => {
  const name = unique('Car');
  const preset = { name, kind: 'audio', options: { format: 'mp3' }, subfolder: 'Car', quick: true };
  const { id } = await api(page, 'POST', '/presets', preset);
  const link = unique('fast');
  await paste(page, `clips.example/${link}`);
  const dialog = page.getByRole('dialog');
  const always = dialog.getByLabel(say(page, 'Always do this for Clips', 'Bei Clips immer so'));
  await always.check();
  await dialog.getByRole('button', { name: say(page, 'More …', 'Mehr …') }).click();
  const select = dialog.getByLabel(say(page, 'Preset', 'Vorgabe'));
  await expect(select).toBeFocused();
  await select.selectOption(name);
  await expect(dialog.locator('.kinds button')).toHaveCount(1);
  await expect(dialog.locator('.quick')).toBeHidden();
  // A site only remembers the kind, so the preset would be lost next time.
  await expect(always).toBeDisabled();
  await expect(always).not.toBeChecked();

  // Without a preset, everything is offered again.
  await select.selectOption({ index: 0 });
  await expect(dialog.locator('.kinds button')).toHaveCount(2);
  await expect(always).toBeChecked();

  await select.selectOption(name);
  await dialog.getByRole('button', { name: say(page, 'Download audio', 'Audio laden') }).click();
  await expect(dialog).toBeHidden();
  const jobs = async () =>
    (await api(page, 'GET', '/jobs?view=history')).filter((job: { url: string }) =>
      job.url.includes(link),
    );
  await expect.poll(async () => (await jobs()).length).toBe(1);
  expect((await jobs())[0]).toMatchObject({ kind: 'audio', folder: 'music/Car' });
  expect(JSON.stringify(await api(page, 'GET', '/sites'))).not.toContain('"always":[{');
  await page.request.delete(`/api/presets/${id}`);
});

test('a link can wait in the inbox', async ({ page }) => {
  const name = unique('later');
  await paste(page, `https://clips.example/${name}`);
  const later = say(page, 'Decide later', 'Später entscheiden');
  await page.getByRole('dialog').getByRole('button', { name: later }).click();
  const row = page.locator('tr', { hasText: title(name) });
  await expect(row).toBeVisible();
  await row.getByRole('button', { name: say(page, 'Choose', 'Auswählen') }).click();
  await page
    .getByRole('dialog')
    .getByRole('button', { name: /^Video/ })
    .click();
  await expect(row).toBeHidden();
});

test('several links in the inbox are decided on together', async ({ page }) => {
  const [first, second] = [unique('fast'), unique('fast')];
  const tune = unique('fast');
  const list = unique('list');
  const name = unique('Car');
  const category = unique('Techno');
  const preset = { name, kind: 'audio', options: { format: 'mp3' }, subfolder: 'Car' };
  const { id } = await api(page, 'POST', '/presets', preset);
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
    .getByRole('button', { name: say(page, 'Download', 'Laden') })
    .click();

  const dialog = page.getByRole('dialog');
  // The list has a choice of its own, and not every link has a video.
  await expect(dialog).toContainText(say(page, '1 item stays', '1 Eintrag bleibt'));
  await expect(dialog.getByRole('button', { name: /^Video/ })).toContainText('2');
  await expect(dialog.getByRole('button', { name: /^Audio/ })).toContainText('3');

  await dialog.getByRole('button', { name: say(page, 'New', 'Neu'), exact: true }).click();
  await dialog.getByLabel(say(page, 'Category name', 'Name der Kategorie')).fill(category);
  await page.keyboard.press('Enter');
  await expect(dialog.getByRole('button', { name: category })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await dialog.getByRole('button', { name: say(page, 'More …', 'Mehr …') }).click();
  await dialog.getByLabel(say(page, 'Preset', 'Vorgabe')).selectOption(name);
  await expect(dialog.locator('.kinds button')).toHaveCount(1);
  await dialog.getByRole('button', { name: say(page, 'Download audio', 'Audio laden') }).click();
  await expect(dialog).toBeHidden();

  await expect(page.locator('tbody tr')).toHaveCount(1);
  await expect(page.locator('tbody tr')).toContainText(title(list));
  const jobs = async () =>
    (await api(page, 'GET', '/jobs?view=history')).filter((job: { url: string }) =>
      [first, second, tune].some((link) => job.url.endsWith(link)),
    );
  await expect.poll(async () => (await jobs()).length, { timeout: 20_000 }).toBe(3);
  for (const job of await jobs()) {
    expect(job).toMatchObject({ kind: 'audio', folder: `music/${category}/Car` });
  }
  await page.request.delete(`/api/presets/${id}`);
  // Every category that stays takes up space in the dialogs of the other tests.
  for (const known of await api(page, 'GET', '/categories')) {
    if (known.name === category) await page.request.delete(`/api/categories/${known.id}`);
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
  await dialog.getByRole('button', { name: /^Video/ }).click();
  await page.goto('/downloads');
  await expect(page.locator('tbody tr')).toHaveCount(1);
  await page
    .getByRole('button', { name: new RegExp(title(name)) })
    .first()
    .click();
  expect(await order(page)).toEqual([title(name), 'Part 2', 'Part 12', 'Part 20']);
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
  await dialog.getByRole('button', { name: /^Video/ }).click({ timeout: 1000 });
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
  await dialog.getByRole('button', { name: /^Audio/ }).click();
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
  const category = unique('category');
  await addList(page, name, 3, 'fast');
  await page.goto('/history');
  const row = page.locator('tr.grp', { hasText: title(name) });
  await expect(row).toContainText(say(page, '3 of 3 done', '3 von 3 fertig'), { timeout: 20_000 });
  await row
    .getByRole('button', { name: new RegExp(title(name)) })
    .first()
    .click();
  await expect(page.locator('tr.subr')).toHaveCount(3);

  await choose(page, title(name), 'Change category', 'Kategorie ändern');
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: say(page, 'New', 'Neu'), exact: true }).click();
  await dialog.getByLabel(say(page, 'Category name', 'Name der Kategorie')).fill(category);
  await page.keyboard.press('Enter');
  await expect(dialog.getByRole('button', { name: category })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await dialog.getByRole('button', { name: say(page, 'Change', 'Ändern') }).click();
  await expect(row).toContainText(category);

  await page.getByLabel(say(page, 'Search', 'Suchen')).fill('nothing like this');
  await expect(page.getByText(say(page, 'Nothing found', 'Nichts gefunden'))).toBeVisible();
  await page.getByLabel(say(page, 'Search', 'Suchen')).fill('');

  await choose(page, title(name), 'Delete …', 'Löschen …');
  await expect(dialog).toContainText('3');
  await dialog.getByText(say(page, 'Entry and files', 'Eintrag und Dateien')).click();
  await dialog.getByRole('button', { name: say(page, 'Delete files', 'Dateien löschen') }).click();
  await expect(row).toBeHidden();
});

test('presets, sites and language can be changed', async ({ page }) => {
  await page.goto('/settings/presets');
  await page.getByRole('button', { name: say(page, 'New preset', 'Neue Vorgabe') }).click();
  const dialog = page.getByRole('dialog');
  const name = unique('Small');
  // With several fields, a touch screen would hide them behind its keyboard.
  const touch = page.viewportSize()!.width < 700;
  if (touch) await expect(dialog.getByLabel('Name')).not.toBeFocused();
  else await expect(dialog.getByLabel('Name')).toBeFocused();
  await dialog.getByLabel('Name').fill(name);
  await dialog.getByLabel(say(page, 'Quality', 'Qualität')).selectOption('480');
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(page.locator('tr', { hasText: name })).toContainText('480p, MP4');
  await choose(page, name, 'Delete', 'Löschen');
  await expect(page.locator('tr', { hasText: name })).toBeHidden();

  // A bitrate is only offered for formats that have one.
  await page.getByRole('button', { name: say(page, 'New preset', 'Neue Vorgabe') }).click();
  const car = unique('Car');
  await dialog.getByLabel('Name').fill(car);
  await dialog.locator('select').first().selectOption('audio');
  await dialog.getByLabel('Bitrate').selectOption('320');
  await dialog.getByLabel('Format').selectOption('flac');
  await expect(dialog.getByLabel('Bitrate')).toBeHidden();
  await dialog.getByLabel('Format').selectOption('mp3');
  await expect(dialog.getByLabel('Bitrate')).toHaveValue('320');
  await dialog.getByLabel(say(page, 'Subfolder', 'Unterordner')).fill('Car');
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(page.locator('tr', { hasText: car })).toContainText('320 kbit/s');
  await expect(page.locator('tr', { hasText: car })).toContainText('· Car');
  await choose(page, car, 'Edit', 'Bearbeiten');
  await dialog.getByLabel('Format').selectOption('flac');
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(page.locator('tr', { hasText: car })).toContainText('FLAC');
  await choose(page, car, 'Delete', 'Löschen');

  await page.goto('/settings/sites');
  await choose(page, 'Photos', 'Customize', 'Anpassen');
  await dialog.getByLabel(say(page, 'Folder', 'Ordner')).fill('../outside');
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(dialog.getByRole('alert')).toBeVisible();
  await page.keyboard.press('Escape');

  await page.goto('/settings/general');
  await page.getByLabel(say(page, 'Language', 'Sprache')).selectOption('en');
  await expect(page.getByRole('heading', { name: 'General' })).toBeVisible();
  await page.getByLabel('Language').selectOption('de');
  await expect(page.getByRole('heading', { name: 'Allgemein' })).toBeVisible();
  await page.getByLabel('Sprache').selectOption('auto');
});

test('sharing from another app opens the same question', async ({ page }) => {
  const name = unique('shared');
  await page.goto(`/share?text=${encodeURIComponent(`Look: https://clips.example/${name}`)}`);
  await expect(page.getByText(title(name))).toBeVisible();
  await page.getByRole('button', { name: /^Video/ }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText(title(name));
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

test('settings without sign-in are one plain list', async ({ page }) => {
  expect(await settingsMenu(page)).toEqual([
    page.viewportSize()!.width > 700
      ? ['General', 'Presets', 'Categories', 'Sites', 'Sign-in', 'Updates and packages']
      : ['Allgemein', 'Vorgaben', 'Kategorien', 'Seiten', 'Anmeldung', 'Updates und Pakete'],
  ]);
  const everyone = page.getByText(say(page, 'Applies to all users.', 'Gilt für alle Benutzer.'));
  await page.goto('/settings/general');
  await expect(page.getByLabel(say(page, 'Language', 'Sprache'))).toBeVisible();
  await expect(
    page.getByLabel(say(page, 'Simultaneous downloads', 'Gleichzeitige Downloads')),
  ).toBeVisible();
  await expect(everyone).toBeHidden();
  await page.goto('/settings/presets');
  await expect(
    page.getByRole('heading', { name: say(page, 'All presets', 'Alle Vorgaben') }),
  ).toBeVisible();
  await expect(page.getByText(say(page, 'Only for me', 'Nur für mich'))).toBeHidden();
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
    ? ['My account', 'Profile', 'Appearance', 'Presets', 'Categories', 'My devices']
    : ['Mein Konto', 'Profil', 'Darstellung', 'Vorgaben', 'Kategorien', 'Meine Geräte'];
  const administration = desktop
    ? ['Administration', 'General', 'Sign-in', 'Users', 'Sites', 'Updates and packages']
    : ['Verwaltung', 'Allgemein', 'Anmeldung', 'Benutzer', 'Seiten', 'Updates und Pakete'];
  expect(await settingsMenu(page)).toEqual([mine, administration]);

  // Every page says whom it concerns.
  const everyone = page.getByText(say(page, 'Applies to all users.', 'Gilt für alle Benutzer.'));
  for (const name of ['general', 'sign-in', 'users', 'sites', 'updates']) {
    await page.goto(`/settings/${name}`);
    await expect(everyone, name).toBeVisible();
  }
  for (const name of ['profile', 'appearance', 'presets', 'categories', 'devices']) {
    await page.goto(`/settings/${name}`);
    await expect(page.locator('.pane h1')).toBeVisible();
    await expect(everyone, name).toBeHidden();
  }

  // Presets and categories for everyone have their own section and button.
  const shared = page.getByRole('region', { name: say(page, 'For everyone', 'Für alle') });
  const own = page.getByRole('region', { name: say(page, 'Only for me', 'Nur für mich') });
  const dialog = page.getByRole('dialog');
  const names = { preset: unique('Shared'), category: unique('Together') };
  for (const [path, name] of [
    ['presets', names.preset],
    ['categories', names.category],
  ] as const) {
    await page.goto(`/settings/${path}`);
    await shared
      .getByRole('button', { name: say(page, 'Add for everyone', 'Für alle anlegen') })
      .click();
    await dialog.getByLabel('Name').fill(name);
    await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
    await expect(shared.locator('tr', { hasText: name })).toBeVisible();
    await expect(own.locator('tr', { hasText: name })).toBeHidden();
  }

  const username = unique('kim');
  await api(page, 'POST', '/users', { username, password: 'battery staple' });
  const context = await browser.newContext({
    locale: desktop ? 'en-US' : 'de-DE',
    viewport: page.viewportSize(),
  });
  const kim = await context.newPage();
  await context.request.post('/api/login', { data: { username, password: 'battery staple' } });
  expect(await settingsMenu(kim)).toEqual([mine]);
  for (const name of ['general', 'sign-in', 'users', 'sites', 'updates']) {
    await kim.goto(`/settings/${name}`);
    await expect(kim.locator('.pane h1'), name).toHaveText(mine[1]!);
  }
  await kim.goto('/settings/presets');
  const theirs = kim.getByRole('region', { name: say(page, 'For everyone', 'Für alle') });
  await expect(theirs.locator('tr', { hasText: names.preset })).toBeVisible();
  await expect(theirs.getByRole('button', { name: /everyone|Für alle/ })).toBeHidden();
  await theirs
    .getByRole('button', {
      name: say(page, `Actions for ${names.preset}`, `Aktionen für ${names.preset}`),
    })
    .click();
  await expect(kim.locator('.menu')).toContainText(say(page, 'personal copy', 'Eigene Kopie'));
  await expect(kim.locator('.menu')).not.toContainText(say(page, 'Edit', 'Bearbeiten'));
  await kim.keyboard.press('Escape');

  // Their own entries stay with them.
  await kim.getByRole('button', { name: say(page, 'New preset', 'Neue Vorgabe') }).click();
  const theirDialog = kim.getByRole('dialog');
  await expect(theirDialog.getByText(say(page, 'Share with', 'Für alle freigeben'))).toBeHidden();
  const personal = unique('Personal');
  await theirDialog.getByLabel('Name').fill(personal);
  await theirDialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(
    kim
      .getByRole('region', { name: say(page, 'Only for me', 'Nur für mich') })
      .locator('tr', { hasText: personal }),
  ).toBeVisible();
  await page.goto('/settings/presets');
  await expect(shared.locator('tr', { hasText: names.preset })).toBeVisible();
  await expect(page.locator('tr', { hasText: personal })).toBeHidden();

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
  const users = kim.locator('.sub button', { hasText: administration[3] });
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
  await page.getByRole('button', { name: /^Clips: / }).click();
  await expect(page.getByRole('button', { name: /^Clips: / })).toBeHidden();
  expect((await api(page, 'GET', '/sites')).always).toEqual([]);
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

test('no page is wider than the screen', async ({ page }) => {
  await addList(page, unique('a-list-with-a-rather-long-name-that-needs-space'), 2);
  const settings = ['general', 'presets', 'categories', 'sites', 'sign-in', 'updates'];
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
  await page.getByRole('button', { name: say(page, 'More …', 'Mehr …') }).click();
  expect(await emptySelects(page), 'share').toEqual([]);
});

test('the name in the sidebar leads to the inbox', async ({ page }) => {
  await page.goto('/settings/sites');
  const home = page.getByRole('link', { name: 'Media Inbox' });
  // Phones have no room for it beside the three entries.
  if (page.viewportSize()!.width < 700) return expect(home).toBeHidden();
  await home.click();
  await expect(page).toHaveURL('/');
  await expect(page.getByRole('heading', { name: 'Inbox' })).toBeVisible();
});
