# Media Inbox browser extension – Privacy Policy

Effective date: 2026-12-25

The Media Inbox browser extension connects to a **self-hosted Media Inbox server
that you configure yourself**. It does not send data to the extension developer
or to any third party.

## What the extension stores locally

In the browser's extension storage (`chrome.storage.local`), the extension
stores:

- the Media Inbox server URL you enter
- the optional API token you enter (only needed when your server enables
  authentication)
- the last selected preset and optional subfolder
- a cached copy of the site metadata returned by your server (`/api/sites`)

This information stays in your browser profile until you change it, clear the
extension's storage, or uninstall the extension.

## What is transmitted, and to where

When you open the extension popup and use **Send to Media Inbox**, the extension
sends the active tab's URL (and, when used, the selected preset/subfolder) to
the Media Inbox server URL you configured. If authentication is enabled on your
server, the API token is sent in the `Authorization` header to that same
server. The extension also requests `/api/settings`, `/api/sites`, `/api/jobs`,
`/api/resolve` and `/api/add` from your configured server.

The extension does not transmit your browsing history, page contents, form
data, passwords, or any other data to the developer or to third parties. There
is no analytics, tracking, advertising, or telemetry.

## Your control

- You choose the server URL; all requests go directly to that address.
- You can remove the stored API token and change settings in the extension's
  configuration dialog at any time.
- Uninstalling the extension removes its local extension storage.

## Contact

Questions about this policy or the extension can be opened at
<https://github.com/nofuturekid/media-inbox/issues>.
