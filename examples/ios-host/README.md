# Corner, an example host app for iOS

The app of a small shop. Its first screen has a card with a shopping list, and that list is a [mini app](../shopping-list): a web page that Moonpool keeps apart from the app. **Open**
shows the same mini app on a screen of its own.

It stands in for a real host app until the maintainer names one (T58). So it is a project of its own, uses the public interface of the libraries only, and has no code for tests. What the
host app and the mini app owe each other is in the [contract](../../docs/host-integration-contract.md). The [same app for Android](../android-host) has the same mini app and the same service.

## Where to look

| File | What it shows |
| --- | --- |
| [`MiniApps.swift`](Corner/MiniApps.swift) | what a host app needs once: the registration of the mini app, storage, links, the engine, one opening after the other, deleting |
| [`MiniAppView.swift`](Corner/MiniAppView.swift) | a place on a screen for a mini app: when it opens and ends, and what is there while it is not |
| [`HomeScreen.swift`](Corner/HomeScreen.swift), [`ListScreen.swift`](Corner/ListScreen.swift) | the mini app as a card among native parts, and on a whole screen |
| [`Shop.swift`](Corner/Shop.swift) | the app's own login, in the keychain. The shop's service has another origin for it than the one that the mini app may ask |
| [`CornerApp.swift`](Corner/CornerApp.swift) | signing out wherever the user is, and the screen that comes back after iOS has ended the app |

## Run it

It is for iPhones with iOS 17 or later. It needs a Mac with Xcode, which has to know Swift 6.2 (this was made with Xcode 27.0), a simulator, and Node, pnpm, Python 3.9 and `openssl`. From the root of the
repository:

```bash
pnpm install
python3 examples/ios-host/prepare.py              # what Git does not have: the shared scripts, their digests, and a list of domains
python3 examples/shop-service/service.py          # leave it running
xcrun simctl keychain booted add-root-cert examples/shop-service/local/res/raw/shop_ca.pem
open examples/ios-host/Corner.xcodeproj
```

The app asks `localhost`, so it runs in a simulator and not on a device. The simulator trusts the certificates of [that service](../shop-service/service.py) after the fourth line. Its keys are made on
your computer and are not in the repository, so take a simulator for this that you use for nothing else.

## Check it

The checks use the app as people do. They read the screen as a screen reader does and touch what it finds, and the app knows nothing of them. They delete the data of the app and empty the keychain of
the simulator, so take one that nobody needs, and boot no other one meanwhile.

```bash
python3 examples/ios-host/tests/run_t58.py --device <udid> --build debug
python3 examples/ios-host/tests/run_t58.py --device <udid> --build release
python3 examples/ios-host/tests/verify_t58.py
```

`run_t58.py` builds the app, uses it for about nine minutes and writes down what was seen. `verify_t58.py` judges it. The criteria IH01 to IH14 are in the [contract](../../docs/host-integration-contract.md#criteria-for-t57-and-t58).
