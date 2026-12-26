# Chrome Web Store listing (unlisted)

Ready-to-paste material for publishing the Chrome extension as an **unlisted**
Chrome Web Store item. Unlisted means it is not searchable in the store, but
anyone with the item link can install it and receives automatic updates.

**Status:** version `1.0.9` is approved and published as an unlisted item
(2026-12-26); version `1.0.10` was submitted for review the same day. Install
link: <https://chromewebstore.google.com/detail/media-inbox/obieaaagnpapccafhnjbifdlenpgcdpk>
(item ID `obieaaagnpapccafhnjbifdlenpgcdpk`).

## Before you start

- Sign in at <https://chrome.google.com/webstore/devconsole> with the Google
  account that already owns the 2012/2014 developer account.
- The dashboard will show whether that account is already a registered Chrome
  Web Store developer (legacy accounts may not be asked for the $5 fee again).
  Complete any pending email/2FA verification.
- Upload the **store package**, not the unpacked archive:
  `media-inbox-chrome-store.zip` (its root contains `manifest.json`). This file
  is attached to every GitHub release; `media-inbox-chrome.zip` keeps the
  `chrome/` folder and is only for "Load unpacked".

## Item details

- **Name:** Media Inbox
- **Summary (max 132 chars):** Send pages to your Media Inbox server and watch the queue.
- **Category:** Productivity
- **Language:** English
- **Homepage URL:** https://github.com/nofuturekid/media-inbox
- **Support URL:** https://github.com/nofuturekid/media-inbox/issues
- **Privacy policy URL:** https://github.com/nofuturekid/media-inbox/blob/main/PRIVACY.md

### Detailed description

```
Media Inbox is a companion extension for your own self-hosted Media Inbox server.

Send the page you are viewing to your Media Inbox server without leaving the tab. The popup shows a page preview, the server connection status and the live queue/history summary.

Features:
- Send single pages or overview/list pages to your Media Inbox server
- Ask in picker (default): open the Media Inbox picker with preset, subfolder and destination controls before downloading
- Or choose a preset explicitly and queue single videos/galleries directly; list pages still open in the picker
- Optional API token for servers with authentication enabled
- Live queue summary and a one-click Dashboard link

The extension talks only to the server URL you configure. It has no analytics, tracking or developer telemetry. All source code is available at https://github.com/nofuturekid/media-inbox.
```

### Graphics

- Store icon (128x128): `browser_extension/chrome/icons/icon128.png`
- Screenshots (1280x800, RGB PNG, upload at least one; both ready):
  - `store/screenshots/main.png`
  - `store/screenshots/config.png`

## Privacy practices

- **Single purpose description:** Send the URL of the page in the active tab to
  a user-configured self-hosted Media Inbox server, optionally queue it with a
  selected preset, and display the server's queue status.
- **Permission justifications:**
  - `activeTab`: Read the URL of the current tab when the user opens the popup
    so it can be shown in the page preview and sent to the configured Media
    Inbox server.
  - `storage`: Store the user's server URL, optional API token, last selected
    preset/subfolder and cached site metadata locally in the browser.
  - `tabs`: Read the active tab's URL for the preview and open a new tab for
    the Media Inbox dashboard or picker.
  - Optional host permissions (`http://*/*`, `https://*/*`): Requested at
    runtime only for the exact origin of the Media Inbox server URL the user
    enters, which can be any local, LAN or custom HTTPS address. The extension
    cannot access any other site.
- **Remote code:** No, all extension code is bundled in the package.
- **Data usage disclosures:** Select the categories that match the policy:
  - Authentication information (the optional API token stored locally and sent
    only to the configured server)
  - Web history (the active tab URL when the user clicks Send; sent only to the
    configured server)
  Do not claim advertising, sale of data or third-party sharing; certify the
  limited-use compliance. Link the privacy policy above.
- **Privacy policy:** `PRIVACY.md` in the repository (link above).

## Visibility and publishing

1. In the Developer Dashboard choose **New item**, upload
   `media-inbox-chrome-store.zip`, fill in the listing and privacy tabs above.
2. Set **Distribution → Visibility** to **Unlisted** (not Public, not Private).
3. Save draft and submit for review. Unlisted items are still reviewed by
   Google; review can take hours to several days.
4. After approval, use the unlisted install link
   <https://chromewebstore.google.com/detail/media-inbox/obieaaagnpapccafhnjbifdlenpgcdpk>.
   Remove any old unpacked "Media Inbox" extension (the store item has its own
   extension ID) and enter **Server URL** + **API token** once again in the
   store-installed extension.

## Future updates (CI/CD)

`.github/workflows/chrome-store.yml` uploads and publishes a release package to
the Chrome Web Store API v2 (publisher `24aa8fbc-e62b-457a-ad7d-84759f4201a6`,
item `obieaaagnpapccafhnjbifdlenpgcdpk`) on every published GitHub release, or
manually via `workflow_dispatch` with a tag.

One-time setup:

1. In Google Cloud Console enable the **Chrome Web Store API**, configure the
   OAuth consent screen as **External / Production** (Testing refresh tokens
   expire after 7 days), and create an OAuth client of type **Desktop app**.
2. Create a refresh token with the Chrome Web Store scope:

   ```bash
   CHROME_CLIENT_ID=... CHROME_CLIENT_SECRET=... \
     python3 scripts/get_chrome_store_token.py
   ```

   Open the printed URL, approve access, and copy the printed refresh token.
3. Add GitHub repository secrets `CHROME_CLIENT_ID`, `CHROME_CLIENT_SECRET` and
   `CHROME_REFRESH_TOKEN` (`gh secret set ... -R nofuturekid/media-inbox`).

Then bump `browser_extension/chrome/manifest.json` (and Firefox mirror plus
`media_inbox/__init__.py`), tag `vX.Y.Z` and publish the GitHub release. The
workflow checks that the manifest version matches the tag, builds
`media-inbox-chrome-store.zip`, uploads it and calls `publish`. Google still
reviews each version; installed Chrome copies update automatically.

If a review is still pending, cancel it in the dashboard (⋮ → **Cancel
review**) before creating the next release, otherwise the upload may be
rejected. The store listing fields (description, screenshots, visibility) stay
manual in the dashboard.
