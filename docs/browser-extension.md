# Browser extension & bookmarklets

## Browser extension

The optional extension exists for Chrome/Chromium and Firefox.

### Install and update

Release archives are attached to every GitHub release:

- `media-inbox-chrome.zip` – extract, then `chrome://extensions` → Developer
  mode → **Load unpacked** → the extracted `chrome/` folder. To update, replace
  the folder contents and click the **Reload** icon in `chrome://extensions`.
- `media-inbox-firefox.zip` – extract, then
  `about:debugging#/runtime/this-firefox` → **Load Temporary Add-on** →
  `firefox/manifest.json`. Temporary add-ons are removed when Firefox closes
  (permanent installs need signing through AMO); reload the temporary add-on
  after replacing the files.

Alternatively load directly from a local checkout of the repository
(`browser_extension/chrome/` or `browser_extension/firefox/`). Update the
checkout with `git pull`, then reload the extension in the browser.

Most server-side changes need no extension update: site patterns (`/api/sites`),
presets, server defaults and the queue API are loaded from the server at
runtime. A new extension build is only needed when `popup.html`, `popup.js`,
`popup.css` or the manifest change; the extension manifest version matches the
Media Inbox release tag (currently `1.0.6`).

Open the popup's configuration dialog (gear icon) and set:

- **Server URL** – e.g. `https://media-inbox.kroll-home.de` (or
  `http://127.0.0.1:8787` for local development)
- **API token (optional)** – required when authentication is enabled on the
  server; copy it from Settings → Authentication. Sent as
  `Authorization: Bearer ...` on all API requests. On `401` the popup shows
  `Authentication required (check API token).`

The popup follows the current tab, shows a page preview, remembers the server
URL, API token, last selected preset and subfolder, shows preset destination
details and the live queue summary. A single **Send to Media Inbox** action
queues single videos/galleries directly and opens overview/list pages in the
Media Inbox picker. For picker pages the selected preset and subfolder are
passed in the URL (`?url=...&preset=...&subfolder=...`) and shown in the picker
controls, where they can still be changed before clicking **Download
selected**. Site patterns are fetched from `/api/sites` (with a local cache
fallback), presets are filtered by the page's preset group, and server defaults
from `default_presets` are used when available. Bookmarks remain available on
the web page.

## Bookmarklets

The web page offers one bookmarklet per preset (e.g. Video, Audio, Gallery).
Drag the ones you want to the bookmarks bar.

The bookmarklet dialog offers two variants per preset:

- **Tab** – opens a new tab (`target="_blank" rel="noopener"`)
- **Window** – opens a 560×700 popup via `window.open`

Both send the current page URL to Media Inbox with the preset selected and
preserve the destination on redirects. Without authentication they work
indefinitely; with authentication enabled they use the long-lived sliding
session cookie, and an expired session redirects through OIDC login while
keeping the original URL/preset via `next`.
