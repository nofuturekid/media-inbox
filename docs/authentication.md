# Authentication (OIDC)

Authentication is **disabled by default** and must be configured explicitly.
When disabled, the web UI, API and PWA are open as before. When enabled, the
app protects itself with OIDC login; Traefik stays a plain TLS reverse proxy and
no Authentik ForwardAuth middleware is needed.

If `auth.enabled` is `true` but required fields are missing, startup fails with
a clear configuration error instead of silently running unprotected.

## Setup in the web UI

Open **Settings → Authentication** and fill in:

- **Require authentication** – enables the toggle on save
- **Public URL** – externally reachable base URL, e.g.
  `https://media-inbox.kroll-home.de` (used for OIDC redirect URI and cookies)
- **OIDC issuer** – e.g.
  `https://auth.example.com/application/o/media-inbox/`
- **OIDC client ID** and **OIDC client secret** (leave the secret empty later
  to keep the stored secret)
- **Session days** – sliding session lifetime, max `400` (browser cookie limit)
- **Allowed groups** / **Allowed users** – optional comma-separated allowlists;
  leave both empty to allow every authenticated account
- **API token** – copy it for the browser extension or Android shortcuts, or
  generate a new one with **New**
- **Rotate session secret on save** – logs out all browser/PWA sessions

Saving with authentication newly enabled (or rotating the session secret)
redirects the browser straight into the OIDC login flow. Configuration can also
be edited directly in `config.json` next to the other settings:

```json
"auth": {
  "enabled": true,
  "public_url": "https://media-inbox.example.com",
  "oidc_issuer": "https://auth.example.com/application/o/media-inbox/",
  "oidc_client_id": "...",
  "oidc_client_secret": "...",
  "oidc_allowed_groups": ["media-inbox"],
  "oidc_allowed_users": [],
  "session_days": 400,
  "session_secret": "...",
  "api_token": "..."
}
```

`session_secret` and `api_token` are generated automatically if left empty when
auth is enabled and written back to `config.json`. Keep `config.json` readable
only by the service user if it contains secrets; Media Inbox writes `config.json`
with mode `0600`.

## Authentik provider

Create an OAuth2/OpenID Connect provider (confidential client) and application
in Authentik:

- Redirect URI: `<public_url>/auth/callback`
- Scopes: `openid profile email`
- Signing key: any configured OIDC signing certificate
- Optionally restrict access by binding a group in Authentik, or use the
  `oidc_allowed_groups` / `oidc_allowed_users` allowlists in Media Inbox

The issuer URL is `https://<authentik-host>/application/o/<provider-slug>/`.
The app fetches `<issuer>/.well-known/openid-configuration` lazily and uses
Authorization Code flow with PKCE, `state` and `nonce`.

## How sessions and tokens work

- **Browser / PWA / bookmarklets**: after OIDC login Media Inbox sets its own
  HMAC-signed `HttpOnly`, `SameSite=Lax` session cookie (`Secure` when
  `public_url` is HTTPS). The cookie is refreshed on every authenticated
  request (sliding expiry), independent of short Authentik sessions, up to
  `session_days` (max 400 days).
- **Extension / automation**: send `Authorization: Bearer <api_token>`. The API
  token has no expiry; it stays valid until regenerated in Settings.
- Protected routes without valid auth:
  - `/` and `/share` redirect to `/auth/login?next=...`; after login the
    original URL, share target or bookmarklet destination is restored
  - `/api/*` answers `401` with `WWW-Authenticate: Bearer`
  - all other `/api/*` POST actions are protected as well
- Public routes: `/health` (container healthcheck), `/auth/*`, and the static
  app shell assets (`/app.js`, `/app.css`, manifest, service worker, icons).
- Logout: the **Logout** button calls `/auth/logout`, which clears the app
  session cookie and redirects to the provider's OIDC end-session endpoint
  (with `id_token_hint` and the registered post-logout redirect URI
  `<public_url>/`) so the Authentik session ends as well. Register
  `<public_url>/` as a second redirect URI of type **logout** on the Authentik
  provider. The provider's invalidation flow must execute a **User Logout**
  stage (Authentik's standard `Logout` flow does) so the Authentik session is
  actually ended before the redirect.

The OIDC login flow uses short-lived signed `media_inbox_oidc` state cookies
(10 minutes); session cookies are signed with `session_secret`.

## Recovery

If OIDC settings are wrong and login is impossible, edit `config.json` on the
server (set `"enabled": false` or fix the provider values) and restart
Media Inbox. The web UI is not required for recovery.

## Traefik

Point Traefik at the Media Inbox container over HTTP and terminate TLS there.
Do not keep an Authentik ForwardAuth middleware on the router when app-level
authentication is enabled; otherwise requests are challenged twice.
