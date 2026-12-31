/** Shared state: who is using the app, the live queue, and what is open. */

import {
  api,
  ApiError,
  type Folder,
  type Group,
  type InboxEntry,
  type Job,
  type Me,
  type Pasted,
  type Preset,
  type Settings,
  type User,
} from './api';
import { deviceName } from './device';
import { fromServer, setLanguage, T } from './i18n.svelte';
import { overlay } from './overlay.svelte';

export interface Toast {
  text: string;
  action?: string;
  run?: () => void;
}

const ACTIVE = ['queued', 'running', 'finishing', 'paused'];

class App {
  me = $state<Me | null>(null);
  signedOut = $state(false);
  online = $state(true);
  path = $state(location.pathname);
  toast = $state<Toast | null>(null);
  /** The group whose failed downloads the history shows when it opens. */
  failedOf: number | null = null;

  users = $state<User[]>([]);
  settings = $state<Settings | null>(null);
  folders = $state<Folder[]>([]);
  presets = $state<Preset[]>([]);
  presetOptions = $state<Record<string, Record<string, string[]>>>({});
  /** Options that need certain values of another one: kind, option, [other, values]. */
  onlyFor = $state<Record<string, Record<string, [string, string[]]>>>({});

  inbox = $state<InboxEntry[]>([]);
  jobs = $state<Job[]>([]);
  groups = $state<Group[]>([]);
  /** Goes up whenever something in the history may have changed. */
  historyVersion = $state(0);
  /** The total speed of the last seconds. */
  speeds = $state<number[]>(Array(30).fill(0));

  /** What came out of a sign-in at an external provider; shown once. */
  signInResult = $state('');

  private toastTimer = 0;
  private reloadTimer = 0;
  private events: EventSource | null = null;

  get several(): boolean {
    return this.users.length > 1;
  }

  /** Whether somebody else has this username. The server decides; this only warns early. */
  isTaken(username: string, ownId?: number): boolean {
    const same = (name: string) => name.trim().normalize('NFKC').toLowerCase();
    return this.users.some((user) => user.id !== ownId && same(user.username) === same(username));
  }

  /** Without sign-in there is only one person. */
  get single(): boolean {
    return this.me?.login === 'off';
  }

  get isAdmin(): boolean {
    return this.me?.user.is_admin ?? false;
  }

  /** Take the result of an external sign-in out of the address. */
  readSignInResult(): void {
    const url = new URL(location.href);
    this.signInResult = url.searchParams.get('signin') ?? '';
    if (!this.signInResult) return;
    // Only this one value is removed; what was shared has to stay as it is.
    const rest = url.search.replace(/([?&])signin=[^&]*$/, '');
    history.replaceState(null, '', url.pathname + rest + url.hash);
  }

  // Navigation

  go(path: string): void {
    if (path !== location.pathname) history.pushState(null, '', path);
    this.path = path;
  }

  // Messages

  say(text: string, action?: string, run?: () => void): void {
    clearTimeout(this.toastTimer);
    this.toast = { text, action, run };
    this.toastTimer = window.setTimeout(() => (this.toast = null), 6000);
  }

  fail(error: unknown): void {
    if (error instanceof ApiError && (error.status === 401 || error.confirm)) return;
    this.say(fromServer(error instanceof Error ? error.message : String(error)));
  }

  /** Run something and show its error, if there is one. */
  async try(work: () => Promise<unknown>, success?: string): Promise<boolean> {
    try {
      await work();
      if (success) this.say(success);
      return true;
    } catch (error) {
      this.fail(error);
      return false;
    }
  }

