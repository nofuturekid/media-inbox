import { expect, test, type Locator, type Page } from '@playwright/test';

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

test('closing the question keeps the link in the inbox', async ({ page }) => {
  const name = unique('later');
  await paste(page, `https://clips.example/${name}`);
  await expect(page.getByRole('dialog').getByText(title(name))).toBeVisible();
  await page.keyboard.press('Escape');
  const row = page.locator('tr', { hasText: title(name) });
  await expect(row).toBeVisible();
  await row.getByRole('button', { name: say(page, 'Choose', 'Auswählen') }).click();
  await page
    .getByRole('dialog')
    .getByRole('button', { name: /^Video/ })
    .click();
  await expect(row).toBeHidden();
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
  await dialog
    .getByRole('button', { name: say(page, 'None', 'Keine'), exact: true })
    .first()
    .click();
  for (const part of ['Part 2', 'Part 12', 'Part 20']) {
    await dialog.getByLabel(part, { exact: true }).check();
  }
  await dialog.getByRole('button', { name: /^Video/ }).click();
  await page.goto('/downloads');
  await expect(page.locator('tbody tr')).toHaveCount(1);
  await page
    .getByRole('button', { name: new RegExp(title(name)) })
    .first()
    .click();
  expect(await order(page)).toEqual([title(name), 'Part 2', 'Part 12', 'Part 20']);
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
  await page.getByRole('button', { name: say(page, 'New preset', 'Neues Preset') }).click();
  const dialog = page.getByRole('dialog');
  const name = unique('Small');
  await dialog.getByLabel('Name').fill(name);
  await dialog.getByLabel(say(page, 'Quality', 'Qualität')).selectOption('480');
  await dialog.getByRole('button', { name: say(page, 'Save', 'Speichern') }).click();
  await expect(page.locator('tr', { hasText: name })).toContainText('480p, MP4');
  await choose(page, name, 'Delete', 'Löschen');
  await expect(page.locator('tr', { hasText: name })).toBeHidden();

  // A bitrate is only offered for formats that have one.
  await page.getByRole('button', { name: say(page, 'New preset', 'Neues Preset') }).click();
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
  await expect(page.getByRole('heading', { name: 'For me' })).toBeVisible();
  await page.getByLabel('Language').selectOption('de');
  await expect(page.getByRole('heading', { name: 'Für mich' })).toBeVisible();
  await page.getByLabel('Sprache').selectOption('auto');
});

test('sharing from another app opens the same question', async ({ page }) => {
  const name = unique('shared');
  await page.goto(`/share?text=${encodeURIComponent(`Look: https://clips.example/${name}`)}`);
  await expect(page.getByText(title(name))).toBeVisible();
  await page.getByRole('button', { name: /^Video/ }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText(title(name));
});

test('sign-in, a phone connected by code, and turning it off again', async ({ page, browser }) => {
  await page.goto('/settings/general');
  await page.getByLabel(say(page, 'Sign-in', 'Login')).selectOption('password');
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel(say(page, 'Username', 'Benutzername')).fill('admin');
  await fillPassword(dialog, 'correct horse');
  await dialog.getByRole('button', { name: say(page, 'Turn on', 'einschalten') }).click();
  await expect(dialog).toBeHidden();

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

  const device = unique('Phone');
  const context = await browser.newContext({ locale: 'en-US' });
  const phone = await context.newPage();
  await phone.goto('/');
  await expect(phone.getByRole('button', { name: 'Sign in' })).toBeVisible();
  await phone.goto(url);
  await phone.getByLabel('Device name').fill(device);
  await phone.getByRole('button', { name: 'Connect' }).click();
  await expect(phone.getByRole('heading', { name: 'Inbox' })).toBeVisible();

  await dialog.getByRole('button', { name: say(page, 'Done', 'Fertig') }).click();
  await choose(page, device, 'Lock', 'Sperren');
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

  await page.goto('/settings/general');
  await page.getByLabel(say(page, 'Sign-in', 'Login')).selectOption('off');
  await expect(page.getByLabel(say(page, 'Sign-in', 'Login'))).toHaveValue('off');
});

test('signing in with an external provider', async ({ page, browser }) => {
  await page.goto('/settings/general');
  await page.getByLabel(say(page, 'Sign-in', 'Login')).selectOption('password');
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel(say(page, 'Username', 'Benutzername')).fill('admin');
  await fillPassword(dialog, 'correct horse');
  await dialog.getByRole('button', { name: say(page, 'Turn on', 'einschalten') }).click();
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

  await page.getByRole('button', { name: say(page, 'Link', 'Verknüpfen'), exact: true }).click();
  await expect(page.getByText(say(page, 'Linked to your', 'Mit Deinem Konto'))).toBeVisible();
  await expect(page.locator('.toast')).toContainText(say(page, 'is linked', 'ist verknüpft'));

  // Groups of the provider decide who is an administrator; the user list says so.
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
  await page.goto('/settings/general');

  // Now the phone gets in, and what was shared is still there.
  await phone.getByRole('link', { name: 'Sign in with Authentik' }).click();
  await expect(phone.getByText('Holiday')).toBeVisible();
  expect(new URL(phone.url()).pathname + new URL(phone.url()).search).toBe(shared);
  await context.close();

  await page.getByRole('button', { name: say(page, 'Unlink', 'Verknüpfung lösen') }).click();
  await expect(page.getByText(say(page, 'Link it to', 'Verknüpfen, um'))).toBeVisible();
  await page.getByRole('button', { name: say(page, 'Change', 'Ändern'), exact: true }).click();
  await dialog.getByRole('button', { name: say(page, 'Turn off', 'Ausschalten') }).click();
  await expect(dialog).toBeHidden();
  await page.getByLabel(say(page, 'Sign-in', 'Login')).selectOption('off');
  await expect(page.getByLabel(say(page, 'Sign-in', 'Login'))).toHaveValue('off');
});

test('no page is wider than the screen', async ({ page }) => {
  await addList(page, unique('a-list-with-a-rather-long-name-that-needs-space'), 2);
  const settings = ['general', 'presets', 'categories', 'sites', 'devices', 'updates'];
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
  await page.getByRole('button', { name: say(page, 'New preset', 'Neues Preset') }).click();
  for (const kind of ['video', 'audio', 'images']) {
    await dialog.locator('select').first().selectOption(kind);
    expect(await emptySelects(page), kind).toEqual([]);
  }
  await page.goto(`/share?url=https://clips.example/${unique('options')}`);
  await page.getByRole('button', { name: say(page, 'More …', 'Mehr …') }).click();
  expect(await emptySelects(page), 'share').toEqual([]);
});
