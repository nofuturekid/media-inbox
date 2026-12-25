# Browser extension & bookmarklets

## Browser extension

The optional extension exists for Chrome/Chromium and Firefox:

- Chrome/Brave: `chrome://extensions` → Developer mode → **Load unpacked** →
  `browser_extension/chrome/`
- Firefox: `about:debugging#/runtime/this-firefox` → **Load Temporary Add-on**
  → `browser_extension/firefox/manifest.json` (or package it as a zip/AMO add-on)

Open the popup's configuration dialog (gear icon) and set:

- **Server URL** – e.g. `http://127.0.0.1:8787` or your HTTPS URL
- **API token (optional)** – required when authentication is enabled on the
  server; sent as `Authorization: Bearer ...` on all API requests. On `401` the
  popup shows `Authentication required (check API token).`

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
