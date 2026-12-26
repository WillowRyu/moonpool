# What stays of a page after its Portal has ended (iOS)

The maintainer's check before T45, requested on 2026-12-23
([plan](../../docs/native-implementation-plan.md), "Before T45"). T39 had found that on an iOS 27.0
simulator a page whose script never returns keeps its process after its Portal has ended. Research only:
no library source, protocol or acceptance criterion changes here.

## Retained result

Read the [verification report](../../docs/ios-ended-page-verification.md).

## Criteria written before collection

An exploration on 2026-12-24 had already shown the difference between iOS 26.4.1 and 27.0. These criteria
were written after it and before the retained runs. iOS 27.3 was measured afterwards, with the same app and
the same criteria.

The app uses the real `PortalWeb` library. Each case starts a new host process and a mini app of its own,
lets the page run for more than a second, and closes the Portal. `run_probe.py` then reads the page's
process from outside with `ps`, and opens the app's next page to see what it finds in the shared store.

| Case | The page | What is recorded after the end |
| --- | --- | --- |
| `returning` | returns after every beat | control: process, store, removal of the store |
| `slow` | returns after five seconds | when its process ends |
| `leaving` | hangs only when it is closed | process, writes |
| `stuck` | never returns | process after 35 seconds, writes, what reaches the host and a server, the host's end |
| `holding` | never returns, with a lock and an unfinished transaction | whether the next page gets the lock and can write |
| `several` | five Portals with such a page, one after another | processes, processor, memory, opening time |
| `cleared` | never returns; the host then deletes the app's data | whether the data comes back |
| `removed` | never returns; the host then removes the app's store | the answer now, and in the next host process |
| `background` | never returns; the host app leaves the front | processor use, beside that of a hung page that is still open |
| `ways` | never returns | whether something that the host does before it closes the Portal ends the page |

A page **ends** if its process is gone within three seconds, and **stays** if it is not. It **still writes** if
its counter grows while the next page watches for two seconds. The background question counts as answered
only if the system stops the hung page that is still open: if that one goes on, the simulator says nothing
about an iPhone.

Findings do not fail verification. Missing controls do: every page must have run before its end, the
library must have let go of every WebView, the returning page must end at once and leave a store that the
next page can use and the host can remove, a private WebKit call must be able to end the hung page, every
page must end with the host, and the host must be the same process after its return.

## Reproduce

Needs Xcode 27 and a booted simulator whose name starts with "Moonpool ". The probe installs its own app
there and removes it at the end. A complete collection takes three to six minutes for each version, and
versions can run at the same time.

```sh
python3 -B build_probe.py
python3 -u -B run_probe.py --udid <simulator>                # writes results/ios-<version>.json
python3 -u -B run_probe.py --udid <simulator> --case stuck   # single cases, into local-results/
python3 -B verify_results.py
```

The probe's app was built with the library of commit 5f06012. It does not build with the one since T45, whose
bridge interface is another.

## On an iPhone

`phone.swiftpm` is a second app, for the part of the check that only an iPhone can answer. Nobody can look at the
processes of an iPhone from outside, so this app runs `returning`, `slow`, `leaving`, `stuck`, `several` and `background` by
itself. It asks the kernel whether a page's process is there, and its pages write down in which seconds they ran.
It also tries one way out of a package for each place that hears of them (T45). It uses the current library.

```sh
python3 -B run_phone.py --simulator <simulator> --away 20      # only shows that the app works; into local-results/
python3 -B run_phone.py --phone <device> --team <team>         # writes results/phone-<version>.json
```

The second command needs a connected iPhone in developer mode that trusts the Mac. It lets Xcode sign the app with the
given team, which can register the app's id and the iPhone there. It removes the app at the end.

## Limits

The retained runs are from simulators. A simulator runs the system's own WebKit but not its limits on processor, memory and
background time. One Mac, one small page. The probe reads the process number of a page through a private
key and uses one private call as a control; neither belongs in a host app.
