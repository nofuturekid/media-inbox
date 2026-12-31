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
  folder: 'M3 6h7l2 2h9v11H3z',
  plus: 'M12 5v14M5 12h14',
  back: 'M15 6l-6 6 6 6',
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

/** From this number on, folders can be searched, as in the app. */
const MANY = 12;

/** The rules of the app: every word counts, but not case and accents; a minus excludes. */
const plain = (text) => text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();
const matches = (text, search) =>
  plain(search)
    .split(/\s+/)
    .filter((word) => word && word !== '-')
    .every((word) =>
      word.startsWith('-') ? !plain(text).includes(word.slice(1)) : plain(text).includes(word),
    );

/** The folders that are searched for, with everything they lie in. */
function findFolders(folders, search) {
  const found = new Set();
  // Backwards, because every folder comes after the one it lies in.
  for (const { id, parent, name, full_path } of folders.toReversed()) {
    if (found.has(id) || matches(`${name} ${full_path}`, search)) found.add(id).add(parent);
  }
  return found;
}

/** The server names a preset in English only, until somebody types a name for it. */
function presetName(kind, { name, auto, options }) {
  if (!auto) return name;
  const { height, container, format, bitrate } = options;
  if (kind === 'video') {
    const quality = height === 'best' ? T('best') : `${height}p`;
    return container === 'mp4' ? quality : `${quality} (${container.toUpperCase()})`;
  }
  if (format === 'best') return T('asDelivered');
  if (bitrate !== 'best') return name;
  return name.replace(/\(.*\)$/, `(${T('variable')})`);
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
  show(h('p', {}, message), button(T('openServer'), home, { className: 'main' }, 'inbox'));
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
  /** The page of the server offers everything, also entries of lists and new folders. */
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
  /** Something was sent, so a late answer must not bring the question back. */
  let sent = false;
  const run = async (work) => {
    sent = true;
    for (const element of main.querySelectorAll('button, input')) element.disabled = true;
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
  let note = null;
  /** The answer of the first step; `null` while it is asked. */
  let pick = null;
  /** A folder that somebody chose; else the suggestion of the server is used. */
  let folder = null;
  /** What folders are searched for. */
  let search = '';
  /** `null` leaves what the server remembers for this site as it is. */
  let always = null;
  /** Every type that was offered once, so that none moves under the pointer. */
  let columns = [];

  const offer = (kind) => details.offers.find((entry) => entry.kind === kind);
  const site = () => details.name || host(details.url);
  /** The site knows best; until it has answered, the page itself has to do. */
  const shown = () => ({
    title: details.title || link.title || host(details.url),
    thumbnail: details.thumbnail || link.thumbnail,
  });

  /** Takes over an answer of the server without undoing what somebody has chosen. */
  function take(answer) {
    details = answer;
    for (const entry of details.offers) {
      for (const preset of entry.presets) preset.name = presetName(entry.kind, preset);
      const column = columns.find(({ kind }) => kind === entry.kind);
      if (column) Object.assign(column, entry);
      else columns.push({ ...entry });
    }
    const now = pick && offer(pick.kind);
    const preset = now?.presets.find(({ id }) => id === pick.preset);
    pick = preset ? { kind: pick.kind, preset: preset.id, name: preset.name } : null;
    if (!details.folders.some(({ id }) => id === folder)) folder = null;
  }

  const load = () =>
    run(async () => {
      const { url, known } = details;
      const { title, thumbnail } = shown();
      await post('/jobs', {
        url,
        title,
        thumbnail,
        kind: pick.kind,
        preset: pick.preset,
        folder: folder ?? offer(pick.kind).folder,
        // A ticked box says "always", also if it was ticked from the start.
        always: always ?? (details.always || null),
        again: known.length > 0,
      });
      done(T('started'));
    });

  function draw() {
    const controls = () => [...main.querySelectorAll('button, input')];
    const focused = controls().indexOf(document.activeElement);
    const scrolled = main.querySelector('.choices')?.scrollTop;
    render();
    const list = main.querySelector('.choices');
    if (list && scrolled !== undefined) list.scrollTop = scrolled;
    controls()[focused]?.focus({ preventScroll: true });
  }

  /** The first step: what to load. */
  function what() {
    const column = ({ kind, presets, preset }) => {
      const gone = !offer(kind);
      const big = presets.find(({ id }) => id === preset) ?? presets[0];
      const choose = ({ id, name }, properties, ...content) =>
        h(
          'button',
          {
            type: 'button',
            disabled: gone,
            onclick: () => {
              pick = { kind, preset: id, name };
              // A folder chosen before for another type cannot be used for this one.
              if (details.folders.find((entry) => entry.id === folder)?.kind !== kind)
                folder = null;
              draw();
              const chosen = main.querySelector('[aria-pressed="true"]');
              chosen?.scrollIntoView({ block: 'nearest' });
              chosen?.focus();
            },
            ...properties,
          },
          ...content,
        );
      return h(
        'section',
        { ariaLabel: T(kind) },
        choose(big, { className: 'first' }, icon(kind), T(kind), h('small', {}, big.name)),
        ...presets.filter((entry) => entry !== big).map((entry) => choose(entry, {}, entry.name)),
        gone && h('small', { className: 'muted' }, T(`notOffered_${kind}`)),
      );
    };
    return [h('div', { className: 'what' }, ...columns.map(column)), later()];
  }

  /** Hides what is not searched for. Nothing is drawn again, so the field keeps its cursor. */
  function filter() {
    const found = findFolders(
      details.folders.filter(({ kind }) => kind === pick.kind),
      search,
    );
    for (const group of main.querySelectorAll('.folders section')) {
      const rows = [...group.querySelectorAll('.dir')];
      for (const row of rows) row.hidden = !found.has(Number(row.value));
      group.hidden = rows.every((row) => row.hidden);
    }
    main.querySelector('.nothing').hidden = found.size > 0;
  }

  const searchField = () =>
    h('input', {
      type: 'search',
      className: 'find',
      value: search,
      placeholder: T('searchFolders'),
      ariaLabel: T('searchFolders'),
      oninput: (event) => {
        search = event.target.value;
        filter();
        main.querySelector('.folders').scrollIntoView({ block: 'start' });
      },
      onkeydown: (event) => {
        // The first press only clears the field; it must not close the popup.
        if (event.key !== 'Escape' || !search) return;
        event.preventDefault();
        event.target.value = search = '';
        filter();
      },
    });

  /** The second step: where it goes. The first part scrolls, the second one stays in sight. */
  function where() {
    const { kind, name } = pick;
    const suggested = offer(kind);
    const to = folder ?? suggested.folder;
    const folders = details.folders.filter((entry) => entry.kind === kind);
    const why = { tag: T('fits'), last: T('lastUsed', site()), recent: T('lastFolder') }[
      suggested.reason
    ];
    const row = (entry) =>
      h(
        'button',
        {
          type: 'button',
          className: 'dir',
          value: entry.id,
          style: `--depth: ${entry.depth}`,
          ariaPressed: String(entry.id === to),
          onclick: () => {
            folder = entry.id;
            draw();
          },
        },
        icon('folder'),
        h(
          'span',
          {},
          h('span', {}, entry.name),
          entry.id === suggested.folder && why && h('small', { className: 'tag' }, why),
        ),
      );
    const group = (shared, heading) => {
      const own = folders.filter((entry) => entry.shared === shared);
      return own.length > 0 && h('section', {}, h('h2', {}, T(heading)), ...own.map(row));
    };
    const target = folders.find(({ id }) => id === to);
    const back = () => {
      pick = null;
      search = '';
      draw();
      main.querySelector('.first:enabled')?.focus();
    };
    const choices = [
      button(T('change', T(kind), name), back, { className: 'crumb' }, 'back'),
      folders.length >= MANY && searchField(),
      h(
        'div',
        { className: 'folders' },
        group(false, 'myFolders'),
        group(true, 'sharedFolders'),
        h('p', { className: 'muted nothing', hidden: true }, T('nothingFound')),
      ),
      // The key of the extension may not create one, but the page of the server can.
      button(T('newFolder'), elsewhere, {}, 'plus'),
    ];
    const foot = [
      h(
        'div',
        { className: 'target' },
        icon('folder'),
        h(
          'div',
          {},
          h('span', { className: 'muted' }, T('goesTo')),
          h('b', {}, target ? `${target.full_path}/` : ''),
        ),
      ),
      h(
        'button',
        { type: 'button', className: 'main go', onclick: load },
        icon(kind),
        T(`load_${kind}`),
        h('small', {}, name),
      ),
      h(
        'label',
        { className: 'check' },
        h('input', {
          type: 'checkbox',
          checked: always ?? details.always,
          onchange: (event) => (always = event.target.checked),
        }),
        T('always', site()),
      ),
    ];
    return [choices, foot];
  }

  function render() {
    const { title, thumbnail } = shown();
    if (details.entries.length) {
      const count = T('entries', details.entries.length + (details.pages > 1 ? '+' : ''));
      show(
        item(title, `${site()} · ${count}`, thumbnail, details.kinds[0]),
        button(T('choose'), elsewhere, { className: 'main' }),
        later(),
      );
      return;
    }
    const known = details.known.map((kind) => T(kind)).join(', ');
    const heading = pick ? T(pick.kind === 'images' ? 'whereThey' : 'whereIt') : T('what');
    const about = [
      item(
        title,
        details.reading ? `${site()} · ${T('reading')}` : site(),
        thumbnail,
        pick?.kind ?? details.kinds[0],
      ),
      known && h('p', { className: 'warn' }, T('known', known)),
      note && h('p', { className: 'bad' }, note),
    ];
    if (!pick) return show(h('h1', {}, heading), ...about, ...what());
    const [choices, foot] = where();
    show(h('h1', {}, heading), h('div', { className: 'choices' }, ...about, ...choices), ...foot);
    filter();
  }

  /** The choice is already there; title, picture and the rest follow. */
  async function complete() {
    const { url } = details;
    post('/preview', { url })
      .then(({ title, thumbnail }) => {
        if (!details.reading || !title || sent) return;
        details = { ...details, title, thumbnail };
        draw();
      })
      // The full reading tells more, also about errors.
      .catch(() => {});
    try {
      const answer = await post('/inspect', { url });
      if (!sent) take({ ...answer, title: answer.title || details.title });
    } catch (error) {
      details.reading = false;
      note = error.message;
    }
    if (!sent) draw();
  }

  await run(async () => {
    const answer = await post('/share', link);
    // Before version 3.0, a site that is turned off kept the link.
    if (answer.action === 'inbox') return done(T('kept'));
    if (answer.action === 'started')
      return done(`${T('started')}: ${answer.job.title || link.title}`);
    // Older servers know no folders. Their page asks in the way that fits them.
    if (!answer.offers) {
      show(
        item(
          answer.title || link.title || host(link.url),
          answer.name || host(link.url),
          answer.thumbnail || link.thumbnail,
        ),
        h('p', { className: 'muted' }, T('oldServer')),
        button(T('onServer'), elsewhere, { className: 'main' }),
        later(),
      );
      return;
    }
    sent = false;
    take(answer);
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
