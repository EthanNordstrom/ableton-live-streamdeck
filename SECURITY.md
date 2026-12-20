# Security

## How the plugin talks to Ableton

- The Ableton Remote Script listens on `127.0.0.1:19877`, which means **your own computer only**. Nothing on your network or the internet can reach it.
- Every request has to include a random 48-character token in an `X-StreamDeckLive-Token` header. The plugin creates this token when it installs the script and saves it as `token.txt` next to the script. The token never leaves your computer and isn't in this repository.
- **Websites can't drive Ableton.** Browsers won't send custom headers to another site unless that site allows it, and the script never allows it. On top of that, any request that carries an `Origin` header (which browsers add) is refused, and the `Host` header must be `127.0.0.1` or `localhost`. That blocks DNS-rebinding tricks.
- Only `GET` requests are accepted. Requests are capped at 8 KB and 2 seconds. The socket is non-blocking, so a bad client can't freeze Live.
- The plugin writes to exactly one place: `<Ableton User Library>/Remote Scripts/StreamDeckLive/`. It copies only `.py` files, plus `token.txt`.
- The settings panels load nothing from the internet. They have a strict Content-Security-Policy, and every name shown in them is escaped.

- **Update check:** once a day the plugin makes one anonymous request to `api.github.com` for this repository's latest release. It sends nothing about you or your projects. The Download button only ever opens this repository's Releases page.

Anything else running on your computer as you could still read `token.txt`. That's true of any local app, and it's the same trust you already give Ableton itself.

## Reporting a problem

Please open a [private security advisory](../../security/advisories/new) rather than a public issue.
