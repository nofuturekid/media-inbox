# Signing in

Sign-in is off at first. Turn it on under *Settings → General*; your account gets a username and a
password then.

- The **username** is only for signing in. It has no spaces and may be an e-mail address.
- The **display name** is what others see. Everybody can change it freely.

Phones are connected with a QR code and stay signed in until you remove them, no matter how you
sign in yourself.

## External sign-in, for example with Authentik

It is an addition to the password, never a replacement. This is the recommended way, because nobody
is locked out when the provider is down:

1. An administrator creates an account with a username and password for everybody.
2. Everybody signs in with it once and links it with the provider.
3. *Create accounts for these groups* stays empty.

### Setting it up

1. In Authentik, create an application with an *OAuth2/OpenID* provider, client type
   *confidential*. The app shows the redirect address to enter under
   *Settings → General → External sign-in*.
2. Enter the *OpenID Configuration Issuer*, client ID and client secret in the app. The app must
   reach the provider through `https`.
3. Choose *Link* under *Settings → General* to connect your existing account.

Behind a reverse proxy, set `public_url` first, or the redirect address will be wrong.

- An external account is recognized by its issuer and subject only, never by name or e-mail.
- Without a link, somebody gets a new account only as a member of a group you entered, and never
  as administrator. Such an account has no password at first; the settings suggest to set one.
- Sensitive changes ask for the password, or for a new sign-in at the provider.
- With `https` in `public_url`, browsers keep the sign-in at that address only, not at
  `http://<server>:8787`. The sign-in page says so.
- Leave *Issuer mode* in Authentik at its default. If the provider reports another issuer than the
  address you entered, the app refuses it.

## Locked out?

These commands work inside the container at any time, even if the provider or `config.toml` is
broken:

```sh
python -m media_inbox login-off
python -m media_inbox set-password <username>
```
