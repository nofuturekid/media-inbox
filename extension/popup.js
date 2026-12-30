// Sends a page or link to the server and asks what the server cannot know.

import { ask, describe } from './page.js';

const T = (name, ...values) => chrome.i18n.getMessage(name, values.map(String));
const version = chrome.runtime.getManifest().version;
const main = document.querySelector('main');
const footer = document.querySelector('footer');
const icons = {
  video: 'M3 5h18v14H3zM10 9l5 3-5 3z',
  audio: 'M9 18V5l11-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0M20 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  images: 'M3 4h18v16H3zM3 16l5-5 5 5 3-3 5 5M15 8h.01',
  inbox: 'M3 13h5l2 3h4l2-3h5M3 13l3-8h12l3 8v6H3z',
  ok: 'M5 13l4 4L19 7',
};

const saved = await chrome.storage.local.get();
/** Offered again when the connection has to be renewed. */
let lastServer = saved.server ?? '';
let server = saved.connected ? saved.server : '';
let key = saved.key ?? '';

// Building blocks

/** Create an element. Texts are never read as HTML. */
function h(tag, properties = {}, ...children) {
  const element = Object.assign(document.createElement(tag), properties);
  element.append(...children.filter((child) => child != null && child !== false));
  return element;
}

function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', icons[name]);
  svg.append(path);
  return svg;
}

const button = (label, onclick, properties = {}, symbol = null) =>
  h('button', { type: 'button', onclick, ...properties }, symbol && icon(symbol), label);

const show = (...children) =>
  main.replaceChildren(...children.filter((child) => child != null && child !== false));

const host = (url) => new URL(url).host;

function item(title, note, thumbnail, kind = 'video') {
  const picture = h('div', { className: 'picture' }, icon(kind));
  if (thumbnail) {
    const image = h('img', {
      alt: '',
      referrerPolicy: 'no-referrer',
      src: thumbnail,
    });
    image.onload = () => picture.replaceChildren(image);
  }
  const texts = h('div', {}, h('b', {}, title), h('small', { className: 'muted' }, note));
  return h('div', { className: 'item' }, picture, texts);
}

async function openTab(path) {
  await chrome.tabs.create({ url: server + path });
  window.close();
}

function showFooter(...extra) {
  footer.replaceChildren(
    h('span', {}, T('version', version)),
    ...extra,
    server ? button(host(server), () => openTab('/'), { title: server }) : '',
  );
}

// The server

class Unauthorized extends Error {}

/** The most common messages of the server in the language of the browser. */
function translate(message, fallback) {
  if (typeof message !== 'string') return fallback;
  const reason = message.match(/^The link cannot be read: (.*)$/s)?.[1];
  if (!reason) return message;
  return reason.startsWith('The site blocks automatic access.')
    ? T('blocked')
    : T('unreadable', reason);
}

