"""Run the T54 scenarios of hostile mini apps and of the first start on the owned emulator and export the report.

The app, its build record and the device are those of run_t40.py. Each run clears the app's data. One process has the
hostile mini apps, and each start has a process of its own. The service of t42_fixture.py runs here.
"""
import re

from run_t40 import PACKAGE, collect, main
from t42_fixture import Fixture

# The longest bodies that fit into a text of a page (SPEC section 4.8.1), and the longest answers that a service can give
# or that fit into a text to the page (SPEC section 6.5). Each letter takes another way: it has one, three or four octets,
# or it is longer in JSON. The mixed answer needs two octets for each letter in the host app, and has nearly the most letters.
REQUESTS = {'plain': 'a' * 4_194_000, 'korean': '가' * 4_194_000, 'pairs': '😀' * 2_097_000, 'quotes': '"' * 2_097_000,
            'controls': '\x01' * 699_000}
ANSWERS = {'plain': 'a' * 2_097_152, 'korean': '가' * 699_050, 'pairs': '😀' * 524_288, 'quotes': '"' * 2_096_900,
           'controls': '\x01' * 698_000, 'mixed': ('a' * 8_188 + '가') * 256}
# The header of a response has room for 262,144 octets. Three of them give a domain 180 of the longest cookies, whose
# letters are two in JSON. The others have as many parts of one kind as there is room for.
HEADERS = {f'cookies-{part}': [['Set-Cookie', f'n{part}-{number}=' + '"' * 4_000] for number in range(60)] for part in range(3)} | {
    'many-cookies': [['Set-Cookie', ','.join(f'{chr(97 + number % 26)}=' for number in range(87_000))]],
    'many-attributes': [['Set-Cookie', 'a=' + ';b' * 130_000]],
    'many-fields': [['Set-Cookie', 'a=']] * 14_000,
    'many-codings': [['Content-Encoding', ',' * 261_000]],
}
STARTS = 5


def service():
    for name, body in ANSWERS.items():
        yield {'request': name, 'serve': {'body': body}}
    for name in REQUESTS:
        yield {'request': 'request-' + name}
    for name, headers in HEADERS.items():
        yield {'request': name, 'serve': {'headers': headers}}


def kernels(adb, _):
    """The most memory that the process of all kernels has had since the last question, in megabytes."""
    rows = [row.split(None, 1) for row in adb('shell', 'ps', '-A', '-o', 'PID,ARGS').stdout.splitlines()]
    pid, = [row[0] for row in rows if 'js_sandbox' in row[-1].lower()]
    status = adb('shell', 'su', '0', 'cat', f'/proc/{pid}/status').stdout
    # The system counts anew from here on.
    adb('shell', f"su 0 sh -c 'echo 5 > /proc/{pid}/clear_refs'")
    return int(re.search(r'VmHWM:\s+(\d+)', status)[1]) / 1024


def collect_all(adb, run, ports):
    def process(task):
        report = collect(adb, task, run, ports, {'kernels': kernels})
        if 'error' in report:
            raise SystemExit(f"{task} stopped at {report['error']['stage']}: {report['error']['message']}")
        adb('shell', 'am', 'force-stop', PACKAGE)
        return report

    # This one also makes the store of the mini app that starts.
    report = process('t54-load')
    report['starts'] = {'cold': [], 'warm': []}
    for _ in range(STARTS):
        for kind, starts in report['starts'].items():
            starts.append(process('t54-' + kind)['start'])
    return report


if __name__ == '__main__':
    main('t54-load', 'load', __doc__, Fixture([{'id': 'load', 'steps': list(service())}]), collect_all=collect_all)
