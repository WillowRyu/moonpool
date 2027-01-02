# T57 — A mini app in an example host app, on Android

Date: 2027-01-02 (Asia/Seoul)
Status: verified for the example of [ADR 0067](adr/0067-try-the-libraries-in-an-example-host-app.md), which is proposed. H01 to H14 hold for a debug build and for a release build, on Android 17 / WebView 145.0.7632.218 in an emulator.
**No real host app has been tried**, so real-app readiness stays pending, and T57 counts for the example alone.
Criteria, and what a host app and a mini app owe each other: [contract](host-integration-contract.md#criteria-for-t57-and-t58). It touches SPEC §9 and changes no rule.
Code: [`examples/android-host`](../examples/android-host), [`examples/shopping-list`](../examples/shopping-list), [`examples/shop-service`](../examples/shop-service/service.py).

Every suite before this one ran in an app that was made to test the libraries. This one asks what a host app asks: can I put a screen together with the public interface, and does it behave when
people turn the device, sign out, lose the network or come back an hour later?

## What was built

- **"Corner", the app of a small shop.** A card on its home screen shows a shopping list, and **Open** shows the same mini app on a screen of its own. About 790 lines of Kotlin with Android's own views.
- **The shopping list,** a web page without a build step. It uses the name of the user, stored values, the shop's service, a registered picture, a link, and closing. T58 uses the same files on iOS.
- **The shop's service.** It has two origins. The app signs in at the first one and asks it with its login. The mini app may only ask the second one, which has nothing that needs a login.
- **Checks from outside.** They read the tree that a screen reader uses, touch what they find, end processes, and look into the files of the app and into what the service has received. The app has no
  code for them.

## What building it has shown

Each of these was wrong in the example at first. The checks found three of them: a user who changed at the wrong moment, a low window, and a name that only a screen reader tells. The others came from a review of
the contract and from two reviews of the example. The contract has them now.

| What went wrong | What the host app, or the mini app, has to do |
| --- | --- |
| The user changed while the list was still opening. The next user saw "Your list is not there right now." | A preparation cannot be called off, and until it has answered the next account is refused. Prepare one after the other, and look before each whether it is still wanted. |
| The full screen was still storing when the card below was seen again and read the old list. | The screen below is seen half a second before the one above ends. So close the Portal above when its screen ends, and then tell the one below once more that it is seen. |
| **Done** could take the page away before its last change was stored. | The mini app waits for its last `storage.set` before it asks to be closed. |
| A link opened in any app that had claimed its address. | Name a browser. The example uses a selector that only browsers fit. |
| A page that hangs stayed on the screen for good. | A `WebViewRenderProcessClient` hears of it some seconds after a touch, and can end the process. |
| A store that the library refuses could never be opened again. | Offer to delete the data of the mini app for every account on the device, and ask the user first. |
| With the largest letters in the smallest window the card filled the screen, and nobody could scroll past it. | The card keeps a touch only as long as its page can scroll that way. |
| What Android took away just before the app went to the background stayed away when the user came back. | It opens again once, each time the user comes back. |
| **The mini app could have got a login.** The app had registered the origin of the shop's service where it signs in itself, and this example asks for no password. A page needed one request with the name of a user. | A registered origin is open to the page with every path and method. So the host app signs in at another origin. |
| A password manager offered the login of the app for a form in the page. | A WebView whose context has no autofill service asks nobody. |
| When the page ended and then the engine, both in the background, the card did not come back by itself. | Nobody hears of an engine that ends without a Portal. If a preparation is refused and the engine is closed, connect a new one and prepare once more. |
| Another wallpaper made the screen anew, and the page lost what was not stored. | The screen handles that change too (`assetsPaths`, a word of Android's SDK from 36 on). |
| Two quick taps on **Open** gave two full screens now and then. | While Android opens a screen it drops most second touches, but not all, and no second click of a screen reader. So the first screen opens the other one only once until it is in front again. With `singleTop` alone two came up in 1 of 30 trials. |
| An answer of the shop that was no JSON ended the app, and an answer that came late signed in somebody else. | Whatever a service answers is foreign, and the world can be another one when it comes. |
| A login that the shop did not accept any more was used on and on. | An ended login counts as signing out, wherever the user is. |
| The colors could change while the list was opening, and the page kept the old ones. | Tell the page once more right after `open`. |
| With the keyboard open the page became low and hid the field that the user was typing into. | The page shows everything once somebody types, and the native screen makes room for the keyboard and does not only lie under it. |
| In a low window the card went out of sight as soon as the user typed into it. | WebView 145 asks the screen around it to show the text, and leaves out how far the page has scrolled by itself. The WebView of the example adds that. |
| When something had been removed from the list, a screen reader called the next thing by the old name. What one could see was right. | If the text of a label changes, WebView 145 goes on telling the old one for its box. So a row of the list never gets another name. |
| A box that could not be stored looked ticked, and **Done** lost the message about it. | The page shows what is stored, and says what is not before it asks to be closed. |

## Configuration

The dedicated `Moonpool_C10_Retirement_API37` AVD with two cores and 4 GB of memory, 1440 by 3120 pixels at 560 dpi, Android 17, WebView 145.0.7632.218. `compileSdk` 37, `targetSdk` 36, `minSdk` 31,
build tools 36.0.0, Gradle 9.6.1, AGP 9.3.1. The libraries come from the same checkout. No code under `native/` or `packages/` was changed for the example. A review of it added two notes to the Android README.

## Results

[`verify_t57.py`](../examples/android-host/tests/verify_t57.py) holds what has to be on the screen, line by line, for both builds.

| Case | Result |
| --- | --- |
| H01 | One permission (`INTERNET`), two screens of its own, and one provider of `androidx.startup` that no other app reaches. The release build is shrunk without a rule for Moonpool and has 730 KB. The same app without the library and its page has 54 KB. That was a second build by hand, which no report keeps. |
| H02 | The name, the points and "Your list is opening…" were there while the engine could not start, and then "Hello Mina, nothing to buy". Before anybody had signed in, no process of a mini app ran. |
| H03 | Two things added in the full screen were in the card. One ticked off in the card was ticked off in the full screen. Both were there after the process had been killed. |
| H04 | After **Done**, **Close** and Back the card still had a text that was typed and never stored. **Done** in the card led back to its short form. |
| H05 | Five points of the picture have the colors of the drawing. The first request of the mini app had no cookie, and all others had the one that the service had set, also in new processes of the app. Without the service a third thing was added and stored, and the page said "No offers right now." When the service was there again and the user came back, so were the offers. When something else answered in the place of the service, as in a hotel's network, the points were missing and the list worked. |
| H06 | Another app had claimed the address, and got it from an ordinary intent. The link went to the browser, with nothing but the address. When no browser was there, the Portal ended, and **Open again** brought the list back. |
| H07 | After signing out the process of the page was gone. On the way to Ben's list nothing of Mina could be read at any moment, and the service saw a visitor whom it did not know. Mina found her three things again. Of two sign-ins that were touched before the shop had answered, the first one counted. When the shop did not accept the login any more, the app was signed out, also if that answer came while the full screen was in front or while nobody looked. When the user changed while the list could not open yet, Ben's came and nobody else's. An erasing that could not begin left Ben signed in and his list there, and the app said so. After the next one no file of the app had his word or the cookie by which the service knew him, and Mina's list was where it had been. |
| H08 | The document with its unsent text was the same after turning the device, in the dark, in German, with another palette and with letters of twice the size. Colors that changed while the card was opening were there when it was open. On a screen of 320 by 569 units with these letters everything could be reached and used, in the full screen and in the card. What was typed was in sight above the keyboard, and one tap added it, in the card also on a screen of 320 by 444 units. A finger on the card moved the screen. |
| H09 | The same document after a visit to the home screen. After its process was killed in the background, Android brought back the full screen, with the list. |
| H10 | Each ended process gave the native text and a way back. What ended in the background was there again when the user came, and the native text about it was never seen: after the engine, after the page and then the engine, and after the page while Android let the app do nothing (20 seconds). A page whose script never returns was ended some seconds after the next touch. A page that stored something else 50 times a second until it was closed had the same last value in the card and on the device. |
| H11 | A manifest that cannot be read and a WebView that is turned off gave the native text. A store without its record opened again, empty, after the user had agreed in the full screen, and the card did not ask again. See [below](#what-the-platform-does) for the missing page. |
| H12 | The login was in the app's own requests and in its own file, and nowhere else: not in a request of the mini app, not in another file, and not in the device's log. A mini app with another script asked for a login and for the points of its user. Both calls were refused (`-32000`), and the service did not hear of them. Android asked the password manager for a field of another app, and not for the form in this page. |
| H13 | In the whole app three classes besides the library and androidx.webkit touch WebView or its stores: the example, which makes the view, sets the size of its letters, hears of hanging pages and ends it; the library of the engine, which asks for the version; and a class of androidx.core that looks for addresses in texts. |
| H14 | Both backups had the file that was put there for the purpose, and WebView's own settings. They had nothing of the login, of the browser store or of its records. |

## What the platform does

| Question | Observation |
| --- | --- |
| Who learns whether a box in a page is ticked? | A screen reader, and nobody else. With TalkBack on, the tree said so. For Android's own test tool the same box was not even one that can be ticked, so the checks look at its color. TalkBack was tried by hand, once. |
| What does a user see if the entry file is missing? | WebView's "Webpage not available", with the inner address of the mini app. Nobody tells the host app. |
| What if the app's process ends within ten seconds of the very first start? | WebView writes the list of its stores down after ten seconds, or when the app goes to the background. Before that the library finds no store at the next start, makes a new one and ends the session with the services, so the shop meets a new visitor. The values are kept (T49, [ADR 0048](adr/0048-complete-an-android-store-in-a-later-process.md)). The checks go to the home screen before they end anything. |
| How long does a user have to be away? | About a second. Android stops a screen that much later than the home screen appears. Who comes back before has never been away: no screen and no page hears anything, and nothing opens again. |
| What if a text comes while the keyboard is still on its way? | WebView can lose the field. With a text a tenth or a fifth of a second after the touch, the page came to rest with the field just above the window in 4 of 16 trials. With one that came a third of a second after the touch or later the field was always in sight (36 trials). Nobody types that fast, so the example does nothing about it, and the checks wait for the keyboard as people do. |
| What if WebView is turned off? | Once after each start of the device Android turns it on again by itself, within a second ("No provider available for all users, trying to install and enable com.google.android.webview"). The next time it stays off. Then the engine answers `CONNECTION_FAILED`, and the app shows its native text. |
| Can the start of the engine hold up the host app? | For a moment. Android tells an app on its UI thread that the engine's process is there, and androidx.javascriptengine 1.1.1 asks that process a first question right then and waits for the answer. When a check had stopped the process at exactly this point, the app drew nothing for 30 seconds. Moonpool takes no part in that, and it has not been seen without the check. |

## What the checks notice

A check that never fails proves nothing. So 37 defects were planted in a copy of the example, one at a time, and the case that is there for it ran again from the same data. The checks noticed 36 of them. What
they missed on the way said more, and for three reasons:

- **The check was blind.** Without its protection, two touches on **Open** still gave one full screen. Touches with other pauses between them gave two in 4 of 16 trials, and then the protection of that time,
  `singleTop`, turned out to be too weak. The check uses two clicks of a screen reader now, and without the protection they give two full screens each time (10 of 10).
- **The line was not needed.** The full screen closed its Portal in `onStop` and again in `onDestroy`, in case the second one comes late. Android calls both within a thousandth of a second, in each of five ways to
  leave it. The first one is gone.
- **It cannot be seen on this version.** The full screen looks by itself who is signed in when somebody comes back to it. Without that it is gone all the same: when a login ends while nobody looks, the app starts
  its first screen, and Android 17 refuses the start ("Background activity launch blocked!") but closes what is above that screen. Other versions have not been tried, so the look stays. This is the one of the 37.

Four trials failed for a wrong reason at first. In three of them it was what the trial before had left behind: another secret of the service, and a panel of Android that was still open. Since then each trial puts
the data, the service and the settings back before it begins, and the three were planted again. In the fourth the tree for screen readers had nothing of a page that was on the screen. That has been seen once. In
72 more trials with the app as it is, the page could be read each time, 0.7 seconds after it was opened at the latest.

## Not shown

- Any other version of Android or WebView, and a real device (T59).
- A real host app with its own libraries, screens and login. Its audit (H13) has to be done for the build that is shipped.
- Compose, React Native and Flutter.
- Whether people like it. Nobody but its author has used the example.

## Run it again

See [`examples/android-host`](../examples/android-host#check-it). One build takes about eight minutes.
