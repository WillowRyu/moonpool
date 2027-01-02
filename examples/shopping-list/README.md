# Shopping list, an example mini app

What is in `package/com.example.shopping` goes into a host app as it is. It is a web page without a build step and without a library: `index.html`, `style.css`, `app.js`, and
`moonpool.json`, which says what the mini app is and what it asks for. [`android-host`](../android-host) shows it in a card on its home screen and on a screen of its own.

Nothing in the page is for one platform only, and nothing in it knows the host app.

## What it uses

| For | The page calls |
| --- | --- |
| the greeting | `profile.get`. It gets a name and nothing else |
| the list | `storage.get` and `storage.set`, with the whole list under one key. So a change is stored as a whole or not at all |
| today's offers | `http.request` to the shop's service. The page itself cannot reach any server |
| the picture | `<img src="today.png">`. The file is not in the package: the host app has registered the address behind it |
| **Done** | `portal.close`. A host app that does not want that refuses, and the page goes back to its short form |
| the recipe | an ordinary link. The host app opens it in a browser |

It listens to two things. `portal.environmentChanged` brings another language or other colors. After `portal.lifecycle` with `resumed` it reads the list again, because the same
mini app can be open in a second place.

## What is worth copying

- **Every change is stored when it is made.** A page can end at any time, and nobody asks it first.
- **It waits for the last change before it asks to be closed,** because the host app can take the page away at once.
- **A change is shown at once and taken back if it could not be stored.** An answer that is older than the last change does not replace it.
- **Names are only ever text** (`textContent`). They come from people and from a service.
- **The layout follows the size of the window.** Nobody tells the page whether it is a card. A window lower than 360 pixels shows three things and a way to the rest.
- **The list works without the service.**

## Test it

`pnpm exec vitest run examples/shopping-list` runs the page in a simulated browser, with a host in the place of Moonpool. In a real host app the checks of
[`android-host`](../android-host#check-it) do it.
