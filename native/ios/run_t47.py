"""Run the T47 process scenarios on the owned simulator and export the report.

They run in the bridge app of build_t41.py, and the two runs differ as in
run_t41.py. An app cannot go to the background or come back by itself, so this
script opens Settings and then the app again when the app asks for it with a
file. Nor can an app do anything while it is suspended, so this script then ends
the process of a page that the app has named. Never targets a simulator the
record does not own.
"""
import os
import signal
import subprocess
import threading
import time

from build_t41 import APP, METADATA
from simulator import InstalledApp, requested_run


SETTINGS = 'com.apple.Preferences'


def end_page(process):
    """Ends the process of a simulator's page as the system does when it needs the memory."""
    command = subprocess.run(['ps', '-o', 'command=', '-p', str(process)], capture_output=True, text=True).stdout
    if 'CoreSimulator' in command and 'com.apple.WebKit.WebContent' in command:
        os.kill(process, signal.SIGKILL)


def follow(app, done):
    """Opens another app, or this one again, once for each file that asks for it."""
    ways = {'t47-leave': SETTINGS, 't47-return': app.bundle_id, 't47-suspend': SETTINGS}
    while not done.wait(0.1):
        for name, bundle_id in ways.items():
            if (app.documents / name).exists():
                asked = (app.documents / name).read_text(encoding='utf-8')
                (app.documents / name).unlink()
                app.simctl('launch', bundle_id)
                if asked:
                    time.sleep(8)  # The system suspends the app some seconds after it has left.
                    end_page(int(asked))
                    time.sleep(1)
                    app.simctl('launch', app.bundle_id)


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
    app.simctl('terminate', SETTINGS, check=False)
    app.export(report, 'processes')


if __name__ == '__main__':
    main()
