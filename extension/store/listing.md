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
> Click the extension on any page, or choose "Send to Media Inbox" in the menu of a link. A small
> window of your server opens and asks what you want to keep: video, audio or images, and in which
> category. Your server does the rest.
>
> You need your own Media Inbox server. It is free and open source.
>
> No tracking, no advertising: the extension talks to your server only.

## Description (German)

> Schickt die geöffnete Seite an Deinen eigenen Media-Inbox-Server.
>
> Klicke auf einer Seite auf die Erweiterung oder wähle im Menü eines Links „An Media Inbox
> senden“. Ein kleines Fenster Deines Servers fragt, was Du behalten möchtest: Video, Audio oder
> Bilder, und in welcher Kategorie. Den Rest erledigt Dein Server.
>
> Du brauchst dafür einen eigenen Media-Inbox-Server. Er ist kostenlos und quelloffen.
>
> Kein Tracking, keine Werbung: Die Erweiterung spricht nur mit Deinem Server.

## Privacy practices

- **Single purpose:** send the address of a page or link to the user's own Media Inbox server.
- **activeTab:** read the address and title of the current tab when the user clicks the extension.
- **contextMenus:** offer the same for pages and links in the context menu.
- **storage:** remember the address of the user's server.
- **Remote code:** no. **Host permissions:** none.
- **Data usage:** web history (the address the user sends, only to their own server).

## Test instructions

> The extension needs a self-hosted Media Inbox server (free, open source). Setup:
> https://github.com/nofuturekid/media-inbox#readme
>
> 1. Start the server and open it in a tab, for example http://localhost:8787.
> 2. Click the extension there and press "Connect".
> 3. Open any web page and click the extension: a window of the server opens with the address of
>    that page.
>
> No account is needed; sign-in is off by default.
