# T56 — A host app, one screen, and what both sides agree on

Date: 2027-01-02 (Asia/Seoul)
Status: a draft, on a branch of its own, with an example app in the place of a real one. The maintainer has not named a real host app yet, so **real-app readiness stays pending**.
T57 and T58 can start with the example. What they show holds for the example alone.
It touches SPEC §9: what a host app hands over, and who can write into the store of a mini app. It changes no rule.
Decision: [ADR 0067](adr/0067-try-the-libraries-in-an-example-host-app.md) (proposed).

## What is selected

| Question of T56 | The example, for now | A real host app |
| --- | --- | --- |
| Repository | this one: `examples/android-host` and `examples/ios-host` | not named |
| Framework | Kotlin with Android's own views, and Swift with UIKit. The libraries hand over a `WebView` and a `UIView`, so no binding is needed. | React Native and Flutter need a binding of their own ([ADR 0025](adr/0025-own-native-kernels-in-private-runtimes.md)), and none exists. Compose and SwiftUI can show such a view with their own means. Nobody has tried it here |
| Screen | the home screen of "Corner", the app of a small shop | one screen that the maintainer names |
| Mini app | "Shopping list", `com.example.shopping`, in `examples/shopping-list` | the one that belongs on that screen |
| Public data | the display name, the language, light or dark, the name and version of the host app | the same or less |
| Providers | a `ProfileProvider` of the app, and `DeviceStorage` of the library | the same. A store of its own only if `DeviceStorage` does not do |
| Services | one HTTPS origin, the shop's | the origins that the mini app needs, and no more |
| Storage needs | a list of up to 200 short names for each account, less than 100 KB | to be measured |
| Lifecycle owner | one `Activity`, or one view controller, for each Portal | the same, or what the framework has for it |
| Updates of the mini app | with the host app. Nothing is loaded later, which is out of scope for v0 | the same |
| Supported versions | [below](#supported-versions) | chosen with T59 and T60 |

The test apps of T36 to T55 look into the libraries and drive their own pages. The example does neither. It is a build of its own, uses the public interface only, and has no code
for tests. It is checked from outside, as a user sees it. So it answers what no suite has asked: is the interface enough for a screen that somebody would use?

## The screen

```text
 Corner                     Mina ▾     native: the title and the account
 120 points                            native: data of the host app, fetched with its own login
 ┌ Shopping list ─────────── Open ┐    native: the frame and the button
 │ Hello Mina, 4 things to buy    │
 │ ○ Bread   ○ Milk   ○ Apples    │    the mini app, as a component of a fixed height
 └────────────────────────────────┘
```

1. The app starts. The native part is there at once, and a native text stands in the card until the mini app has opened.
2. The mini app greets the user by name and shows the first things to buy. Tapping one ticks it off.
3. **Open** shows the same mini app on a screen of its own, with a native bar and a native close button. There the user adds and removes things, and sees today's offers of the
   shop with a picture. A link to a recipe opens in the browser.
4. **Done** in the mini app, the native button and Android's Back all lead home. The card shows what has changed.
5. Somebody else signs in. The card shows their list. The first user finds their own again later.

The page is the same in both places. Nobody tells it where it is shown ([what is missing](#what-is-missing)), so its layout follows its size.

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

- No token, cookie, key, account id or e-mail address, in none of the fields. A mini app can send whatever it knows to any server
  ([what a page can do](../native/android/README.md#t51-a-hostile-mini-app)).
- The address of an avatar is such a field. One that carries a signature or a token is a credential.
- The account goes to `HostAccount` by an id that never changes and never belongs to somebody else. Only its digest is stored, and the mini app never learns it.
- What comes back is foreign text: the `reason` of `portal.close` and the address of a link. Shorten it before it is shown, and open links in a browser only.

## Who owns what, and for how long

| Object | How many | Lives as long as | Owner in the example |
| --- | --- | --- | --- |
| `DeviceStorage`, `PortalWeb` | one each | the process | the `Application`, or an object of the whole iOS app |
| `MoonpoolHostEngine` | one | the process. Android can lose it, and then a new one is connected | the same |
| `BridgedPortals` | one for each engine | its engine | the same |
| `BridgedPortal` and its view | one for each place on the screen | the screen. At the end `close()` is called | the `Activity`, or the view controller |
| the values, the browser store, the cookies of a mini app | one of each for an app and account | until the host erases them. The store and the cookies go when another account opens the app | the library |

| What happens | What the host app does | What the mini app notices |
| --- | --- | --- |
| The screen appears for the first time | Android: `prepare`, and in its answer a new `WebView` and `open`. iOS: `open`, and then it adds the view. | a first document |
| The screen is covered, or the app goes to the background | tells each Portal `PAUSED`: in `onStop`, or in `viewDidDisappear` and when the scene goes to the background | `paused`. It stores what it has not stored yet |
| It is seen again | tells it `RESUMED`. A Portal that has ended meanwhile is opened again | `resumed`. It reads its values again, because another Portal may have changed them |
| The device is turned, the window gets another size, the language, the colors or the size of letters change | keeps the Portal. On Android the `Activity` has to handle these changes itself. Otherwise it is made anew, and the mini app starts again with what it has stored. `notifyEnvironment` for the language and the colors | the same document, and `portal.environmentChanged` |
| Back, or the native close button | closes the Portal and its screen | its end |
| `portal.close` | the same, once | its answer, and then its end |
| Another user signs in | closes every Portal, and then opens the mini app for the new account. An answer to `prepare` or `open` that comes too late is thrown away and its Portal closed | a first document, an empty browser store, no cookies, and the values of this account |
| The account is deleted | `erase`, and says that it is done only after the answer | its end |
| A Portal ends by itself | a native text with a button **Open again**. It opens nothing by itself, because an app that fails can fail each time. Only an `EVICTED` one opens again when it is seen | a first document |
| Android loses the engine | connects a new one, once for all Portals | the same |
| Nothing can be opened: an old WebView, a broken package | a native text. The rest of the screen works | |
| The process ends | nothing. The mini app has stored every change when it was made. The screen that was open opens again where the system restores it (Android) | a first document |

## What is stored

| Data | Where | Room | In a backup of the device |
| --- | --- | --- | --- |
| `storage.*` | a database of the library for each app and account | 1 MiB for an entry, 10 MiB in all | no |
| what the page stores itself (`localStorage`, IndexedDB, caches) | the app's own browser store | the browser's rules | Android: only if the host app does not exclude it. It has to exclude the store **and** the records in `shared_prefs/moonpool-portal-registrations.xml`, both or neither. iOS: both are in it |
| cookies with an expiry | a file of the library for each app | 1 MiB | no |

What must last belongs in `storage.*` or to the mini app's own service. The browser store and the cookies are gone when another account opens the app.

The example keeps the whole list under one key, so a change is stored as a whole. The card and the full screen can both write, and the last one counts. Only one of them is
seen at a time, and it reads the list again when it is.

## Who else can write into the store of a mini app

[T28](native-writer-ownership-verification.md#evidence-for-a-host-integration) asks for an audit of the exact host build. A store with an unknown writer is not supported.

| Entry point | The example | In a real host app, look for |
| --- | --- | --- |
| Store and WebView | only `BridgedPortals` opens one. The app has no WebView of its own | Android: `ProfileStore`, `setProfile`, `setDataDirectorySuffix`, `disableWebView`. iOS: `WKWebsiteDataStore(forIdentifier:)`, `allDataStoreIdentifiers`, `remove(forIdentifier:)`. The default store is the host app's own and may be used |
| Cookies and the policy | nobody but the library's gate | `CookieManager` of a `Profile`, `WKHTTPCookieStore` of an identified store |
| Deleting | `erase` only | code that empties `app_webview`, `Library/WebKit` or the app's data as a "clear cache" |
| The view of a Portal | it is added to the screen, and nothing else | `addJavascriptInterface`, `addWebMessageListener`, `evaluateJavascript`, another `WebViewClient`, `setWebContentsDebuggingEnabled`, `isInspectable`, a search through subviews for a `WKWebView` |
| The host app's own login | a client of its own. It shares no object with the library | the process-wide `CookieHandler`, `Authenticator` and proxies are not used by the library ([T42](android-service-verification.md), [T43](ios-service-verification.md)) |

The search has to cover the packages that the app includes, not only its own source: an SDK for advertising, chat or payment can have a WebView and delete data. For those it takes
the names in the built app.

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
- **Host apps with `WKAppBoundDomains` in their `Info.plist` are not supported.** In such an app WebKit gives its scripts and messages only to pages of the listed addresses, in views that ask
  for the limit ([source](https://github.com/WebKit/WebKit/blob/main/Source/WebKit/UIProcess/WebPageProxy.cpp)). The library does not ask for it. T58 tries what happens.
- No app extension and no second process with the same container.

## Supported versions

Nothing here is a promise of the product. T59, T60 and the maintainer decide that.

| | Needed | Run so far | Not run |
| --- | --- | --- | --- |
| Android | 12 (API 31) | 17, on an emulator | 12 to 16, and every real device (T59) |
| WebView | the library asks for features and not for a version. By Chromium's source the last of them, the message ports of the JavaScript sandbox, came with **143** | 145 | 143, 144 and later ones |
| iOS | 17 | 26.4.1 and 27.3, in the simulator | 17 to 26.3, and every real device (T60) |
| Host framework | views, UIKit | | Compose, SwiftUI, React Native, Flutter |

By the same source `DELETE_BROWSING_DATA` came with WebView 133, named profiles with 119, and reading scripts from a file with 119. An older WebView is refused before anything opens: the engine
answers `MISSING_FEATURE` or `UNSUPPORTED`, or the opening `UNSUPPORTED` or `BRIDGE_UNSUPPORTED`. The user can update WebView in the store of the device, so the native
text of the host app can say so.

## What is missing

Found while a real screen was planned against the interface. The example can do without all of it. A real screen may not, so each one is a question for the day when it is named.

1. **The mini app's service does not learn which user it serves.** `profile.get` gives a display name and nothing else, and the service sees only its own cookie. SPEC §9.4 allows a short-lived
   token that is made for the mini app, but no capability delivers one. Two ways are recorded in [HANDOFF](../HANDOFF.md#open-decisions-maintainers-call-not-made-yet): a one-time proof
   between the two services, or narrow methods of the host such as `orders.list`. Both need a change of SPEC. A screen that shows anything about the user will need one of them.
2. **No start value.** A host app cannot tell a mini app what to show, such as an order or a search, and not even whether it is a card or a full screen.
3. **The mini app can ask its host for one thing only: to be closed.** It cannot ask for a native screen or for the full-screen view of a card. So the button **Open** is native.
4. **No sign that a page is there, or that it failed.** On Android a host app can give its own `PortalWebViewClient` and hear of the first picture. On iOS it cannot. A package
   without its entry file shows an empty page.
5. **Back inside a mini app.** On Android the host app has the WebView and its history. On iOS the Portal keeps its WebView to itself, so a mini app of several pages needs a way back of its own.
6. **Before the first picture** a WebView is white. On Android the host app can choose the color. Whether it shows on iOS has to be seen in T58.
7. **Files and dialogs.** An Android page gets no file chooser, and its `alert` does nothing. On iOS a page can let the user choose a file.

None of these is to be built for the example. Most would change SPEC or the public interface, and that is the maintainer's to decide.

## Criteria for T57 and T58

Written before the example. H01 to H14 are for Android, and IH01 to IH14 say the same for iOS. Each runs once with a debug and once with a release build. The screen is read and touched
from outside, by the tree that a screen reader uses, so what the tests find is also there for people who cannot see it.

| Case | Required evidence |
| --- | --- |
| H01 | The example is a build of its own. It names only public parts of the libraries, nothing under `native/` was changed for it, and it has no code for tests. R8 shrinks the release build on Android. The report names the versions, the permissions, the providers and the size that the library adds. |
| H02 | First start with an empty device: the native part of the home screen is there before the mini app. Then the card greets the user by name and says that the list is empty. |
| H03 | What is added in the full screen is in the card afterwards. What is ticked off in the card is ticked off in the full screen. Both are there after the process has been killed. |
| H04 | **Done**, the native button and Back each close the full screen and nothing else. The card has the document that it had before. |
| H05 | The offers come from the service, with the picture from its registered address. The service sees the cookie that it has set itself with the second request of the mini app, also after a restart. Without the service the list works, and the mini app says that there are no offers now. |
| H06 | The link to the recipe opens in a browser, with exactly its address. The mini app is still there when the user comes back. |
| H07 | Signing out closes the Portals. The next user sees an empty list and then their own, and the service gives them a new cookie. The first user finds their list again. After an account has been deleted, nothing of it is on the device. |
| H08 | Turning the device, dark mode and another language keep the document, its unsent text and its Portal, and the page follows each. With the largest letters and in the smallest window everything can still be reached. |
| H09 | The app goes to the background and comes back with the same document. If its process was killed meanwhile, Android shows the same screen again, with the list. |
| H10 | The process of the page ends, and on Android the engine too. The card says so and opens again with the button. The list is whole, and the rest of the screen was never gone. |
| H11 | A broken package and a WebView without a needed feature each give the native text. The rest of the screen works. |
| H12 | The host app's own request carries its login, and no request of the mini app does, although both ask the same service. In the files of the app the login is only in the host app's own. |
| H13 | The audit above, done with the source and with the built app: no writer besides the library. |
| H14 | A backup contains neither the store nor its records (Android). Nothing of the example is open to other apps besides its first screen. |

How far this fills the evidence that T28 asks for: the order of writes and admissions, an unverified store, a lost policy and the end of Portals during an admission are shown by the suites of T38, T39, T49 and T50, with
the same calls that the example makes. For a real host app H13 has to be done anew, and the cases have to run in that app.

## When a real host app is named

1. Fill in the right column of the first table. The questions that decide most are 1 to 4 of [what is missing](#what-is-missing).
2. Check its `compileSdk`, `minSdk`, its OkHttp, its processes and `WKAppBoundDomains`, and do the audit.
3. Write its binding if it is not a native app.
4. Run H01 to H14 in that app. Until then T57 and T58 count as done for the example only.
