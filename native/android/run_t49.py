"""Run the T49 scenarios on the owned emulator and export the report.

The app, its build record and the device are those of run_t40.py. Each run clears the app's data and starts the app
eight times. `am force-stop` ends each process while its screen is open, and four of them while a page stores
values, so that nothing gets a chance to save. The service of t42_fixture.py runs here.
"""
from email.utils import formatdate
from hashlib import sha256
import re
import time

from run_t40 import PACKAGE, collect, main
from t42_fixture import Fixture

# Where WebView writes down its Profiles.
STATE = 'app_webview/pref_store'
LOG = 'MoonpoolT49'
YEAR = 365 * 24 * 60 * 60
# What the pages of Anna leave in the browser store, and where WebView keeps it. LevelDB compresses its tables, so
# that a word can be in pieces there. A digest is in one piece.
MARK = sha256(b'mark of anna').hexdigest()[:16]
KINDS = ['Local Storage', 'IndexedDB', 'CacheStorage', 'File System']


def steps():
    """The service: a sign-in for each account, one short cookie, and requests that only tell what they carried."""
    expires = formatdate(time.time() + YEAR // 2, usegmt=True)
    for name in ['anna', 'ben', 'nobody', 'none']:
        yield {'request': f'signIn-{name}', 'serve': {'cookies': [
            f'sid=secret-{name}; Path=/; Secure; HttpOnly; Max-Age={YEAR}',
            f'theme={name}; Path=/shop; Secure; SameSite=Strict; Expires={expires}',
            f'seen={name}; Path=/; Secure']}}
    yield {'request': 'soon', 'serve': {'cookies': ['soon=1; Path=/; Secure; Max-Age=10']}}
    for name in ['look', 'signedIn', 'withSoon', 'afterReset', 'never']:
        yield {'request': name}


def collect_all(adb, run, ports):
    def inside(*command):
        """What a command prints that runs as the app, in its data directory."""
        return adb('exec-out', 'run-as', PACKAGE, *command, check=False).stdout

    def await_(what, read, seconds=60):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if value := read():
                return value
            time.sleep(0.1)
        raise SystemExit('no ' + what)

    def marked():
        """How many Profiles have the mark on the disk, in each kind of storage."""
        files = inside('grep', '-rlF', MARK, 'app_webview').splitlines()
        return {kind: len({name.split('/')[1] for name in files if f'/{kind}/' in name}) for kind in KINDS}

    def written_down(count):
        """
        WebView keeps new Profiles, and what pages put into local storage, in memory for some seconds. The next
        process shall find both, for `count` apps.
        """
        def on_disk(report):
            await_('list of Profiles', lambda: len(set(re.findall('moonpool-v1-[a-z2-7]+', inside('cat', STATE)))) >= count)
            await_('marks on the disk', lambda: min(marked().values()) >= count)
            report['onDisk'] = marked()
        return on_disk

    def answered():
        """How far the page of the last process has counted, as its answers say."""
        lines = adb('logcat', '-d', '-s', f'{LOG}:I').stdout.splitlines()
        return max([int(line.rsplit(' ', 1)[1]) for line in lines if ': answered ' in line], default=0)

    def while_counting(times):
        def after_some(report):
            before = report['counter']['value'] or {'count': 0}
            await_('answers', lambda: answered() > before['count'] + 30)
            # Another moment of a change each time.
            time.sleep(0.013 * times)
        return after_some

    processes = []

    def process(name, before_the_end=lambda report: None):
        report = collect(adb, f't49-{name}', run, ports)
        if 'error' in report:
            raise SystemExit(f"{name} stopped at {report['error']['stage']}: {report['error']['message']}")
        before_the_end(report)
        adb('shell', 'am', 'force-stop', PACKAGE)
        processes.append({'process': name} | report)

    adb('logcat', '-c')
    process('store', written_down(3))
    stored = time.monotonic()
    for times in range(4):
        process('count', while_counting(times))
        processes[-1]['answered'] = answered()
    # The cookie for ten seconds has to be over.
    time.sleep(max(0, stored + 11 - time.monotonic()))
    process('accounts', written_down(3))
    process('erase', written_down(4))
    process('repair')
    same = {name: processes[0][name] for name in ['device', 'features', 'complete']}
    if any({name: report[name] for name in same} != same for report in processes):
        raise SystemExit('the device has changed')
    return {'run': run} | same | {'processes': processes}


if __name__ == '__main__':
    main('t49', 'durability', __doc__, Fixture([{'id': 'T49', 'steps': list(steps())}]), collect_all=collect_all)
