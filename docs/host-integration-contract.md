# T56 — A host app, one screen, and what both sides agree on

Date: 2027-01-02 (Asia/Seoul)
Status: a draft, on a branch of its own, with an example app in the place of a real one. The maintainer has not named a real host app yet, so **real-app readiness stays pending**.
T57 has run with the example on Android ([results](android-example-host-verification.md)), and T58 comes next. What they show holds for the example alone.
It touches SPEC §9: what a host app hands over, and who can write into the store of a mini app. It changes no rule.
Decision: [ADR 0067](adr/0067-try-the-libraries-in-an-example-host-app.md) (proposed).

## What is selected

| Question of T56 | The example, for now | A real host app |
| --- | --- | --- |
| Repository | this one: `examples/android-host`, and with T58 `examples/ios-host` | not named |
| Framework | Kotlin with Android's own views, and Swift with UIKit. On Android the host app makes a `WebView` and gives it to the library, and on iOS the library hands over a `UIView`. So no binding is needed. | React Native and Flutter need a binding of their own ([ADR 0025](adr/0025-own-native-kernels-in-private-runtimes.md)), and none exists. Compose and SwiftUI can show such a view with their own means. Nobody has tried it here |
| Screen | the home screen of "Corner", the app of a small shop | one screen that the maintainer names |
| Mini app | "Shopping list", `com.example.shopping`, in `examples/shopping-list` | the one that belongs on that screen |
| Public data | the display name, the language, light or dark, the name and version of the host app | the same or less |
| Providers | a `ProfileProvider` of the app, and `DeviceStorage` of the library | the same. A store of its own only if `DeviceStorage` does not do |
| Services and images | one HTTPS origin, with what the shop tells everybody. The host app signs in at [another one](#what-crosses-the-border) | the origins that the mini app needs, and no more. Only servers that the host app trusts with its own memory: on iOS an answer of 405 bytes took 1 GB ([limits](../native/ios/README.md#t39-part-3-criteria)) |
| Storage needs | a list of up to 200 short names for each account, less than 100 KB | to be measured |
| Lifecycle owner | one `Activity`, or one view controller, for each Portal | the same, or what the framework has for it |
| Updates of the mini app | with the host app. Nothing is loaded later, which is out of scope for v0 | the same |
| Supported versions | [below](#supported-versions) | chosen with T59 and T60 |

The test apps of T36 to T55 look into the libraries and drive their own pages. The example does neither. It is a build of its own, uses the public interface only, and has no code
for tests. It is checked from outside, as a user sees it. So it answers what no suite has asked: is the interface enough for a screen that somebody would use?

## The screen

```text
 Corner                       Mina     native: the title and the account
 120 points                            native: data of the host app, fetched with its own login
 ┌ Shopping list ─────────── Open ┐    native: the frame and the button
 │ Hello Mina, 3 things to buy    │
 │ [ ] Oat milk                   │
 │ [x] Bread                      │    the mini app, in a place as high as the host app wants
 │ [ ] Salt                       │
 │   1 more, offers and recipes   │
 └────────────────────────────────┘
```

1. The app starts. The native part is there at once, and a native text stands in the card until the mini app has opened.
2. The mini app greets the user by name and shows the first things to buy. Tapping one ticks it off.
3. **Open** shows the same mini app on a screen of its own, with a native bar and a native close button. There the user adds and removes things, and sees today's offers of the
   shop with a picture. A link to a recipe opens in the browser.
4. **Done** in the mini app, the native button and Android's Back all lead home. The card shows what has changed.
5. Somebody else signs in. The card shows their list. The first user finds their own again later.

The page is the same in both places. Nobody tells it where it is shown ([what is missing](#what-is-missing)), so its layout follows its size: in a low window it shows the first lines and a button for
the rest. **Done** in the card leads back to these lines, because the host app does not let a card be closed.

The card grows with the letters that the user has chosen, but never to more than 60 % of the window. A page can keep every touch for itself, so some of the native screen has to stay in sight, or nobody
could scroll past the card.

## What crosses the border

| The host app gives | With | The mini app gets | What stays in the host app |
| --- | --- | --- | --- |
| id, package, services, images | `MiniAppRegistration` | its own files at its own origin | the addresses behind the images |
| its name and version, the scopes `profile`, `storage`, `http`, the language and the colors | `HostConfiguration` | the result of `portal.initialize` | |
| the display name | `ProfileProvider` | `profile.get` | the account's id, the e-mail address, the login |
| a place for values | `DeviceStorage` | `storage.*` | the files, and the values of other accounts and mini apps |
| a way to the shop's service | `services` of the registration | `http.request` | its own cookies, tokens and headers, and the cookies that the service sets for the mini app |
| a handler for links | `links` of `PortalWeb` | nothing. Its page goes on | which browser |
| a handler for the end | the close handler | `{}` | what it does then |
| what happens on the screen | `notifyLifecycle`, `notifyEnvironment` | `portal.lifecycle`, `portal.environmentChanged` | |

**Rules for what is given** (SPEC §9.4):

- No token, cookie, key, account id or e-mail address in any of these fields. A mini app can send whatever it knows to any server
  ([what a page can do](../native/android/README.md#t51-a-hostile-mini-app)).
- The address of an avatar is such a field. One that carries a signature or a token is a credential.
- **A registered origin is open to the page,** with every path, method, body and almost every header, and not only with what the mini app is meant to ask. So never register the one where the host app
  signs in, or the one that it asks with its own login. In the example both were one at first, and a page could have asked for a login by a user's name. They are two origins now.
- The account goes to `HostAccount` by an id that never changes and never belongs to somebody else. Only its digest is stored, and the mini app never learns it.
- What comes back is foreign text: the `reason` of `portal.close` and the address of a link. Shorten the one before it is shown. Open the other in a browser and nowhere else. A plain `ACTION_VIEW` or
  `UIApplication.open` also starts any app that has claimed the address, with a link that the mini app has written. So name the browser: a Custom Tab with its package, an intent
  whose selector only fits browsers (the example), or `SFSafariViewController`. If nothing has taken the address, `links` answers `false`, and the Portal ends (SPEC §9.2).

**What a page can do to the user.** It is drawn by somebody else, and looks as it likes:

- It can look like the host app and ask for its password. So a native frame around it says whose page it is, and the host app itself never asks for a password in a web page.
- **For Android a page is a part of the host app, so a password manager can offer the login of the host app for a form in it.** This was tried. `importantForAutofill` does not prevent it, because WebView
  asks by itself. A WebView whose context has no autofill service asks nobody (the example). What iOS does is for T58 to show.
- It can ask for the camera, the microphone or the location. Without a `WebChromeClient` WebView refuses, and no grant of a manifest covers any of these. So a host app that sets one for another reason
  must not say yes there. For iOS see [below](#taking-the-libraries-in).

## Who owns what, and for how long

| Object | How many | Lives as long as | Owner in the example |
| --- | --- | --- | --- |
| `DeviceStorage`, `PortalWeb` | one each | the process | the `Application`, or an object of the whole iOS app |
| `MoonpoolHostEngine` | one | the process. Android can lose it, and then a new one is connected | the same |
| `BridgedPortals` | one for each engine | its engine | the same |
| `BridgedPortal` and its view | one for each place on the screen | the screen. At the end `close()` is called | the `Activity`, or the view controller |
| the values of a mini app | one file for each app and account | until the host erases them | the library |
| its browser store and its cookies | one of each for an app, and for its last account | the same, or until another account opens the app | the library |

| What happens | What the host app does | What the mini app notices |
| --- | --- | --- |
| The screen appears for the first time | Android: `prepare`, and in its answer a new `WebView` and `open`. If `open` refuses, it destroys the WebView at once. iOS: `open`, and then it adds the view. | a first document |
| The screen is covered, or the app goes to the background | tells each Portal `PAUSED`: in `onStop`, or in `viewDidDisappear` and when the scene goes to the background | `paused`. It has stored every change when it was made, and not only now |
| It is seen again | tells it `RESUMED` | `resumed`. It reads its values again, because another Portal may have changed them |
| The device is turned, the window gets another size, the language, the colors or the size of letters change | keeps the Portal. On Android the `Activity` has to handle these changes itself. Otherwise it is made anew, and the mini app starts again with what it has stored. `notifyEnvironment` for the language and the colors, and once more right after `open`, because they can have changed since `prepare` | the same document, and `portal.environmentChanged` |
| The user types into a field of the page | Android: lets the screen become lower with the keyboard, which must not only cover it. **If the screen around the WebView scrolls, the WebView has to correct the place that it asks to be shown.** WebView 145 leaves out how far the page has scrolled by itself, so the screen goes somewhere else, and the user does not see what is typed (`Page` in the example). iOS: for T58 to show | a lower window |
| Back, or the native close button | closes the Portal and its screen. **The screen below is seen before the one above has gone** (half a second on Android, while they move). So it closes the Portal above when that screen ends, and then tells the one below `RESUMED` once more. Otherwise a last change can come after the other page has read, and that page's next change undoes it | its end, without `paused` |
| `portal.close` | the same, once | its answer, and then its end |
| Another user signs in | closes every Portal, and then opens the mini app for the new account. **A preparation cannot be called off.** Until it has answered, Android refuses the next account (`OTHER_ACCOUNT_OPEN`). So the app waits for that answer, closes the Portal that comes with it, and prepares the next one after that. A `ProfileProvider` belongs to one opening and answers for its account, whoever has signed in meanwhile | a first document, an empty browser store, no cookies, and the values of this account |
| The login ends by itself | the same as if the user had signed out, also while the mini app is in front, or while nobody looks | its end |
| The account is deleted | `erase`, and says that it is done only after **an answer without a refusal**. After `NOT_RECORDED` nothing has begun and nobody tries again, so the app has to ask again. After `ERASING_UNFINISHED` the library tries the rest again with the next `prepare` and in the next process | its end |
| A Portal ends by itself | a native text with a button **Open again**. Nothing opens by itself while the user looks at it, because an app that fails can fail each time. What the system took away while nobody looked (`EVICTED`, `RENDERER_GONE`, `HOST_RUNTIME_FAILED`) opens once when the user comes back. Never after `HOST_MEMORY_EXCEEDED`: on Android it ends the Portals of all apps each time. Only the one that has caused it hears this, and the others `HOST_RUNTIME_FAILED` | a first document |
| Android loses the engine | connects a new one, once for all Portals. **If no Portal is open then, nobody tells the host app.** The next `prepare` is refused, and `isClosed` of the engine says why: connect a new one and prepare once more | the same |
| The page hangs | Android: a `WebViewRenderProcessClient` on the WebView hears of it some seconds after a touch. It ends the process, and with it every Portal of this mini app (`RENDERER_GONE`). iOS: nobody hears of it, so there has to be a native way to close the Portal | its end |
| Nothing can be opened: an old WebView, a manifest that cannot be read | a native text. The rest of the screen works | |
| The library cannot tell who has written into the store, or has lost it (`UNVERIFIED_STORE`, `STORE_MISSING` and the like) | a native text. Opening again never helps. `erase` for the mini app always does. It deletes its data for **every** account on the device, so the user is asked first. `erase` for the account is enough only if the record of the store names this account | a first document, and nothing stored |
| The process ends | nothing. The screen that was open opens again where the system restores it (Android) | a first document |

The host app's own WebViews have to answer `onRenderProcessGone`, or `webViewWebContentProcessDidTerminate` on iOS. WebView ends an app that does not. The example has none.

## What is stored

| Data | Where | Room | In a backup of the device |
| --- | --- | --- | --- |
| `storage.*` | a database of the library for each app and account | 1 MiB for an entry, 10 MiB in all | no |
| what the page stores itself (`localStorage`, IndexedDB, caches) | the app's own browser store | the browser's rules | Android: only if the host app does not exclude it. It has to exclude the store **and** the records in `shared_prefs/moonpool-portal-registrations.xml`, both or neither. iOS: both are in it |
| cookies with an expiry | a file of the library for each app | 1 MiB | no |

What must last belongs in `storage.*` or to the mini app's own service. The browser store and the cookies are gone when another account opens the app.

A file of values that is damaged is neither replaced nor deleted: every `storage.*` call fails until the host erases the data of this account. The listener of `DeviceStorage` hears of it each time.

The example keeps the whole list under one key, so a change is stored as a whole. The card and the full screen can both write, so each reads what is stored right before it changes that, and again when
it is seen.

## Who else can write into the store of a mini app

[T28](native-writer-ownership-verification.md#evidence-for-a-host-integration) asks for an audit of the exact host build. A store with an unknown writer is not supported.

| Entry point | The example | In a real host app, look for |
| --- | --- | --- |
| Store and WebView | only `BridgedPortals` opens one. The app has no WebView of its own | Android: `ProfileStore`, `setProfile`, `setDataDirectorySuffix`, `disableWebView`. iOS: `WKWebsiteDataStore(forIdentifier:)`, `allDataStoreIdentifiers`, `remove(forIdentifier:)`. The default store is the host app's own and may be used |
| Cookies and the policy | nobody but the library's gate | `CookieManager` of a `Profile`, `WKHTTPCookieStore` of an identified store |
| Deleting | `erase` only | code that empties `app_webview`, `Library/WebKit` or the app's data as a "clear cache" |
| The view of a Portal | it is added to the screen and gets a color, the size of letters, and a client that ends a hanging page | Android: `addJavascriptInterface`, `addWebMessageListener`, `evaluateJavascript`, another `WebViewClient`, a `WebChromeClient`, `setWebContentsDebuggingEnabled`. iOS: a search through subviews for a `WKWebView`, and with it `addScriptMessageHandler`, `evaluateJavaScript`, `isInspectable`, or another `navigationDelegate` or `uiDelegate` |
| The host app's own login | a client of its own. It shares no object with the library | Android: the library does not use the process-wide `CookieHandler` and `Authenticator`, but it asks the process's `ProxySelector` and leaves out only SOCKS proxies ([T42](android-service-verification.md)). iOS: a proxy that the host gives to its whole process gets the requests of mini apps too, with its password ([T43](ios-service-verification.md)) |

The search has to cover the packages that the app includes, not only its own source: an SDK for advertising, chat or payment can have a WebView and delete data. For those it takes
the built app, **before it was shrunk**. R8 renames, merges and removes what these names stand for, so a search of the release build finds little and proves nothing. Each hit belongs to a class, and
somebody has to say whose that is. On Android [`audit.py`](../examples/android-host/tests/audit.py) lists them for any APK, and counts what was made out of WebView as WebView. In an iOS app the selectors
that its code sends stay readable (`dataStoreForIdentifier:`, `fetchAllDataStoreIdentifiers:`, `removeDataStoreForIdentifier:completionHandler:`). Who sends them is for T58 to show.

## Taking the libraries in

Nothing is published. Until T62 and T63 a host app builds the libraries from a checkout of this repository, and `pnpm run build:native` has to run before, with Node and pnpm.

**Android**

- A composite build (`includeBuild`) of `native/android`, and the project `:guest-bridge`, which brings the others.
- `compileSdk` 37, because of OkHttp 5.5.1. `minSdk` is 31.
- The permission `INTERNET`, a provider of `androidx.startup` and one file of OkHttp ([ADR 0039](adr/0039-fetch-registered-android-images-through-a-checked-native-client.md)). R8
  needs no rules.
- **The review of OkHttp** that [T28](native-http-okhttp-verification.md#decisions) left for here: 5.5.1 is still the newest version on Maven Central (2027-01-02), so nothing newer can
  replace the pinned one today. An app has one version only, and Gradle takes the highest that anybody asks for. So a host app with an older OkHttp gets 5.5.1 for its own
  code too, and one with a newer version gives the library something that no suite has seen. Both have to be tried. A host app that cannot use `compileSdk` 37 cannot
  use the library.
- One process of the app, and one `DeviceStorage` in it.

**iOS**

- The package in `native/ios/GuestBridge`, which brings three others: static libraries with three resource bundles, for iOS 17 and Swift 6.2 tools. The build scripts put the shared bundles
  and their digests into them before. No usage description, no entitlement.
- **The usage descriptions of the host app count for every page in it.** If it has one for the camera, the microphone or speech recognition and the user has never been asked, a page can bring up the question
  of iOS. The page gets nothing, but a "no" holds for the host app too, so ask before the first Portal opens. A page can also ask for the location, and gets it if the user agrees
  ([what the library cannot do](../native/ios/README.md#t52-a-hostile-mini-app)).
- **A host app without `NSCameraUsageDescription` can be ended from a page,** by WebKit's source and [a report that is still open](https://bugs.webkit.org/show_bug.cgi?id=236981): a field for a picture offers
  "Take Photo" on a device with a camera, without a look at that description, and iOS ends an app that uses the camera without it. It takes two taps of the user. No simulator has a camera, so T60 has to try it.
- **Host apps with `WKAppBoundDomains` in their `Info.plist` are not supported.** In such an app WebKit gives its scripts and messages only to pages of the listed addresses, in views that ask
  for the limit ([source](https://github.com/WebKit/WebKit/blob/main/Source/WebKit/UIProcess/WebPageProxy.cpp)). The library does not ask for it. T58 tries what happens.
- No app extension and no second process with the same container.

## Supported versions

Nothing here is a promise of the product. T59, T60 and the maintainer decide that.

| | Needed | Run so far | Not run |
| --- | --- | --- | --- |
| Android | 12 (API 31) | 17, on an emulator | 12 to 16, and every real device (T59) |
| WebView | the library asks for features and not for a version. By Chromium's source the last of them, the message ports of the JavaScript sandbox, came with **143** | 145 | 143, 144 and later ones |
| iOS | 17 | 26.4.1 and 27.3, in the simulator | 17 to 26.3, 26.5 to 27.2, and every real device (T60). **From about 26.5.2 to 27.2 a bug of WebKit lets a page that never returns live on after `close()`**: it overwrites what the next page of its app stores, and keeps the store from being erased or given to the next account until the host app ends ([evidence](ios-ended-page-verification.md)) |
| Host framework | views, UIKit | | Compose, SwiftUI, React Native, Flutter |

By the same source `DELETE_BROWSING_DATA` came with WebView 133, named profiles with 119, and reading scripts from a file with 119. An older WebView is refused before anything opens: the engine
answers `MISSING_FEATURE` or `UNSUPPORTED`, or the opening `UNSUPPORTED` or `BRIDGE_UNSUPPORTED`. The user can update WebView in the store of the device, so the native
text of the host app can say so. iOS has no such refusal: the version of the system decides, and the app cannot be installed on an older one.

## What is missing

Found while a real screen was planned against the interface. The example can do without all of it. A real screen may not, so each one is a question for the day when it is named.

1. **The mini app's service does not learn which user it serves.** `profile.get` gives a display name and nothing else, and the service sees only its own cookie. SPEC §9.4 allows a short-lived
   token that is made for the mini app, but no capability delivers one. Two ways are recorded in [HANDOFF](../HANDOFF.md#open-decisions-maintainers-call-not-made-yet): a one-time proof
   between the two services, or narrow methods of the host such as `orders.list`. Both need a change of SPEC. A screen that shows anything about the user will need one of them.
2. **No start value.** A host app cannot tell a mini app what to show, such as an order or a search, and not even whether it is a card or a full screen.
3. **The mini app can ask its host for one thing only: to be closed.** It cannot ask for a native screen or for the full-screen view of a card. So the button **Open** is native.
4. **No sign that a page is there, or that it failed.** On Android a host app can give its own `PortalWebViewClient` and hear of the first picture. On iOS it cannot. The library does not look whether
   the entry file is in the package. Without it Android shows WebView's error page with the inner address of the mini app, and iOS an empty page.
5. **Back inside a mini app.** On Android the host app has the WebView and its history. On iOS the Portal keeps its WebView to itself, so a mini app of several pages needs a way back of its own.
6. **Before the first picture** a WebView is white. On Android the host app can choose the color. Whether it shows on iOS has to be seen in T58.
7. **Files and dialogs.** An Android page gets no file chooser, and its `alert` does nothing. On iOS a page can let the user choose a file.
8. **A link to a telephone number or an e-mail address ends the Portal.** `links` is asked for `http` and `https` only, so a tapped `tel:` or `mailto:` counts as an attempt to leave.
9. **A preparation cannot be called off** (Android). A host app that changes its user has to queue, as [above](#who-owns-what-and-for-how-long). The example got this wrong at first: the next user
   saw "Your list is not there right now."
10. **A WebView that is turned off looks like any other failure** of the engine (`CONNECTION_FAILED`), so the native text cannot say what to do.
11. **`MoonpoolHostEngine.connect` has no time limit** (Android). If WebView's service never answers, no Portal opens, and the host app cannot call the attempt off. This has not been seen.

None of these is to be built for the example. Most would change SPEC or the public interface, and that is the maintainer's to decide.

## Criteria for T57 and T58

Written before the example, and made stricter after each review. H01 to H14 are for Android, and IH01 to IH14 say the same for iOS. Each runs once with a debug and once with a release build. The screen is read and touched
from outside, by the tree that a screen reader uses, so what the tests find is also there for people who cannot see it.

| Case | Required evidence |
| --- | --- |
| H01 | The example is a build of its own. It names only public parts of the libraries, no code under `native/` or `packages/` was changed for it, and it has no code for tests. R8 shrinks the release build on Android. The report names the versions, the permissions, the providers and the size that the library adds. |
| H02 | First start with an empty device: the native part of the home screen is there before the mini app. Then the card greets the user by name and says that the list is empty. |
| H03 | What is added in the full screen is in the card afterwards. What is ticked off in the card is ticked off in the full screen. Both are there after the process has been killed. Two quick taps on **Open** give one full screen. |
| H04 | **Done**, the native button and Back each close the full screen and nothing else. The card still has a text that was typed there and never stored, so it is the same document. |
| H05 | The offers come from the service, with the picture from its registered address. The service sees the cookie that it has set itself with the second request of the mini app, also after a restart. Without the service, or if something else answers in its place, the list works, and the mini app says that there are no offers now. They come when the service is there again. |
| H06 | The link to the recipe opens in a browser, with exactly its address, also if another app has claimed that address. The mini app is still there when the user comes back, with what was typed. Without a browser its Portal ends. |
| H07 | Signing out closes the Portals. The next user sees an empty list and then their own, and the service gives them a new cookie. The first user finds their list again. A login that ends by itself closes everything too, whatever is in front. If the user changes while the mini app is still opening, only the new one's list appears. After an account has been deleted, nothing of it is on the device and everything of the others is. If the erasing is refused, the app does not say that it is done. |
| H08 | Turning the device, dark mode, another language, another palette and larger letters keep the document with its unsent text, and the page follows each, also one that comes while it opens. With the largest letters and in the smallest window everything can still be reached, what is typed is in sight above the keyboard, and a finger on the card can move the screen. |
| H09 | The app goes to the background and comes back with the same document and its unsent text. If its process was killed meanwhile, Android shows the same screen again, with the list. |
| H10 | The process of the page ends, and on Android the engine too. The card says so and opens again with the button. What ended while nobody looked comes back by itself, also if the engine went after the page. On Android a page that hangs is ended. The list is whole, also if the full screen was still storing when it was closed, and the rest of the screen was never gone. |
| H11 | A manifest that cannot be read and a device without a WebView each give the native text. A store without its record gives another one, and starts anew once the user has said so. The rest of the screen works. What is seen without the entry file is written down. |
| H12 | The host app's own request carries its login, and no request of the mini app does. A mini app that tries to get a login from the service gets no answer, and a login form in it is not offered to a password manager. In the files of the app the login is only in the host app's own. |
| H13 | The audit above, done with the source and with the app before it was shrunk: every call belongs to the library, to androidx.webkit or to a place in the example that is known. |
| H14 | A backup to the cloud and a transfer to a new phone contain neither the store nor its records nor the login, and both contain another file (Android). Nothing of the example is open to other apps besides its first screen. |

How far this fills the evidence that T28 asks for: the order of writes and admissions, an unverified store, a lost policy and the end of Portals during an admission are shown by the suites of T38, T39, T49 and T50. Those of T38
and T39 call `PortalWeb.open` themselves, which `BridgedPortals` uses inside. T28 wants the calls of the actual host app. So for a real one H13 has to be done anew, and the cases have to run in that app.

## When a real host app is named

1. Fill in the right column of the first table. The questions that decide most are 1 to 4 of [what is missing](#what-is-missing).
2. Check its `compileSdk`, `minSdk`, its OkHttp, its processes and `WKAppBoundDomains`, and do the audit.
3. Write its binding if it is not a native app.
4. Run H01 to H14 in that app. Until then T57 and T58 count as done for the example only.
