/** Types of the server API and a small client for it. */

export type Kind = 'video' | 'audio' | 'images';
export type Status = 'queued' | 'running' | 'finishing' | 'paused' | 'done' | 'failed' | 'canceled';

export interface User {
  id: number;
  /** For signing in. */
  username: string;
  /** Chosen freely; empty means the username. */
  display_name: string;
  /** What is shown. */
  name: string;
  is_admin: boolean;
  disabled: boolean;
  has_password: boolean;
  /** Groups of the provider decide about the administrator rights. Only in the list of users. */
  admin_managed?: boolean;
  language: 'auto' | 'en' | 'de';
  theme: 'auto' | 'light' | 'dark';
}

export interface Device {
  id: number;
  name: string;
  kind: 'browser' | 'key' | 'token';
  scope: 'full' | 'add';
  locked: boolean;
  phone: boolean;
  last_used_at: number | null;
  current?: boolean;
}

export interface Me {
  user: User;
  device: Device | null;
  login: 'off' | 'password';
  /** Name of the external provider, if there is one. */
  oidc: string | null;
  linked: boolean;
  version: string;
}

export interface Job {
  id: number;
  user_id: number;
  group_id: number | null;
  url: string;
  site_id: string;
  /** Name of the site of a package, or empty. */
  site_name: string;
  kind: Kind;
  /** The path below the download folder, as it was when somebody decided. */
  folder: string;
  /** The folder of the app it came from, if that still exists. */
  folder_id: number | null;
  title: string;
  thumbnail: string;
  status: Status;
  position: number;
  progress: number;
  size: number;
  speed: number;
  eta: number | null;
  /** What happens after the download itself. */
  step: '' | 'preparing' | 'waiting' | 'converting';
  /** How much of this step is done, if that is known. */
  step_progress: number | null;
  error: string;
  files: string[];
  options: Record<string, string>;
  created_at: number;
  finished_at: number | null;
}

export interface Group extends Record<Status, number> {
  id: number;
  user_id: number;
  title: string;
  url: string;
  total: number;
  progress: number;
  finished_at: number | null;
}

export interface InboxEntry {
  id: number;
  url: string;
  title: string;
  site_name: string;
  kinds: Kind[];
  /** Those that were loaded before or are in the queue. */
  known: Kind[];
  overview: boolean;
  read: boolean;
  /** Can be decided on together with others. */
  ready: boolean;
  error: string;
  thumbnail: string;
  created_at: number;
}

/** A main folder, or one inside another. What only main folders decide is filled in for all. */
export interface Folder {
  id: number;
  parent: number | null;
  /** 0 for a main folder. A list has every folder right after the one it lies in. */
  depth: number;
  name: string;
  /** The own part on the disk, below the folder it lies in. */
  path: string;
  /** Below the download folder. */
  full_path: string;
  kind: Kind;
  shared: boolean;
  /** One of the three that always exist. */
  fixed: boolean;
  tags: string[];
  nfo: boolean;
  detailed_names: boolean;
}

export interface NewFolder {
  name: string;
  /** Type, owner and switches come from it. */
  parent: number | null;
  /** Only for a main folder. */
  kind?: Kind;
  shared?: boolean;
  nfo?: boolean;
  detailed_names?: boolean;
  /** Empty or left out: made from the name. */
  path?: string;
  tags?: string[];
}

export interface FolderChange {
  name: string;
  path: string;
  tags: string[];
  /** Only for a main folder. */
  nfo?: boolean;
  detailed_names?: boolean;
}

/** A preset as it is offered in step 1. */
export interface OfferedPreset {
  id: number;
  /** Always filled. With `auto` it follows the options, so it can be shown translated. */
  name: string;
  auto: boolean;
  options: Record<string, string>;
}

