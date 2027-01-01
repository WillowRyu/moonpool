"""Verify retained T49 reports against the README criteria D01-D16.

Usage: python3 native/android/verify_t49.py [results-directory]
Reads durability-first.json and durability-repeat.json. What each guest may find comes from a model of the rules
here, not from the reports. Run `pnpm run build:native` first: D01 compares both packaged bundles.
"""
from hashlib import sha256
from pathlib import Path
import base64
import json
import sys

import verify_t40 as bridge
from verify_t40 import ROOT, require
from verify_t42 import VECTORS, digest, json_string
from verify_t42_services import error

A, B, C, LOST = (f'com.example.kept.{name}' for name in ['a', 'b', 'c', 'lost'])
KINDS = ['localStorage', 'indexedDB', 'cache', 'file']
ERASED, UNFINISHED, TAKEN, UNPREPARED = 'DATA_ERASED', 'ERASING_UNFINISHED', 'OTHER_ACCOUNT_OPEN', 'STORE_NOT_PREPARED'
PROCESSES = ['store', 'count', 'count', 'count', 'count', 'accounts', 'erase', 'repair']
DONE = {'value': {}}
FULL = {'name': 'MoonpoolError', 'code': -32007, 'message': 'there is no room for this change', 'data': {'reason': 'storageFull'}}


def name_of(text):
    return sha256(text.encode()).hexdigest()


def key_of(account):
    """What the library records of an account. `nobody` stands for a host app without accounts."""
    return 'none' if account == 'nobody' else base64.b32encode(sha256(account.encode()).digest()).decode().rstrip('=').lower()


class Model:
    """
    What the apps may still have, as SPEC sections 6.3 and 8.2 and ADR 0054 say, and the requests that the service has
    received. Every visit is checked against it, in the order in which the device made them.
    """

    def __init__(self, receipts, label):
        self.receipts = iter(receipts)
        self.label = label
        # For each app: whose data the browser store and the native session have.
        self.stores = {}
        # The apps whose page has got a cookie without an expiry in this process.
        self.seen = set()
        self.values = set()

    def lose(self, app):
        """The browser store and the native session of the app are emptied."""
        self.stores.pop(app, None)
        self.seen.discard(app)

    def erase_app(self, app):
        self.lose(app)
        self.values = {(one, account) for one, account in self.values if one != app}

    def erase_account(self, account):
        for app in [app for app, one in self.stores.items() if one == account]:
            self.lose(app)
        self.values = {(app, one) for app, one in self.values if one != account}

    def cookies(self, app, more=''):
        """RFC 6265: the longer path first, and then the older cookie."""
        account = self.stores.get(app)
        return [f'theme={account}; sid=secret-{account}' + f'; seen={account}' * (app in self.seen) + more] if account else []

    def request(self, step, cookies, at):
        """The next request that the service has received."""
        receipt = next(self.receipts, {'step': None})
        require((receipt['step'], receipt.get('listener')) == (step, 'main'), f'{self.label} {at} the request {step} is sent')
        require([value.strip() for name, value in receipt['headers'] if name.lower() == 'cookie'] == cookies,
                f'{self.label} {at} the request {step} carries {cookies}')

    def visit(self, seen, app, account, at):
        """D05, D07: a guest finds what the last one of the same account has left, and nothing else."""
        if self.stores.get(app) != account:
            self.lose(app)
        mark = name_of(f'mark of {account}')[:16] if app in self.stores else None
        require(seen == {'value': {'browser': dict.fromkeys(KINDS, mark), 'status': 200,
                                   'value': account if (app, account) in self.values else None}},
                f'{self.label} {at} {app} for {account} finds its own data and nothing else')
        before = self.cookies(app)
        self.request('look', before, at)
        self.request(f'signIn-{account}', before, at)
        self.stores[app] = account
        self.seen.add(app)
        self.values.add((app, account))
        self.request('signedIn', self.cookies(app), at)

    def files(self, files, at):
        """D08: one file for the values of each app and account, one for the cookies of each app. SQLite has two more while it uses one."""
        require({name.removesuffix('-wal').removesuffix('-shm') for name in files['values']}
                == {f'{name_of(app)}-{name_of(key_of(account))}.db' for app, account in self.values},
                f'{self.label} {at} the files are those of the apps and accounts that have values')
        require(sorted(files['cookies']) == sorted(map(name_of, self.stores)), f'{self.label} {at} the files are those of the apps with cookies')


