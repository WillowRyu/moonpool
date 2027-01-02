"""Verify retained T50 reports against the README criteria ID01-ID16.

Usage: python3 native/ios/verify_t50.py [results-directory]
Reads durability-first.json and durability-repeat.json. What each guest may find comes from a model of the rules
here, not from the reports. Run `pnpm run build:native` first: ID01 compares both packaged bundles.
"""
from pathlib import Path
import hashlib
import json
import sys

import verify_t41 as bridge
from build_t41 import ROOT
from verify_t41 import require, sha256
from verify_t43 import VECTORS, json_string

A, B, C, LOST = (f'com.example.kept.{name}' for name in ['a', 'b', 'c', 'lost'])
KINDS = ['localStorage', 'indexedDB', 'cache', 'file']
NOTHING = {'value': dict.fromkeys(KINDS)}
ERASED, UNFINISHED, TAKEN, UNAVAILABLE = 'dataErased', 'erasingUnfinished', 'otherAccountOpen', 'storeUnavailable'
PROCESSES = ['store', 'count', 'count', 'count', 'count', 'accounts', 'erase', 'repair']
DONE = {'value': {}}
FULL = {'name': 'MoonpoolError', 'code': -32007, 'message': 'there is no room for this change', 'data': {'reason': 'storageFull'}}
RESET = {'name': 'MoonpoolError', 'code': -32007, 'message': 'Host unavailable', 'data': {'reason': 'sessionReset'}}


def name_of(name):
    return hashlib.sha256(name.encode()).hexdigest()


def key_of(account):
    """What the library records of an account. `nobody` stands for a host app without accounts."""
    return 'none' if account == 'nobody' else name_of(account)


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
        """ID05, ID07: a guest finds what the last one of the same account has left, and nothing else."""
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
        """ID08: one file for the values of each app and account, one for the cookies of each app. SQLite has two more while it uses one."""
        require({name.removesuffix('-wal').removesuffix('-shm') for name in files['values']}
                == {f'{name_of(app)}-{name_of(key_of(account))}.db' for app, account in self.values},
                f'{self.label} {at} the files are those of the apps and accounts that have values')
        require(sorted(files['cookies']) == sorted(map(name_of, self.stores)), f'{self.label} {at} the files are those of the apps with cookies')


def entries():
    """The digests of what the page has stored under the names of `__t49.entries`."""
    texts = VECTORS['values'] + [f'"name {index}"' for index in range(7)]
    return [sha256(one) for one in [*texts, json_string([chr(unit) for unit in range(0x10000)]), json_string('\uac00' * (1 << 18))]]


def store(report, model):
    label = model.label
    require(report['values'] == {'read': {'value': entries()}}, label + ' ID02 every value comes back under its own name')
    require(report['order'] == {'last': {'value': 99}, 'other': {'value': 99}, 'deleted': {'value': None}},
            label + ' ID03 the last of a hundred changes stands, for another Portal too')
    room = report['room']['seen']['value']
    count = room['count']
    require(count == 9 and room['refusal'] == FULL and room['full'] == ['a'] * count + [None],
            label + ' ID04 a change without room is refused as storageFull and changes nothing')
    require([room[name] for name in ['small', 'replaced', 'deleted', 'again']] == [DONE] * 4 and room['kept'] == 'fits'
            and room['after'] == ['b', None] + ['a'] * (count - 2) + ['c'], label + ' ID04 what fits is still stored, and a deletion makes room')
    require(report['room']['told'] == [], label + ' ID04 a lack of room is no failure of the host app')
    left = report['left']
    for name, app in {'a': A, 'b': B, 'c': C}.items():
        model.visit(left[name], app, 'anna', 'ID05')
    model.request('soon', model.cookies(A), 'ID05')
    model.request('withSoon', model.cookies(A, '; soon=1'), 'ID05')
    model.files(left['files'], 'ID08')


def counted(reports, label):
    """ID06: whatever a page had been told is stored when its process was ended."""
    answered = 0
    for number, report in enumerate(reports):
        found = report['counter']['value']
        if number:
            require(found['whole'] is True and found['count'] >= answered, f'{label} ID06 end {number}: the last answered change is there, whole')
        else:
            require(found is None, label + ' ID06 nothing is stored before the first change')
        # The last process does not count on.
        if 'answered' in report:
            require(report['answered'] > (found or {'count': 0})['count'] + 30, f'{label} ID06 process {number} was ended while it stored')
            answered = report['answered']


