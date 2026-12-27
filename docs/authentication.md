# Signing in

Sign-in is off at first. Turn it on under *Settings → Sign-in*; your account gets a username and a
password then.

- The **username** is only for signing in. It has no spaces and may be an e-mail address.
- The **display name** is what others see. Everybody can change it freely.

Phones are connected with a QR code and stay signed in until you remove them, no matter how you
sign in yourself.

Once sign-in is on, the settings have two groups: *My account* concerns only yourself,
*Administration* applies to all users and is visible to administrators only.

## External sign-in, for example with Authentik

It is an addition to the password, never a replacement. This is the recommended way, because nobody
is locked out when the provider is down:

1. An administrator creates an account with a username and password for everybody.
2. Everybody signs in with it once and links it with the provider.
3. *Create accounts for these groups* stays empty.

### Setting it up

1. In Authentik, create an application with an *OAuth2/OpenID* provider, client type
   *confidential*. The app shows the redirect address to enter under
   *Settings → Sign-in → External sign-in*.
2. Enter the *OpenID Configuration Issuer*, client ID and client secret in the app. The app must
   reach the provider through `https`.
3. Choose *Link* under *Settings → Profile* to connect your existing account.

Behind a reverse proxy, set `public_url` first, or the redirect address will be wrong.

- An external account is recognized by its issuer and subject only, never by name or e-mail.
- Without a link, somebody gets a new account only as a member of a group you entered under *Create
  accounts for these groups*. Such an account has no password at first; the settings suggest to set
  one.
- Sensitive changes ask for the password, or for a new sign-in at the provider.
- With `https` in `public_url`, browsers keep the sign-in at that address only, not at
  `http://<server>:8787`. The sign-in page says so.
- Leave *Issuer mode* in Authentik at its default. If the provider reports another issuer than the
  address you entered, the app refuses it.

### Administrators

Normally an administrator decides in the app who else is one. With *Administrator groups* the
provider decides this for all linked accounts, at every external sign-in, when an account is linked,
and when a change is confirmed at the provider:

- Members of one of these groups become administrators, everybody else stops being one. This also
  applies to the person who sets it up.
- An administrator group alone creates no account.
- The last active administrator always keeps the rights. The same goes for everybody if the
  provider says nothing about groups; the log mentions both.
- Accounts without a link are not affected.

A change at the provider takes effect at the next **external** sign-in. Signing in with the password
keeps the rights of the last external sign-in, so administrators remain administrators while the
provider is down. Devices that stay signed in do not ask the provider either.

To act at once, use *Settings → Users*:

- **Take away the rights:** possible at any time. They come back at the next external sign-in as
  long as the person is in the group. Giving rights is only possible through the group.
- **Lock somebody out:** disable the account. All its devices stop working immediately, whatever the
  provider says.

## Locked out?

These commands work inside the container at any time, even if the provider or `config.toml` is
broken:

```sh
python -m media_inbox login-off
python -m media_inbox set-password <username>
```
