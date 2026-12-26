"""Run the T47 process scenarios on the owned simulator and export the report.

They run in the bridge app of build_t41.py, and the two runs differ as in
run_t41.py. An app cannot go to the background or come back by itself, so this
script opens Settings and then the app again when the app asks for it with a
file. Never targets a simulator the record does not own.
"""
import threading

from build_t41 import APP, METADATA
from simulator import InstalledApp, requested_run


def follow(app, done):
    """Opens another app, or this one again, once for each file that asks for it."""
    ways = {'t47-leave': 'com.apple.Preferences', 't47-return': app.bundle_id}
    while not done.wait(0.1):
        for name, bundle_id in ways.items():
            if (app.documents / name).exists():
                (app.documents / name).unlink()
                app.simctl('launch', bundle_id)


def main():
    app = InstalledApp(APP, METADATA, requested_run(__doc__))
    done = threading.Event()
    follower = threading.Thread(target=follow, args=(app, done), daemon=True)
    follower.start()
    try:
        report = app.collect('t47-report.json', '--task', 't47')
    finally:
        done.set()
        follower.join()
    app.simctl('terminate', 'com.apple.Preferences', check=False)
    app.export(report, 'processes')


if __name__ == '__main__':
    main()
