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
  folder: string;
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
  kind: Kind;
  category_id: number | null;
  folder: string;
  subfolder: string;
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
  site: string;
  kinds: Kind[];
  overview: boolean;
  read: boolean;
  error: string;
  thumbnail: string;
  created_at: number;
}

export interface Category {
  id: number;
  name: string;
  folder: string;
  sites: string[];
  tags: string[];
  shared: boolean;
}

export interface Preset {
  id: number;
  name: string;
  kind: Kind;
  options: Record<string, string>;
  subfolder: string;
  quick: boolean;
  shared: boolean;
  default: boolean;
}

export interface Site {
  id: string;
  name: string;
  urls: string[];
  kinds: Kind[];
  package: string;
  folder: string;
  enabled: boolean;
  nfo: boolean;
  detailed_names: boolean;
}

export interface Always {
  key: string;
  name: string;
  kind: Kind;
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
  entries: Entry[];
  pages: number;
  suggested_kind: Kind;
  /** Title, picture and the rest are not known yet. */
  reading: boolean;
  always: boolean;
  categories: Category[];
  suggested_category: number | null;
}

export type ShareAnswer =
  | ({ action: 'ask' | 'choose' } & Details)
  | { action: 'started'; job: Job; always: boolean }
  | { action: 'inbox'; name: string };

export interface Settings {
  parallel: number;
  conversions: number;
  visibility: 'all' | 'own';
  history_days: number;
  folder_video: string;
  folder_audio: string;
  folder_images: string;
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
  sites: string[];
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
  site_id: string;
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
