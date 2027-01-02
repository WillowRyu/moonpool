# Corner, an example host app for Android

The app of a small shop. Its home screen has a card with a shopping list, and that list is a [mini app](../shopping-list): a web page that Moonpool keeps apart from the app. **Open**
shows the same mini app on a screen of its own.

It stands in for a real host app until the maintainer names one (T57). So it is a build of its own, uses the public interface of the libraries only, and has no code for tests. What the
host app and the mini app owe each other is in the [contract](../../docs/host-integration-contract.md).

## Where to look

| File | What it shows |
| --- | --- |
| [`MiniApps.kt`](src/main/kotlin/com/example/corner/MiniApps.kt) | what a host app needs once: the registration of the mini app, storage, links, the engine and a new one after Android has taken it away, one preparation after the other, deleting |
| [`MiniAppView.kt`](src/main/kotlin/com/example/corner/MiniAppView.kt) | a place on a screen for a mini app: when it opens and ends, what is there while it is not, a page that hangs, a page that no password manager fills in, and the place that has to stay in sight while the user types |
| [`HomeActivity.kt`](src/main/kotlin/com/example/corner/HomeActivity.kt), [`ListActivity.kt`](src/main/kotlin/com/example/corner/ListActivity.kt) | the mini app as a card among native parts, and on a whole screen |
| [`Shop.kt`](src/main/kotlin/com/example/corner/Shop.kt) | the app's own login. The shop's service has another origin for it than the one that the mini app may ask |
| [`AndroidManifest.xml`](src/main/AndroidManifest.xml), [`data_extraction_rules.xml`](src/main/res/xml/data_extraction_rules.xml) | the changes that a screen handles itself so that its page stays, and what must not be in a backup |

## Run it

It needs an emulator with Android 12 or later and WebView 143 or later, and on the computer Node, pnpm, a JDK, the Android SDK (platform 37, build tools 36.0.0), Python 3.9 and `openssl`.
From the root of the repository:

```bash
pnpm install && pnpm run build:native
python3 examples/shop-service/service.py          # leave it running. It makes its certificate before the first build
adb reverse tcp:47443 tcp:47443 && adb reverse tcp:47444 tcp:47444
native/android/gradlew -p examples/android-host installDebug
```

The app trusts the certificates of [that service](../shop-service/service.py) for `localhost` and for nothing else. The keys are made on your computer and are not in the repository.

## Check it

The checks use the app as people do. They read the screen as a screen reader does and touch what it finds, and the app knows nothing of them. They need an emulator without Google's
store, because they end processes and read files with its root account. They delete the data of the app, so take an emulator that nobody needs.

```bash
python3 examples/android-host/tests/run_t57.py --device emulator-5554 --build debug
python3 examples/android-host/tests/run_t57.py --device emulator-5554 --build release
python3 examples/android-host/tests/verify_t57.py
```

`run_t57.py` builds the app, uses it for about eight minutes and writes down what was seen. `verify_t57.py` judges it. The criteria H01 to H14 are in the [contract](../../docs/host-integration-contract.md#criteria-for-t57-and-t58).
