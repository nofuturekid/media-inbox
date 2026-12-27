# Signing in

Sign-in is off at first. Turn it on under *Settings → General*; your account gets a password then.
Phones are connected with a QR code and stay signed in until you remove them, no matter how you
sign in yourself.

## External sign-in, for example with Authentik

It is an addition to the password, never a replacement.

1. In Authentik, create an application with an *OAuth2/OpenID* provider, client type
   *confidential*. The app shows the redirect address to enter under
   *Settings → General → External sign-in*.
2. Enter the *OpenID Configuration Issuer*, client ID and client secret in the app. The app must
   reach the provider through `https`.
3. Choose *Link* under *Settings → General* to connect your existing account.

Behind a reverse proxy, set `public_url` first, or the redirect address will be wrong.

- An external account is recognized by its issuer and subject only, never by name or e-mail.
- Without a link, somebody gets a new account only as a member of a group you entered, and never
  as administrator.
- Sensitive changes ask for the password, or for a new sign-in at the provider.
- Leave *Issuer mode* in Authentik at its default. If the provider reports another issuer than the
  address you entered, the app refuses it.

## Locked out?

These commands work inside the container at any time, even if the provider or `config.toml` is
broken:

```sh
python -m media_inbox login-off
python -m media_inbox set-password <name>
```
