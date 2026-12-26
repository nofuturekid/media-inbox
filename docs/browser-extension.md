# Browser extension & bookmarklets

## Browser extension

The optional extension exists for Chrome/Chromium and Firefox.

### Install and update

**Chrome/Chromium:** install the extension from the unlisted Chrome Web Store
listing: <https://chromewebstore.google.com/detail/media-inbox/obieaaagnpapccafhnjbifdlenpgcdpk>. Chrome checks the store for updates automatically;
the extension manifest version follows the Media Inbox release.

**Firefox and unpacked development builds:** release archives are attached to
every GitHub release:

- `media-inbox-chrome.zip`
- `media-inbox-firefox.zip`

The helper script downloads the latest archive and unpacks it into a stable
folder (`~/.local/share/media-inbox-extension/<browser>`):

```bash
python3 scripts/update_extension.py chrome
# or: python3 scripts/update_extension.py firefox --tag v1.0.11
```

First install for unpacked/development builds:
- Chrome/Brave: `chrome://extensions` → Developer mode → **Load unpacked** →
  `~/.local/share/media-inbox-extension/chrome` (development fallback; the
  Chrome Web Store install is preferred)
- Firefox: `about:debugging#/runtime/this-firefox` → **Load Temporary Add-on** →
  `~/.local/share/media-inbox-extension/firefox/manifest.json` (temporary;
  permanent Firefox installs need signing through AMO)

Later updates for unpacked builds: run the script again, then click **Reload**
in `chrome://extensions` (or reload the temporary add-on in Firefox). Without
the script, download the zip from the release page, replace the folder contents
and reload the same way. Loading unpacked directly from a repository checkout
(`browser_extension/chrome/` or `browser_extension/firefox/`) also works:
`git pull` and reload.

Most server-side changes need no extension update: site patterns (`/api/sites`),
presets, server defaults and the queue API are loaded from the server at
runtime. A new extension build is only needed when `popup.html`, `popup.js`,
`popup.css` or the manifest change; the extension manifest version matches the
Media Inbox release tag (currently `1.0.11`).

Open the popup's configuration dialog (gear icon) and set:

- **Server URL** – e.g. `https://media-inbox.kroll-home.de` (or
  `http://127.0.0.1:8787` for local development)
- **Preset** – defaults to **Ask in picker** (no preset): the extension then
  opens the Media Inbox picker for the page, where preset, subfolder and
  destination are chosen before downloading. Choosing a preset in the popup
  downloads single items directly and opens the picker for overview pages.
- **API token (optional)** – required when authentication is enabled on the
  server; copy it from Settings → Authentication. Sent as
  `Authorization: Bearer ...` on all API requests. On `401` the popup shows
  `Authentication required (check API token).`

The popup follows the current tab, shows a page preview, remembers the server
URL, API token, last selected preset and subfolder, shows preset destination
details and the live queue summary. A single **Send to Media Inbox** action
queues single videos/galleries directly when a preset is selected and opens the
Media Inbox picker otherwise (or for overview/list pages). For picker pages the
selected preset and subfolder are passed in the URL (`?url=...&preset=...&subfolder=...`)
and shown in the picker controls, where they can still be changed before
clicking **Download selected**. The optional subfolder field clears after a
successful send or picker handoff so the next page starts without it. Site
patterns are fetched from `/api/sites` (with a local cache fallback) and
presets are filtered by the page's preset group.

## Bookmarklets

The web page offers one bookmarklet per preset (e.g. Video, Audio, Gallery).
Drag the ones you want to the bookmarks bar.

The bookmarklet dialog offers two variants per preset plus an **Ask in picker**
bookmarklet without a preset:

- **Tab** – opens a new tab (`target="_blank" rel="noopener"`)
- **Window** – opens a 560×700 popup via `window.open`

Preset bookmarklets send the current page URL with that preset (single items
download directly, overviews open the picker with the preset preselected). The
Ask bookmarklet opens the picker without a preset. Without authentication they
work indefinitely; with authentication enabled they use the long-lived sliding
session cookie, and an expired session redirects through OIDC login while
keeping the original URL/preset via `next`.
