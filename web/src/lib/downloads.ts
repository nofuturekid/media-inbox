/** Rows for the lists of downloads. A playlist becomes one row with children. */

import type { ListRow } from '../components/DataList.svelte';
import type { Group, Job, Kind } from './api';

export interface DownloadRow extends ListRow {
  children?: DownloadRow[];
  title: string;
  url: string;
  kind: Kind;
  thumbnail: string;
  site_name: string;
  user_id: number;
  folder: string;
  /** The job of a single row. */
  job?: Job;
  /** The summary of a playlist. */
  group?: Group;
}

export const jobRow = (job: Job): DownloadRow => ({
  id: `j${job.id}`,
  title: job.title || job.url,
  url: job.url,
  kind: job.kind,
  thumbnail: job.thumbnail,
  site_name: job.site_name,
  user_id: job.user_id,
  folder: job.folder,
  job,
});

export function groupRow(group: Group, jobs: Job[]): DownloadRow {
  const first = jobs[0];
  return {
    id: `g${group.id}`,
    title: group.title,
    url: group.url,
    kind: first?.kind ?? 'video',
    thumbnail: first?.thumbnail ?? '',
    site_name: first?.site_name ?? '',
    user_id: group.user_id,
    folder: first?.folder ?? '',
    group,
    children: jobs.map(jobRow),
  };
}

/** Put the jobs of each group together, at the place of its first job. */
export function groupRows(jobs: Job[], groups: Group[]): DownloadRow[] {
  const members = Map.groupBy(jobs, (job) => job.group_id);
  const seen = new Set<number>();
  return jobs.flatMap((job) => {
    const group = groups.find((group) => group.id === job.group_id);
    if (!group) return [jobRow(job)];
    if (seen.has(group.id)) return [];
    seen.add(group.id);
    return [groupRow(group, members.get(group.id) ?? [])];
  });
}

/** The jobs behind some rows. */
export const jobsOf = (rows: DownloadRow[]): Job[] =>
  rows.flatMap((row) => (row.children ? jobsOf(row.children) : row.job ? [row.job] : []));