  async copy(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      // Without https the clipboard is only available this way.
      const field = document.createElement('textarea');
      field.value = text;
      (document.querySelector('dialog[open]') ?? document.body).append(field);
      field.select();
      document.execCommand('copy');
      field.remove();
    }
    this.say(T.copied);
  }

  // Loading

  async start(): Promise<void> {
    try {
      this.setMe(await api<Me>('GET', '/me'));
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) this.signedOut = true;
      else {
        this.online = false;
        window.setTimeout(() => void this.start(), 3000);
      }
      return;
    }
    this.online = true;
    this.signedOut = false;
    if (this.signInResult) this.say(T.signInResult[this.signInResult] ?? '');
    this.signInResult = '';
    // Connect first, so that no change falls between loading and listening.
    await this.listen();
    await this.try(async () => {
      await Promise.all([this.reloadAccount(), this.loadInbox(), this.loadQueue()]);
    });
    void this.nameDevice();
  }

  /** Some ways to sign in leave a device without a name of its own. */
  private async nameDevice(): Promise<void> {
    const device = this.me?.device;
    if (device?.name !== 'Browser') return;
    const name = await deviceName();
    await api('PATCH', `/devices/${device.id}`, { name }).catch(() => {});
  }

  setMe(me: Me): void {
    this.me = me;
    setLanguage(me.user.language);
    if (me.user.theme === 'auto') delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = me.user.theme;
  }

  /** Names or rights were changed elsewhere, for example by an administrator. */
  private async reloadAccount(): Promise<void> {
    this.setMe(await api<Me>('GET', '/me'));
    await this.loadLibrary();
  }

  async changeMe(changes: Partial<User>): Promise<void> {
    const user = await api<User>('PATCH', '/me', changes);
    if (this.me) this.setMe({ ...this.me, user });
  }

  async loadLibrary(): Promise<void> {
    const [users, settings, folders, presets] = await Promise.all([
      api<User[]>('GET', '/users'),
      api<Settings>('GET', '/settings'),
      api<Folder[]>('GET', '/folders'),
      api<{ presets: Preset[]; options: App['presetOptions']; only_for: App['onlyFor'] }>(
        'GET',
        '/presets',
      ),
    ]);
    this.users = users;
    this.settings = settings;
    this.folders = folders;
    this.presets = presets.presets;
    this.presetOptions = presets.options;
    this.onlyFor = presets.only_for;
  }

  async loadFolders(): Promise<void> {
    this.folders = await api<Folder[]>('GET', '/folders');
  }

  /** Put links into the inbox and decide on them together. Returns those that did not work. */
  async decideTogether(urls: string[]): Promise<Pasted['rejected']> {
    const ids: number[] = [];
    const rejected: Pasted['rejected'] = [];
    // The server takes 200 at once.
    for (let start = 0; start < urls.length; start += 200) {
      const body = { urls: urls.slice(start, start + 200) };
      const answer = await api<Pasted>('POST', '/inbox/many', body);
      ids.push(...answer.ids);
      rejected.push(...answer.rejected);
    }
    await this.loadInbox();
    if (ids.length) overlay.many = ids;
    return rejected;
  }

  async loadInbox(): Promise<void> {
    this.inbox = await api<InboxEntry[]>('GET', '/inbox');
  }

  async loadQueue(): Promise<void> {
    [this.jobs, this.groups] = await Promise.all([
      api<Job[]>('GET', '/jobs'),
      api<Group[]>('GET', '/groups'),
    ]);
    this.historyVersion++;
  }

  // Live updates

  /** Resolves when changes are reported, or after a second, so that the lists show anyway. */
  private listen(): Promise<void> {
    this.events?.close();
    const events = new EventSource('/api/events');
    this.events = events;
    let waiting = true;
    let done = () => {};
    const ready = new Promise<void>((resolve) => {
      done = () => {
        waiting = false;
        resolve();
      };
    });
    window.setTimeout(done, 1000);
    events.onmessage = (message) => {
      const event = JSON.parse(message.data);
      if (event.type === 'ready') {
        this.online = true;
        if (waiting) done();
        else {
          // After an interruption, something may have been missed.
          void this.reload(['queue', 'inbox']);
          void this.try(() => this.reloadAccount());
        }
      } else if (event.type === 'job') this.updateJob(event.job);
      else if (event.type === 'account') void this.try(() => this.reloadAccount());
      else if (event.type === 'inbox') void this.reload(['inbox']);
      else void this.reload(['queue']);
    };
    events.onerror = () => {
      this.online = false;
      if (events.readyState !== EventSource.CLOSED) return;
      // The browser gave up, for example because this device was signed out.
      window.setTimeout(() => this.events === events && void this.start(), 3000);
    };
    return ready;
  }

  stop(): void {
    this.events?.close();
    this.events = null;
    this.me = null;
    this.signedOut = true;
  }

  private updateJob(job: Job): void {
    const index = this.jobs.findIndex((known) => known.id === job.id);
    if (!ACTIVE.includes(job.status)) {
      if (index >= 0) this.jobs.splice(index, 1);
      void this.reload(['groups']);
    } else if (index < 0 || this.jobs[index]?.position !== job.position) {
      void this.reload(['queue']);
    } else this.jobs[index] = job;
  }

  private wanted = new Set<string>();

  /** Several events in a row cause only one request. */
  private async reload(what: ('queue' | 'inbox' | 'groups')[]): Promise<void> {
    what.forEach((name) => this.wanted.add(name));
    if (this.reloadTimer) return;
    this.reloadTimer = window.setTimeout(async () => {
      this.reloadTimer = 0;
      const wanted = this.wanted;
      this.wanted = new Set();
      try {
        if (wanted.has('inbox')) await this.loadInbox();
        if (wanted.has('queue')) await this.loadQueue();
        else if (wanted.has('groups')) {
          this.groups = await api<Group[]>('GET', '/groups');
          this.historyVersion++;
        }
      } catch {
        // The event stream notices the lost connection and loads everything again.
      }
    }, 250);
  }

  measure(): void {
    const total = this.jobs.reduce((sum, job) => sum + job.speed, 0);
    this.speeds = [...this.speeds.slice(1), total];
  }
}

export const app = new App();
export const kinds = ['video', 'audio', 'images'] as const;
export const userName = (id: number) =>
  id === app.me?.user.id ? T.me : (app.users.find((user) => user.id === id)?.name ?? '?');
