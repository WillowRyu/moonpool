"""Run the T51 security scenarios on the owned emulator and export the report.

The app, its build record, the device and the two builds are those of run_t40.py. Each run clears the app's data.
While a Portal is open, this script looks from outside for a debugging socket of its WebView, and afterwards for
the private texts of the failing host in the log of the device.
"""
import re

from run_t40 import PACKAGE, collect, main

PRIVATE = 't51-private-text'


def sockets(adb, _):
    """The sockets that have the number of the app's process in their names."""
    process = adb('shell', 'pidof', PACKAGE).stdout.strip()
    names = re.findall(r'@(\S+)', adb('shell', 'su', '0', 'cat', '/proc/net/unix').stdout)
    return sorted({name.replace(process, 'PID') for name in names if process in name})


def collect_all(adb, run, ports):
    adb('logcat', '-c')
    report = collect(adb, 't51', run, ports, {'sockets': sockets})
    lines = adb('logcat', '-d', '-v', 'brief').stdout.splitlines()
    report['sockets'] = report.pop('asked')['sockets']
    report['logged'] = sorted({re.sub(r'\(\s*\d+\)', '', line) for line in lines if PRIVATE in line})
    report['image'] = adb('shell', 'getprop', 'ro.build.type').stdout.strip()
    report['runAs'] = adb('shell', 'run-as', PACKAGE, 'id', '-un', check=False).returncode == 0
    return report


if __name__ == '__main__':
    main('t51', 'security', __doc__, collect_all=collect_all)