def accounts(report, earlier, model):
    label, kept = model.label, report['kept']
    require(kept['read'] == {'value': entries()} and kept['order'] == {'value': 99} and kept['deleted'] == {'value': None},
            label + ' ID02 ID03 all values are there in a later process')
    require(kept['other app'] == {'value': [None] * len(entries())}, label + ' ID02 another app sees none of them')
    require(kept['at'] - earlier['left']['at'] > 10, label + ' ID05 the short cookie has expired')
    model.visit(kept['a'], A, 'anna', 'ID05')
    model.visit(kept['b'], B, 'anna', 'ID05')
    require(report['taken'] == {'while reserved': TAKEN, 'while open': TAKEN, 'while the last one is open': TAKEN,
                                'goes on': {'value': 'anna'}, 'endings': []},
            label + ' ID09 an app that is open or held for one account is refused for another, and goes on')
    closed = report['closed']
    require({name: closed[name] for name in ['two', 'one', 'again']} == dict.fromkeys(['two', 'one', 'again'], True)
            and closed['goes on'] == {'value': 'anna'}, label + ' ID16 the values are open as long as a Portal of the app is there')
    require({name: closed[name] for name in ['none', 'page lost', 'next account', 'released']}
            == dict.fromkeys(['none', 'page lost', 'next account', 'released'], False), label + ' ID16 and no longer, however the last one ends')
    require('first' not in closed and closed['stored'] == 500 and closed['last'] == '499', label + ' ID16 what was asked for before is carried out first')
    require(set(report['change']) == {'stores', 'hangs'}, label + ' ID07 both ways to leave a page')
    for name, change in report['change'].items():
        require(change['before'] > 0, f'{label} ID07 {name}: the page has written before its end')
        require(change == {'before': change['before'], 'atOnce': NOTHING, 'later': NOTHING, 'after': 0},
                f'{label} ID07 {name}: nothing of a page that stored until its end is left, neither for the next one nor in a file')
    require(report['comesBack'] == {'before': True, 'again': True, 'after': False},
            label + ' ID07 a store that comes back after its removal is removed again')
    model.lose(A)
    for name, account in {'ben': 'ben', 'ben again': 'ben', 'anna': 'anna', 'nobody': 'nobody', 'named none': 'none', 'anna again': 'anna'}.items():
        model.visit(report['accounts'][name], A, account, 'ID07')
    held = report['held']
    require({name: held[name] for name in ['while held', 'record', 'view']} == {'while held': UNAVAILABLE, 'record': 'new anna', 'view': True},
            label + ' ID07 while the host app holds the view of an ended Portal the app does not open for another account')
    model.visit(held['then'], B, 'ben', 'ID07')
    model.visit(held['anna'], B, 'anna', 'ID07')
    require(report['changeHalted'] == {'result': UNAVAILABLE, 'record': 'new anna'},
            label + ' ID10 without the end of the deletion the app does not open')
    model.lose(A)


def erase(report, model):
    label, resumed = model.label, report['changeResumed']
    require(resumed['record'] == 'new anna', label + ' ID10 a later process still knows it')
    model.files(resumed['files'], 'ID10')
    model.visit(resumed['anna'], A, 'anna', 'ID10')
    model.visit(resumed['ben'], A, 'ben', 'ID10')

    app = report['app']
    model.erase_app(A)
    require(app['result'] == 'erased' and app['active'] is False and app['endings'] == [{'app': A, 'refusal': ERASED, 'active': False}],
            label + ' ID11 the open Portal ends, and its host hears of it once')
    require(app['opening'] == app['reserved'] == ERASED, label + ' ID11 no Portal that was being opened opens')
    require(app['other app'] == {'value': 'anna'} and app['record'] == 'new empty' and app['on the disk'] == 0,
            label + ' ID11 no file has anything of the app, and the other app goes on')
    model.files(app['files'], 'ID11')
    model.visit(app['anna'], A, 'anna', 'ID11')
    model.visit(app['ben'], A, 'ben', 'ID11')
    model.visit(app['b'], B, 'anna', 'ID11')

    account = report['account']
    model.visit(account['c for ben'], C, 'ben', 'ID11')
    model.erase_account('anna')
    require(account['result'] == 'erased' and account['endings'] == [{'app': B, 'refusal': ERASED, 'active': False}]
            and account['active'] == [False, True] and account['goes on'] == {'value': 'ben'},
            label + ' ID11 the Portals of the account end, and the others go on')
    require(account['opening'] == ERASED, label + ' ID11 nor does an app open that was being opened for the account')
    model.files(account['files'], 'ID11')
    model.visit(account['a for ben'], A, 'ben', 'ID11')
    for name, app in {'a': A, 'b': B, 'c': C}.items():
        model.visit(account[name], app, 'anna', 'ID11')

    failing = report['failing']
    require({name: failing[name] for name in ['result', 'unfinished', 'opened', 'still']}
            == {'result': UNFINISHED, 'unfinished': [A], 'opened': UNFINISHED, 'still': [A]},
            label + ' ID12 while an erasing fails nothing that it concerns opens')
    require(failing['then'] == 'opened' and failing['left'] == [], label + ' ID12 the next opening repeats it')
    model.erase_app(A)
    model.visit(failing['anna'], A, 'anna', 'ID12')
    model.visit(report['forLater'], LOST, 'anna', 'ID05')
    require(report['eraseHalted'] == {'result': UNFINISHED, 'unfinished': [A]}, label + ' ID13 without the end of the deletion the erasing has not ended')
    model.erase_app(A)