async function post(path, body, to = server) {
  let answer;
  try {
    answer = await fetch(`${to}/api${path}`, {
      method: 'POST',
      credentials: 'omit',
      // A click beside the popup closes it, but the request still arrives.
      keepalive: true,
      headers: {
        'Content-Type': 'application/json',
        ...(key && { Authorization: `Bearer ${key}` }),
      },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error(T('unreachable'));
  }
  const data = await answer.json().catch(() => ({}));
  if (answer.status === 401) throw new Unauthorized();
  if (!answer.ok) throw new Error(translate(data.detail, answer.statusText));
  return data;
}

// Connecting

/** Runs in a tab of the server, where the user is signed in. */
async function requestCode() {
  const me = await fetch('/api/me');
  if (!me.ok) return { problem: 'signIn' };
  if ((await me.json()).login === 'off') return { code: '' };
  const answer = await fetch('/api/pairings', { method: 'POST' });
  return answer.ok ? { code: (await answer.json()).code } : { problem: 'signIn' };
}

async function connect(tab) {
  const address = new URL(tab.url).origin;
  try {
    const { code, problem = 'unreachable' } = await ask(tab.id, requestCode);
    if (code === undefined) throw new Error(T(problem));
    key = '';
    if (code) {
      const { platform = '' } = navigator.userAgentData ?? {};
      const name = `Chrome extension${platform && ` (${platform})`}`;
      ({ key } = await post('/pair', { code, name, kind: 'key', scope: 'add' }, address));
    } else await post('/match', { url: 'https://example.com/' }, address);
    server = address;
    await chrome.storage.local.set({ server, key, connected: true });
    showConnected(T('connected'), tab);
  } catch (error) {
    showConnect(tab, true, error.message);
  }
}

function showConnect(tab, isServer, message = '') {
  showFooter();
  const note = message && h('p', { className: 'bad', role: 'alert' }, message);
  if (isServer) {
    show(
      h('h1', {}, T('connectTitle')),
      note,
      h('p', { className: 'muted' }, T('connectHere')),
      button(
        T('connect'),
        (event) => {
          event.target.disabled = true;
          void connect(tab);
        },
        { className: 'main' },
      ),
    );
    return;
  }
  const field = h('input', {
    inputMode: 'url',
    value: lastServer,
    placeholder: 'http://server:8787',
  });
  const form = h(
    'form',
    {
      onsubmit: async (event) => {
        event.preventDefault();
        const text = field.value.trim();
        try {
          // Browsers would turn spaces into something that looks like an address.
          if (!text || /\s/.test(text)) throw new Error('address');
          const url = new URL(/^https?:\/\//i.test(text) ? text : `http://${text}`);
          await chrome.tabs.create({ url: url.origin });
          window.close();
        } catch {
          showConnect(tab, false, T('invalid'));
        }
      },
    },
    h('label', {}, T('address'), field),
    h('button', { className: 'main' }, T('open')),
  );
  show(
    h('h1', {}, T('connectTitle')),
    note,
    h('p', { className: 'muted' }, T('connectText')),
    form,
  );
}

async function disconnect() {
  server = key = '';
  await chrome.storage.local.set({ key, connected: false });
  void start();
}

/** Leads to the start page: in the tab of the server if that is open, else in a new one. */
function showConnected(message, serverTab = null) {
  const home = async () => {
    if (!serverTab) return openTab('/');
    await chrome.tabs.update(serverTab.id, { url: `${server}/` });
    window.close();
  };
  // Rarely needed, so it is small and away from everything that is clicked often.
  showFooter(button(T('disconnect'), disconnect));
  show(
    h('p', {}, message),
    button(T('openServer'), home, { className: 'main' }, 'inbox'),
  );
}

// Sending

function done(message) {
  show(
    h('div', { className: 'item' }, icon('ok'), h('b', {}, message)),
    button(T('downloads'), () => openTab('/downloads')),
  );
  setTimeout(() => window.close(), 2500);
}

async function send(tab, link) {
  /** The page of the server offers everything, also entries of lists and new categories. */
  const elsewhere = () => {
    const { url, title } = link;
    const query = new URLSearchParams({ url, title, extension: version });
    // Unlike a tab made by `chrome.tabs`, this one may always close itself, even after a
    // sign-in, and then the page it was opened from is in front again.
    window.open(`${server}/share?${query}`);
    window.close();
  };
  const failed = async (error) => {
    if (error instanceof Unauthorized) {
      lastServer = server;
      server = key = '';
      await chrome.storage.local.set({ key, connected: false });
      showConnect(tab, false, T('removed'));
      return;
    }
    show(
      item(link.title || host(link.url), host(link.url), link.thumbnail),
      h('p', { className: 'bad', role: 'alert' }, error.message),
      button(T('retry'), () => send(tab, link)),
      later(),
    );
  };
  const run = async (work) => {
    for (const element of main.querySelectorAll('button, input, select')) element.disabled = true;
    try {
      await work();
    } catch (error) {
      await failed(error);
    }
  };
  const later = () =>
    button(
      T('later'),
      () =>
        run(async () => {
          await post('/inbox', { url: link.url, title: link.title });
          done(T('kept'));
        }),
      {},
      'inbox',
    );

  show(item(link.title || host(link.url), T('reading'), link.thumbnail));
  showFooter();

  let details;
  let category;
  let always = false;
  let note = null;
  /** Preset and subfolder are only shown when somebody asks for them. */
  let more = false;
  let chosen = null;
  let subfolder = '';

  const load = (kind, preset = null) =>
    run(async () => {
      const { url, known } = details;
      const again = known.length > 0;
      const { title, thumbnail } = shown();
      await post('/jobs', {
        url,
        title,
        thumbnail,
        kind,
        preset,
        category,
        // An empty field leaves the folder to the preset.
        subfolder: subfolder.trim() || null,
        always: always && !preset,
        again,
      });
      done(T('started'));
    });

  /** The site knows best; until it has answered, the page itself has to do. */
  const shown = () => ({
    title: details.title || link.title || host(details.url),
    thumbnail: details.thumbnail || link.thumbnail,
  });

  function draw() {
    const controls = () => [...main.querySelectorAll('button, input, select')];
    const before = document.activeElement;
    const focused = controls().indexOf(before);
    render();
    const after = controls()[focused];
    after?.focus();
    // Whoever is typing goes on at the same place.
    if (after?.type === 'text' && before.type === 'text')
      after.setSelectionRange(before.selectionStart, before.selectionEnd);
  }

  function options() {
    const { kinds, presets } = details;
    const preset = presets.find(({ id }) => id === chosen);
    const standard = kinds.length === 1 && presets.find((entry) => entry.default);
    const label = ({ name, kind }) => (kinds.length > 1 ? `${name} (${T(kind)})` : name);
    const select = h(
      'select',
      {
        onchange: () => {
          chosen = Number(select.value) || null;
          draw();
        },
      },
      h('option', { value: '' }, T('myDefault')),
      ...presets.map((entry) => h('option', { value: entry.id }, label(entry))),
    );
    select.value = chosen ?? '';
    const folder = h('input', {
      type: 'text',
      value: subfolder,
      placeholder: (preset || standard)?.subfolder || T('optional'),
      oninput: () => (subfolder = folder.value),
    });
    return h(
      'div',
      { className: 'more' },
      h('label', {}, T('preset'), select),
      h('label', {}, T('subfolder'), folder),
    );
  }

  function showMore() {
    // Servers before version 2.3 do not tell their presets, but their page offers them.
    if (!details.presets) return elsewhere();
    more = true;
    draw();
    main.querySelector('select').focus();
  }

  function render() {
    const { title, thumbnail } = shown();
    const site = details.name || host(details.url);
    if (details.entries.length) {
      const count = T('entries', details.entries.length + (details.pages > 1 ? '+' : ''));
      show(
        item(title, `${site} · ${count}`, thumbnail, details.kinds[0]),
        button(T('choose'), elsewhere, { className: 'main' }),
        later(),
      );
      return;
    }
    const known = details.known.map((kind) => T(kind)).join(', ');
    const chip = (id, name) =>
      button(
        name,
        () => {
          category = id;
          draw();
        },
        { ariaPressed: String(category === id) },
      );
    const { categories, kinds, quick_presets: quick } = details;
    // The full reading may offer other kinds than expected.
    const preset = details.presets?.find(({ id }) => id === chosen);
    if (!preset) chosen = null;
    show(
      item(title, details.reading ? `${site} · ${T('reading')}` : site, thumbnail, kinds[0]),
      known && h('p', { className: 'warn' }, T('known', known)),
      note && h('p', { className: 'bad' }, note),
      (more || categories.length > 0) && h('b', {}, T('category')),
      (more || categories.length > 0) &&
        h(
          'div',
          { className: 'chips' },
          ...categories.map(({ id, name }) => chip(id, name)),
          chip(null, T('noCategory')),
          // The key of the extension may not create one, but the page of the server can.
          more && button(T('newCategory'), elsewhere),
        ),
      more && options(),
      h(
        'div',
        { className: 'kinds' },
        // A preset already says what to download, so only one way to start is left.
        ...(preset
          ? [
              button(
                T(`load_${preset.kind}`),
                () => load(preset.kind, preset.id),
                { className: 'main' },
                preset.kind,
              ),
            ]
          : kinds.map((kind) => {
              const className = kind === details.suggested_kind ? 'main' : '';
              return button(T(kind), () => load(kind), { className }, kind);
            })),
      ),
      // A site only remembers the kind, so "always" would lose the preset.
      ...(preset ? [] : quick).map(({ id, name, kind }) =>
        button(name, () => load(kind, id), { disabled: always }, kind),
      ),
      kinds.length > 1 &&
        h(
          'label',
          { className: 'check' },
          h('input', {
            type: 'checkbox',
            checked: always && !preset,
            disabled: Boolean(preset),
            onchange: (event) => {
              always = event.target.checked;
              draw();
            },
          }),
          T('always', site),
        ),
      h('div', { className: 'row' }, later(), !more && button(T('more'), showMore)),
    );
  }

  /** The choice is already there; title, picture and the rest follow. */
  async function complete() {
    const before = details.suggested_category;
    const url = details.url;
    post('/preview', { url })
      .then(({ title, thumbnail }) => {
        if (!details.reading || !title || busy()) return;
        details = { ...details, title, thumbnail };
        draw();
      })
      // The full reading tells more, also about errors.
      .catch(() => {});
    try {
      const answer = await post('/inspect', { url });
      if (category === before) category = answer.suggested_category;
      details = { ...answer, title: answer.title || details.title };
    } catch (error) {
      details.reading = false;
      note = error.message;
    }
    if (!busy()) draw();
  }
  /** Something was chosen, so a late answer must not bring the question back. */
  const busy = () => !main.querySelector('.kinds button:enabled');

  await run(async () => {
    const answer = await post('/share', link);
    if (answer.action === 'started')
      return done(`${T('started')}: ${answer.job.title || link.title}`);
    if (answer.action === 'inbox') return done(T('siteOff', answer.name));
    details = answer;
    category = answer.suggested_category;
    always = answer.always;
    draw();
    if (answer.reading) void complete();
  });
}

async function start() {
  const { link: waiting } = await chrome.storage.session.get('link');
  await chrome.storage.session.remove('link');
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const link = waiting ?? (await describe(tab));
  const isWeb = /^https?:/.test(link.url);
  if (isWeb && link.isServer) {
    // On the server itself, the click is about the connection.
    if (new URL(link.url).origin === server) showConnected(T('connected'), tab);
    else showConnect(tab, true);
  } else if (!server) showConnect(tab, false);
  else if (isWeb) await send(tab, link);
  else showConnected(T('noPage'));
}

await start();
