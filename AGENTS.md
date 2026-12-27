# Working on Media Inbox

- Everything in this repository is in English: code, comments, documentation, commit messages.
- The app stays neutral. Built-in sites are only entries in `media_inbox/builtin`; anything that
  needs code belongs in a separate package. Tests and examples use `.example` hosts.
- Loaders and site modules know nothing about users, queue or target folders.
- User input never becomes free yt-dlp arguments. Options are fixed lists.
- Never edit a released database migration; add a new one.
- Keep it simple: no new dependency, workflow or setting without a clear need.
- A change that people notice gets a line under *Unreleased* in `CHANGELOG.md`.
- Before committing, run the commands in `docs/development.md`.
