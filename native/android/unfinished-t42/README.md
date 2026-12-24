# Temporary helpers for the unfinished part of T42

These scripts checked the native cookie and HTTP services while they were written.
They are here only so that T42 part 2 can go on from another machine.
**Delete this folder before T42 is merged.** Nothing else uses it and no report
pins it.

| File | What it does |
| --- | --- |
| `desk.py`, `Main.kt` | Compiles `native-http` and `ServiceCases.kt` for the desktop JVM, runs `t42-services.json` against the fixture and checks the outcomes and receipts with `verify_t42_services.py`. About half a minute. `desk.py C06` runs only the cases whose id starts that way. |
| `defects.py` | Plants 83 defects, each into its own copy of the service code, and runs the cases on every copy. `defects.py 17 40` runs two of them. |
| `compact.py` | Writes `t42-services.json` in its layout again, after a script has changed it. |
| `failures.py` | Lists every failed check of one device report. `verify_t42_services.py` stops at the first. |
| `on_emulator.sh`, `on_simulator.sh` | Boot the owned device without a window, run the given commands and always shut it down. |

`desk.py` needs `okhttp-jvm-5.5.1.jar`, which the Android build does not download:
it looks for the one in `experiments/native-cookie-parser-comparison/local-results/deps`,
and the README of that experiment says how to get it.
The other two libraries come from the Gradle cache after a build of the app.