def entries():
    """The digests of what the page has stored under the names of `__t49.entries`."""
    texts = VECTORS['values'] + [f'"name {index}"' for index in range(7)]
    return [digest(text) for text in [*texts, json_string([chr(unit) for unit in range(0x10000)]), json_string('\uac00' * (1 << 18))]]


def store(report, model):
    label = model.label
    require(report['values'] == {'read': {'value': entries()}}, label + ' D02 every value comes back under its own name')
    require(report['order'] == {'last': {'value': 99}, 'other': {'value': 99}, 'deleted': {'value': None}},
            label + ' D03 the last of a hundred changes stands, for another Portal too')
    room = report['room']['seen']['value']
    count = room['count']
    require(count == 9 and room['refusal'] == FULL and room['full'] == ['a'] * count + [None],
            label + ' D04 a change without room is refused as storageFull and changes nothing')
    require([room[name] for name in ['small', 'replaced', 'deleted', 'again']] == [DONE] * 4 and room['kept'] == 'fits'
            and room['after'] == ['b', None] + ['a'] * (count - 2) + ['c'], label + ' D04 what fits is still stored, and a deletion makes room')
    require(report['room']['told'] == [], label + ' D04 a lack of room is no failure of the host app')
    left = report['left']
    for name, app in {'a': A, 'b': B, 'c': C}.items():
        model.visit(left[name], app, 'anna', 'D05')
    model.request('soon', model.cookies(A), 'D05')
    model.request('withSoon', model.cookies(A, '; soon=1'), 'D05')
    model.files(left['files'], 'D08')


def counted(reports, label):
    """D06: whatever a page had been told is stored when its process was killed."""
    answered = 0
    for number, report in enumerate(reports):
        found = report['counter']['value']
        if number:
            require(found['whole'] is True and found['count'] >= answered, f'{label} D06 kill {number}: the last answered change is there, whole')
        else:
            require(found is None, label + ' D06 nothing is stored before the first change')
        # The last process does not count on.
        if 'answered' in report:
            require(report['answered'] > (found or {'count': 0})['count'] + 30, f'{label} D06 process {number} was killed while it stored')
            answered = report['answered']


def accounts(report, earlier, model):
    label, kept = model.label, report['kept']
    changes = dict.fromkeys([f'{file}: {change}' for file in ['closed', 'killed', 'new'] for change in ['set', 'delete']], 'done')
    calls = changes | {'closed: get': '"anna"', 'killed: get': '"anna"', 'new: get': 'done'}
    require(report['fullDevice'] == {'full': dict.fromkeys(calls, 'StorageFullException'), 'room again': calls, 'told': []},
            label + ' D04 on a full device a change finds no room, and changes nothing')
    require(kept['read'] == {'value': entries()} and kept['order'] == {'value': 99} and kept['deleted'] == {'value': None},
            label + ' D02 D03 all values are there in a later process')
    require(kept['other app'] == {'value': [None] * len(entries())}, label + ' D02 another app sees none of them')
    require(kept['at'] - earlier['left']['at'] > 10_000, label + ' D05 the short cookie has expired')
    model.visit(kept['a'], A, 'anna', 'D05')
    model.visit(kept['b'], B, 'anna', 'D05')
    require(report['taken'] == {'while prepared': TAKEN, 'while open': TAKEN, 'while the last one is open': TAKEN,
                                'goes on': {'value': 'anna'}, 'endings': []},
            label + ' D09 an app that is open or prepared for one account is refused for another, and goes on')
    closed = report['closed']
    require({name: closed[name] for name in ['two', 'one', 'again']} == dict.fromkeys(['two', 'one', 'again'], True)
            and closed['goes on'] == {'value': 'anna'}, label + ' D16 the values are open as long as a Portal of the app is there')
    require({name: closed[name] for name in ['none', 'page lost', 'next account', 'released']}
            == dict.fromkeys(['none', 'page lost', 'next account', 'released'], False), label + ' D16 and no longer, however the last one ends')
    require('first' not in closed and closed['stored'] == 500 and closed['last'] == '499', label + ' D16 what was asked for before is carried out first')
    require(set(report['pagesEnded']) == {'stores', 'hangs', 'left alive'}
            and all(page['gone'] is True and page['waited'] >= 500 for page in report['pagesEnded'].values()),
            label + ' D07 a store is emptied half a second after the end of its last page, whose process is gone')
    change = report['change']
    nothing = {'value': dict.fromkeys(KINDS)}
    require(change['atOnce'] == nothing and change['later'] == nothing, label + ' D07 nothing of a page that stored until its end is left')
    model.lose(A)
    for name, account in {'ben': 'ben', 'ben again': 'ben', 'anna': 'anna', 'nobody': 'nobody', 'named none': 'none', 'anna again': 'anna'}.items():
        model.visit(change[name], A, account, 'D07')
    require(report['changeHalted'] == {'result': 'STORE_UNAVAILABLE', 'record': 'NEW anna'},
            label + ' D10 without the end of the deletion the app does not open')
    model.lose(A)


