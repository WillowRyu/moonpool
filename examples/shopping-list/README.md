# Shopping list, an example mini app

What is in `package/com.example.shopping` goes into a host app as it is. It is a web page without a build step and without a library: `index.html`, `style.css`, `app.js`, and
`moonpool.json`, which says what the mini app is and what it asks for. [`android-host`](../android-host) and [`ios-host`](../ios-host) show it in a card on their home screen and on a screen of its own.

Nothing in the page is for one platform only, and nothing in it knows the host app.

## What it uses

| For | The page calls |
| --- | --- |
| the greeting | `profile.get`. It gets a name and nothing else |
| the list | `storage.get` and `storage.set`, with the whole list under one key. So a change is stored as a whole or not at all |
| today's offers | `http.request` to the shop's service. The host app sends it, because the page itself may not (`fetch` is blocked, SPEC §8.6) |
| the picture | `<img src="today.png">`. The file is not in the package: the host app has registered the address behind it |
| **Done** | `portal.close`. A host app that does not want that refuses, and the page goes back to its short form |
| the recipe | an ordinary link. The host app opens it in a browser |

It listens to two things. `portal.environmentChanged` brings another language or other colors. After `portal.lifecycle` with `resumed` it reads the list again, because the same
mini app can be open in a second place, and asks for the offers again if it has none.

## What is worth copying

- **Every change is stored when it is made.** A page can end at any time, and nobody asks it first.
- **Reading and changing take turns.** Each change starts from what is stored at that moment, because the list can be open in a second place. So no old answer replaces something newer.
- **The page shows a change once it is stored.** Otherwise it says that it could not be saved.
- **Before it asks to be closed it waits for the last change,** because the host app can take the page away at once. If that change was not stored, the first tap on **Done** leads to the message, and the
  second one closes.
- **Names are only ever text** (`textContent`). They come from people and from a service.
- **A row keeps its name as long as it is there.** If the text of a label changes, Android's WebView 145 goes on telling a screen reader the old name of its box, and nobody sees that.
- **The layout follows the size of the window.** Nobody tells the page whether it is a card. A window lower than 360 pixels shows three things and a way to the rest. On Android the keyboard makes a window low
  too, so whoever types gets everything.
- **It makes room for large letters.** On iOS they get three times as large, and lengths in `rem` grow with them. So the margins are in pixels, and a button goes to the next line if there is no room for it.
- **The list works without the service.** The offers and the picture come when the service does.

## Test it

`pnpm exec vitest run examples/shopping-list` runs the page in a simulated browser, with a host in the place of Moonpool. In a real host app the checks of
[`android-host`](../android-host#check-it) and [`ios-host`](../ios-host#check-it) do it.