/** One type a link offers, with what is preselected in both steps. */
export interface Offer {
  kind: Kind;
  /** In their own order; `preset` is the big button. */
  presets: OfferedPreset[];
  preset: number;
  folder: number;
  /** Why this folder: its tag fits, it was used last for this site, or no special reason. */
  reason: 'tag' | 'last' | 'recent' | '';
}

/** One type several links offer; the ids belong to the inbox, oldest first. */
export interface SharedOffer extends Offer {
  ids: number[];
  /** Those of them that were loaded before or are in the queue. */
  known: number[];
}

/** One decision for several links of the inbox. */
export interface Together {
  offers: SharedOffer[];
  folders: Folder[];
  /** "Always" is only possible for a single one. */
  hosts: string[];
  /** Not read yet, failed, or a list with a choice of its own. */
  left: number[];
}

/** What became of several pasted links. */
export interface Pasted {
  ids: number[];
  rejected: { url: string; reason: string }[];
}

/** A site the user is not asked about any more. */
export interface AlwaysChoice {
  host: string;
  kind: Kind;
  preset: OfferedPreset;
  folder: Folder;
}

export interface Preset {
  id: number;
  /** Always filled. With `auto` it follows the options, so it can be shown translated. */
  name: string;
  auto: boolean;
  kind: Kind;
  options: Record<string, string>;
  shared: boolean;
}

export interface Entry {
  url: string;
  title: string;
  id: string;
  thumbnail: string;
  known: Kind[];
}

/** What the server knows about a link before it is downloaded. */
export interface Details {
  url: string;
  title: string;
  thumbnail: string;
  site: string;
  name: string;
  kinds: Kind[];
  known: Kind[];
  /** Title, picture and the rest are not known yet. */
  reading: boolean;
  always: boolean;
  /** In the order of `kinds`. */
  offers: Offer[];
  folders: Folder[];
  entries: Entry[];
  pages: number;
  /** A list without a known end; `pages` then only says that there is one more. */
  open_end: boolean;
  /** The one item the link names besides its list. */
  single_url: string;
}

export type ShareAnswer =
  ({ action: 'ask' | 'choose' } & Details) | { action: 'started'; job: Job; always: true };

export interface Settings {
  parallel: number;
  conversions: number;
  visibility: 'all' | 'own';
  history_days: number;
  ytdlp_auto_update: 'off' | 'daily' | 'weekly';
  ytdlp_channel: 'stable' | 'nightly';
}

export interface YtDlp {
  version: string;
  latest: string;
  update_available: boolean;
  can_roll_back: boolean;
  updating: boolean;
  error: string;
}

export interface Package {
  id: string;
  name: string;
  version: string;
  revision: string;
  /** What it can read. */
  hosts: string[];
  error: string;
  /** Why the last look for updates failed. */
  check_error: string;
  local: boolean;
  url: string;
  enabled: boolean;
  can_roll_back: boolean;
  update_available: boolean;
}

export interface Stat {
  day: string;
  user_id: number;
  /** Empty if it is not known any more, and always for other users. */
  site_name: string;
  kind: Kind;
  downloads: number;
  failed: number;
  bytes: number;
  seconds: number;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    /** The server wants the password again before it does this. */
    readonly confirm: boolean,
  ) {
    super(message);
  }
}

/** Called before a request that needs the password; resolves to false if the user gives up. */
let askPassword: () => Promise<boolean> = async () => false;
let signedOut: () => void = () => {};

export function onAuthentication(confirm: typeof askPassword, out: typeof signedOut): void {
  askPassword = confirm;
  signedOut = out;
}

export async function api<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch('/api' + path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'The server cannot be reached.', false);
  }
  if (response.ok) return (await response.json()) as T;
  const data = await response.json().catch(() => ({}));
  const detail = typeof data.detail === 'string' ? data.detail : 'This input is not valid.';
  const error = new ApiError(response.status, detail, response.headers.has('X-Confirm'));
  if (error.confirm && (await askPassword())) return api<T>(method, path, body);
  if (error.status === 401 && path !== '/login') signedOut();
  throw error;
}
