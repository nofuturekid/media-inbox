# Chrome Web Store entry

The texts and settings of the entry, for copying into the developer dashboard. The workflow only
sends the package; texts and pictures are changed there by hand.

- **Visibility:** unlisted
- **Category:** Tools
- **Homepage:** https://github.com/nofuturekid/media-inbox
- **Support:** https://github.com/nofuturekid/media-inbox/issues
- **Privacy policy:** https://github.com/nofuturekid/media-inbox/blob/main/PRIVACY.md
- **Pictures:** `share.png`, `downloads.png`

## Description (English)

> Send the page you are looking at to your own Media Inbox server.
>
> Click the extension on any page, or choose "Send to Media Inbox" in the menu of a link. It asks
> what you want to keep, video, audio or images and in which quality, and then where it should go.
> Your server does the rest.
>
> To connect, open your server and click the extension there. It gets a key of its own that can only
> add links, and you can remove it at any time.
>
> You need your own Media Inbox server. It is free and open source.
>
> No tracking, no advertising: the extension talks to your server only.

## Description (German)

> Schickt die geöffnete Seite an Deinen eigenen Media-Inbox-Server.
>
> Klicke auf einer Seite auf die Erweiterung oder wähle im Menü eines Links „An Media Inbox
> senden“. Sie fragt, was Du behalten möchtest, Video, Audio oder Bilder und in welcher Qualität,
> und dann, wo es hin soll. Den Rest erledigt Dein Server.
>
> Zum Verbinden öffnest Du Deinen Server und klickst dort auf die Erweiterung. Sie bekommt einen
> eigenen Schlüssel, der nur Links hinzufügen darf und den Du jederzeit entfernen kannst.
>
> Du brauchst dafür einen eigenen Media-Inbox-Server. Er ist kostenlos und quelloffen.
>
> Kein Tracking, keine Werbung: Die Erweiterung spricht nur mit Deinem Server.

## Privacy practices

- **Single purpose:** send the address of a page or link to the user's own Media Inbox server.
- **activeTab:** read the address and title of the current tab when the user clicks the extension.
- **contextMenus:** offer the same for pages and links in the context menu.
- **scripting:** read the title and preview picture of the page or link the user sends, and connect to
  the user's server in its own tab. It runs only after a click, in the current tab.
- **storage:** remember the address of the user's server and the key for it.
- **Remote code:** no. **Host permissions:** none.
- **Data usage:** web history (the address and title the user sends), website content (the address of
  the preview picture) and authentication information (the key for the user's server). All of it goes
  to the user's own server only.

## Test instructions

> The extension needs a self-hosted Media Inbox server (free, open source). Setup:
> https://github.com/nofuturekid/media-inbox#readme
>
> 1. Start the server and open it in a tab, for example http://localhost:8787.
> 2. Click the extension there and press "Connect".
> 3. Open a page with a video and click the extension: it asks what to download.
>
> No account is needed; sign-in is off by default.
