"""Run the T51 security scenarios on the owned emulator and export the report.

The app, its build record, the device and the two builds are those of run_t40.py. Each run clears the app's data.
While the app runs, this script looks from outside for a debugging socket of its web views, and afterwards for
the private texts of the failing host in the log of the device.
"""
import re

from run_t40 import PACKAGE, collect, main

PRIVATE = 't51-private-text'


def collect_all(adb, run, ports):
    sockets = set()

    def look(adb):
        process = adb('shell', 'pidof', PACKAGE, check=False).stdout.strip()
        if process:
            names = re.findall(r'@(\S+)', adb('shell', 'su', '0', 'cat', '/proc/net/unix').stdout)
            sockets.update(name.replace(process, 'PID') for name in names if process in name)

    adb('logcat', '-c')
    report = collect(adb, 't51', run, ports, look)
    lines = adb('logcat', '-d', '-v', 'brief').stdout.splitlines()
    report['sockets'] = sorted(sockets)
    report['logged'] = sorted({re.sub(r'\(\s*\d+\)', '', line) for line in lines if PRIVATE in line})
    report['image'] = adb('shell', 'getprop', 'ro.build.type').stdout.strip()
    report['runAs'] = adb('shell', 'run-as', PACKAGE, 'id', '-un', check=False).returncode == 0
    return report


if __name__ == '__main__':
    main('t51', 'security', __doc__, collect_all=collect_all)
