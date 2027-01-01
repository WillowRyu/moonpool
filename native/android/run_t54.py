"""Run the T54 scenarios of open and hidden Portals on the owned emulator and export the report.

The app, its build record, the device and the two runs are those of run_t40.py.
"""
import time

from run_t40 import PACKAGE, main
from run_t46 import show


def trim(adb, level):
    """The system tells the app that memory is short, or something that only sounds like it."""
    adb('shell', 'am', 'send-trim-memory', PACKAGE, level)


def scores(adb, state):
    """
    How soon the system would end the processes of WebView's pages. The app in front has 0, what it needs has 1, and the
    one with the highest number goes first. WebView can lower the rank of a hidden page with a delay.
    """
    def read():
        rows = [row.split(None, 1) for row in adb('shell', 'ps', '-A', '-o', 'PID,ARGS').stdout.splitlines()]
        pages = [row[0] for row in rows if 'sandboxed_process' in row[-1] and 'js_sandbox' not in row[-1].lower()]
        found = adb('shell', 'su', '0', 'cat', *[f'/proc/{page}/oom_score_adj' for page in pages], check=False) if pages else None
        return sorted(int(score) for score in found.stdout.split()) if found else []

    def is_wanted(seen):
        if state == 'warm':
            return not seen
        return seen and (min(seen) >= 900 if state == 'hidden' else max(seen) <= 1)

    start = time.monotonic()
    while not is_wanted(seen := read()) and time.monotonic() < start + 40:
        time.sleep(0.2)
    return {'scores': seen, 'seconds': round(time.monotonic() - start)}


if __name__ == '__main__':
    main('t54', 'pool', __doc__, helpers={'show': show, 'trim': trim, 'scores': scores})
