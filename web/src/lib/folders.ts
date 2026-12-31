/** Folders as they are listed: own ones above the shared ones, each inside its parent. */

import type { Folder } from './api';
import { app } from './app.svelte';
import { matches } from './filter';
import { T } from './i18n.svelte';

/** A main folder and three levels below it. */
export const DEEPEST = 3;

/** From this number on, folders can be searched and folded. */
export const MANY = 12;

/** Without sign-in there is one person, so there is nothing to tell apart. */
export const sections = (
  folders: Folder[],
): { title: string; shared: boolean; folders: Folder[] }[] =>
  app.single
    ? [{ title: '', shared: true, folders }]
    : [
        { title: T.myFolders, shared: false, folders: folders.filter((one) => !one.shared) },
        { title: T.sharedFolders, shared: true, folders: folders.filter((one) => one.shared) },
      ];

/** Whether this user may change a folder, or put another one into it. */
export const mayChange = (folder: Folder) => !folder.shared || app.isAdmin;

/** Everything below a folder, however deep. */
export function inside(folder: Folder): Folder[] {
  return app.folders
    .filter((one) => one.parent === folder.id)
    .flatMap((one) => [one, ...inside(one)]);
}

/** Folders whose name or path is searched for, with everything they lie in. */
export function search(folders: Folder[], text: string): Folder[] {
  const found = new Set<number | null>();
  // Backwards, because every folder comes after the one it lies in.
  for (const folder of folders.toReversed()) {
    if (!found.has(folder.id) && !matches(`${folder.name} ${folder.full_path}`, text)) continue;
    found.add(folder.id).add(folder.parent);
  }
  return folders.filter((folder) => found.has(folder.id));
}