def repair(report, model):
    label, resumed = model.label, report['eraseResumed']
    require(resumed['unfinished'] == [A] and resumed['record'] == 'new empty', label + ' ID13 the next process ends it by itself')
    model.files(resumed['files'], 'ID13')
    model.visit(resumed['anna'], A, 'anna', 'ID13')
    model.visit(resumed['b'], B, 'anna', 'ID13')

    damaged = report['damaged']
    require(damaged['octets'] >= 4096 and damaged['left as it was'] is True, label + ' ID14 a damaged file is neither deleted nor replaced')
    require(damaged['told'] == [f'{C} anna DatabaseError'] * 3, label + ' ID14 the host app hears of every failed call')
    require(damaged['seen'] == {'value': {
        **{name: {'name': 'MoonpoolError', 'code': -32603, 'message': f'storage.{name} failed inside the host'}
           for name in ['get', 'set', 'delete']}, 'request': RESET, 'cookies': RESET, 'reset': DONE, 'requestAfterReset': 200}},
        label + ' ID14 the app gets errors and no empty storage, and no session before it asks for a new one')
    require(damaged['other app'] == {'value': 'anna'} and damaged['erased'] == 'erased', label + ' ID14 another app goes on')
    model.lose(C)
    model.request('afterReset', [], 'ID14')
    model.erase_app(C)
    model.visit(damaged['c'], C, 'anna', 'ID14')
    model.visit(damaged['c again'], C, 'anna', 'ID14')

    require(report['lost'] == {'before': True, 'named by WebKit': 0, 'gone': False, 'after': False},
            label + ' ID07 while the process can open no file, a store that WebKit does not name does not count as gone')
    refusals = {'store lost': 'storeMissing', 'record lost': 'unverifiedStore', 'record of another origin': 'bindingConflict',
                'store of another rule': 'storeIneligible', 'cookie in the browser store': 'cookiesPresent',
                'records unreadable': 'unverifiedStore'}
    repairs = dict(report['repairs'])
    require(repairs.pop('while the records are unreadable') == {'refused': 'recordsUnreadable', 'erased': 'notRecorded', 'unchanged': True},
            label + ' ID15 with records that cannot be read nothing is opened, erased or replaced')
    require(set(repairs) == set(refusals), label + ' ID15 every case ran')
    for name, refusal in refusals.items():
        app, seen = LOST if name == 'store lost' else C, repairs[name]
        require(seen['refused'] == refusal and seen['erased'] == 'erased', f'{label} ID15 {name}: {refusal} until the data is erased')
        model.erase_app(app)
        model.visit(seen['then'], app, 'anna', 'ID15')

    require(report['stuck'] == {'b for ben': NOTHING, 'result': UNFINISHED, 'a for ben': UNFINISHED, 'b for anna': UNFINISHED,
                                'unfinished': ['an account']},
            label + ' ID11 an app whose store does not get empty holds up nobody who has another app')


def verify(report, label):
    bridge.build(report, label, 'ID01')
    processes = report['processes']
    require([process['process'] for process in processes] == PROCESSES, label + ' ID01 every process ran')
    model = Model(report['fixture']['receipts'], label)
    for check, process in {store: 0, accounts: 5, erase: 6, repair: 7}.items():
        # Cookies without an expiry end with the process.
        model.seen.clear()
        check(processes[process], *([processes[0]] if check is accounts else []), model)
    counted(processes[1:6], label)
    require(next(model.receipts, None) is None, label + ' ID05 no other request was sent')
    for process, apps in {0: 3, 5: 3, 6: 4}.items():
        require(set(processes[process]['onDisk'].values()) == {apps}, f"{label} ID01 {PROCESSES[process]}: the pages' data were on the disk")


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'durability-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    bridge.both_builds(first, repeat)
    require(first['device'] == repeat['device'], 'both runs used the same device')
    print(f"{bridge.checks} T50 checks passed on iOS {first['device']['os']}.")


if __name__ == '__main__':
    main()