def erase(report, model):
    label, resumed = model.label, report['changeResumed']
    require(resumed['record'] == 'NEW anna' and resumed['unprepared'] == UNPREPARED, label + ' D10 a later process still knows it')
    model.files(resumed['files'], 'D10')
    model.visit(resumed['anna'], A, 'anna', 'D10')
    model.visit(resumed['ben'], A, 'ben', 'D10')

    app = report['app']
    model.erase_app(A)
    require(app['result'] is None and app['endings'] == [{'app': A, 'refusal': ERASED}]
            and app['open'] == {'destroyed': True, 'retiredBy': ERASED}, label + ' D11 the open Portal ends, and its host hears of it once')
    require(app['prepared'] == ERASED and app['preparing']['outcomes'] == [ERASED], label + ' D11 no Portal that was being prepared opens')
    require(app['other app'] == {'value': 'anna'} and app['record'] == 'NEW empty', label + ' D11 the other app goes on')
    model.files(app['files'], 'D11')
    model.visit(app['anna'], A, 'anna', 'D11')
    model.visit(app['ben'], A, 'ben', 'D11')
    model.visit(app['b'], B, 'anna', 'D11')

    account = report['account']
    model.visit(account['c for ben'], C, 'ben', 'D11')
    model.erase_account('anna')
    require(account['result'] is None and account['endings'] == [{'app': B, 'refusal': ERASED}] and account['theirs'] is True
            and account['goes on'] == {'value': 'ben'}, label + ' D11 the Portals of the account end, and the others go on')
    require(account['preparing']['outcomes'] == [ERASED], label + ' D11 nor does an app open that was being prepared for the account')
    model.files(account['files'], 'D11')
    model.visit(account['a for ben'], A, 'ben', 'D11')
    for name, app in {'a': A, 'b': B, 'c': C}.items():
        model.visit(account[name], app, 'anna', 'D11')

    backlog = report['backlog']
    require(backlog.pop('refused') > 0 and backlog == {'answered': 5000, 'told': 0, 'files': [], 'first': None, 'next': '2'},
            label + ' D11 an erasing does not wait for the changes that a mini app has piled up')

    failing = report['failing']
    require({name: failing[name] for name in ['result', 'unfinished', 'directly', 'prepared', 'still']}
            == {'result': UNFINISHED, 'unfinished': [A], 'directly': UNFINISHED, 'prepared': UNFINISHED, 'still': [A]},
            label + ' D12 while an erasing fails nothing that it concerns opens')
    require(failing['then']['outcomes'] == ['READY'] and failing['left'] == [], label + ' D12 the next preparation repeats it')
    model.erase_app(A)
    model.visit(failing['anna'], A, 'anna', 'D12')
    model.visit(report['forLater'], LOST, 'anna', 'D05')
    require({name: report['eraseHalted'][name] for name in ['result', 'unfinished']} == {'result': UNFINISHED, 'unfinished': [A]},
            label + ' D13 without the end of the deletion the erasing has not ended')
    model.erase_app(A)


