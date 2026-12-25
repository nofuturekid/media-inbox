# PWA / Android

Media Inbox ships a web manifest (`/manifest.webmanifest`), a service worker
(`/sw.js`), 192/512 px icons and a `share_target` at `/share`.

## Install and share target

When served over HTTPS (for example through Traefik), open the site in Chrome
Android and choose **Add to Home screen** / install. The installed PWA
registers as a share target: sharing a URL from YouTube or another app opens
Media Inbox, where `GET /share?url=...` extracts the first URL from shared
`url`/`text`/`title` parameters and redirects to `/?url=...` for the picker or
direct queueing. If no URL is found it redirects to `/?share_error=no-url`.

When authentication is enabled, sharing while logged out redirects to
`/auth/login?next=/share?...`; after OIDC login the share target resumes and the
shared URL still reaches the picker.

The service worker caches only the app shell for fast/offline startup; API
requests always go to the network. It does not cache authenticated API
responses.

## Android alternatives

Chrome Android does not support desktop extensions. Besides the PWA share
target, **HTTP Shortcuts** or automation apps can call the API directly with
`Authorization: Bearer <api_token>` (the token from Settings → Authentication,
which does not expire until regenerated). Bookmarklets also work in mobile
browser bookmarks when logged in.
