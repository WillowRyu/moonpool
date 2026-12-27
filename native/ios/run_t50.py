"""Run the T50 scenarios on the owned simulator and export the report.

They run in the bridge app of build_t41.py. Each run installs the app without any data and starts it eight times.
`simctl terminate` ends each process while its screen is open, and four of them while a page stores values, so that
nothing gets a chance to save. The service of T43 runs here, and the owned simulator learns to trust its certificate
authority. Never targets a simulator the record does not own.
"""
from email.utils import formatdate
from hashlib import sha256
import time

from build_t41 import APP, METADATA
from simulator import InstalledApp, requested_run
from t43_services import Fixture, t38_fixture

YEAR = 365 * 24 * 60 * 60
# What the pages of Anna leave in the browser store, and where WebKit keeps it: in one octet for a character or in two.
MARK = sha256(b'mark of anna').hexdigest()[:16]
FORMS = [MARK.encode(), MARK.encode('utf-16-le')]
KINDS = ['LocalStorage', 'IndexedDB', 'CacheStorage', 'FileSystem']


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


def main():
    run = requested_run(__doc__)
    # A run without any data installs the app, so the second one does so too.
    app = InstalledApp(APP, METADATA, 'first')
    app.run = run
    fixture = Fixture([{'id': 'T50', 'steps': list(steps())}])
    app.simctl('keychain', 'add-root-cert', str(t38_fixture.TLS / 'ca.pem'))
    data, counted = app.documents.parent, app.documents / 't50-answered'
    processes = []

    def await_(what, read, seconds=60):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if value := read():
                return value
            time.sleep(0.05)
        raise SystemExit('no ' + what)

    def read(path):
        # A file can go before this reads it.
        try:
            return path.read_bytes()
        except OSError:
            return b''

    def marked():
        """How many stores have the mark on the disk, in each kind of storage."""
        stores = data / 'Library/WebKit' / app.bundle_id / 'WebsiteDataStore'
        found = {file.relative_to(stores).parts for file in stores.rglob('*') if file.is_file() and any(form in read(file) for form in FORMS)}
        return {kind: len({parts[0] for parts in found if kind in parts}) for kind in KINDS}

    def written_down(count):
        """WebKit keeps what pages put into local storage in memory for a moment. The next process shall find it, for `count` apps."""
        def on_disk(report):
            await_('marks on the disk', lambda: min(marked().values()) >= count)
            report['onDisk'] = marked()
        return on_disk

    def answered():
        """How far the page of the last process has counted, as its answers say."""
        return int(read(counted) or 0)

    def while_counting(times):
        def after_some(report):
            before = report['counter'].get('value') or {'count': 0}
            await_('answers', lambda: answered() > before['count'] + 30)
            # Another moment of a change each time.
            time.sleep(0.013 * times)
        return after_some

    def process(name, before_the_end=lambda report: None):
        report = app.collect('t50-report.json', '--task', 't50', '--process', name, '--site', fixture.places['main'],
                             before_the_end=before_the_end)
        if 'error' in report:
            raise SystemExit(f"{name} stopped: {report['error']}")
        seconds.update({f'{name} {stage}': value for stage, value in report.pop('seconds').items()})
        processes.append({'process': name} | report)

    seconds = {}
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
    fixture.close()
    same = {name: processes[0][name] for name in ['run', 'device', 'simulator', 'complete', 'buildMetadata', 'installed']}
    for report in processes:
        if {name: report.pop(name) for name in same} != same:
            raise SystemExit('the device or the app has changed')
    app.export(same | {'processes': processes, 'fixture': {'receipts': fixture.receipts}, 'seconds': seconds}, 'durability')


if __name__ == '__main__':
    main()