def repair(report, model):
    label, resumed = model.label, report['eraseResumed']
    require(resumed['unfinished'] == [A] and resumed['record'] == 'NEW empty', label + ' D13 the next process ends it by itself')
    model.files(resumed['files'], 'D13')
    model.visit(resumed['anna'], A, 'anna', 'D13')
    model.visit(resumed['b'], B, 'anna', 'D13')

    damaged = report['damaged']
    require(damaged['octets'] >= 4096 and damaged['left as it was'] is True, label + ' D14 a damaged file is neither deleted nor replaced')
    require(damaged['told'] == [f'{C} anna SQLiteDatabaseCorruptException'] * 3, label + ' D14 the host app hears of every failed call')
    require(damaged['seen'] == {'value': {
        **{name: {'name': 'MoonpoolError', 'code': -32603, 'message': f'storage.{name} failed inside the host'}
           for name in ['get', 'set', 'delete']}, 'request': error('sessionReset', 'http.request'),
        'cookies': error('sessionReset', 'cookies.get'), 'reset': DONE, 'requestAfterReset': 200}},
        label + ' D14 the app gets errors and no empty storage, and no session before it asks for a new one')
    require(damaged['other app'] == {'value': 'anna'} and damaged['erased'] is None, label + ' D14 another app goes on')
    model.lose(C)
    model.request('afterReset', [], 'D14')
    model.erase_app(C)
    model.visit(damaged['c'], C, 'anna', 'D14')
    model.visit(damaged['c again'], C, 'anna', 'D14')

    require(report['lost'] == {'deleted': True}, label + ' D15 the browser store was there and is gone')
    refusals = {'store lost': 'STORE_MISSING', 'record lost': 'UNVERIFIED_STORE', 'record of another origin': 'BINDING_CONFLICT',
                'store of another rule': 'STORE_INELIGIBLE', 'cookie in the browser store': 'COOKIES_PRESENT'}
    require(set(report['repairs']) == set(refusals), label + ' D15 every case ran')
    for name, refusal in refusals.items():
        app, seen = LOST if name == 'store lost' else C, report['repairs'][name]
        require(seen['refused'] == refusal and seen['erased'] is None, f'{label} D15 {name}: {refusal} until the data is erased')
        model.erase_app(app)
        model.visit(seen['then'], app, 'anna', 'D15')

    require(report['stuck'] == {'ended at once': True, 'b for ben': {'value': dict.fromkeys(KINDS)}, 'result': UNFINISHED,
                                'a for ben': UNFINISHED, 'b for anna': UNFINISHED, 'unfinished': ['an account']},
            label + ' D11 an app whose store does not get empty holds up nobody who has another app')


def verify(report, label):
    bridge.build(report, label, 'D01')
    processes = report['processes']
    require([process['process'] for process in processes] == PROCESSES, label + ' D01 every process ran')
    model = Model(report['fixture']['events'], label)
    for check, process in {store: 0, accounts: 5, erase: 6, repair: 7}.items():
        # Cookies without an expiry end with the process.
        model.seen.clear()
        check(processes[process], *([processes[0]] if check is accounts else []), model)
    counted(processes[1:6], label)
    require(next(model.receipts, None) is None, label + ' D05 no other request was sent')
    for process, apps in {0: 3, 5: 3, 6: 4}.items():
        require(set(processes[process]['onDisk'].values()) == {apps}, f"{label} D01 {PROCESSES[process]}: the pages' data were on the disk")


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'durability-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    require(first['device'] == repeat['device'] and first['avd'] == repeat['avd'], 'both runs used the same device')
    print(f"{bridge.checks} T49 checks passed on Android {first['device']['release']} / WebView {first['device']['webView']}.")


if __name__ == '__main__':
    main()
