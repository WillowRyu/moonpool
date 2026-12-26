"""Verify retained T43 service reports against the README criteria IP01 and C01-C12.

Usage: python3 native/ios/verify_t43_services.py [results-directory]
Reads services-first.json and services-repeat.json. What each step must give, and what
the service must have received, comes from the case files of T42 and T43, the cookie
profile and SPEC.md, not from the reports. Run `pnpm run build:native` first: IP01
compares both packaged bundles.
"""
from pathlib import Path
import json
import re
import sys

import verify_t41 as bridge
from t43_services import service_cases, t42_fixture
from verify_t41 import ROOT, require
# T42 reads the same cases and compares answers, cookies and the shop in the same way.
import verify_t42_services as android

SERVICES = service_cases()
HOST = next(case for case in SERVICES['cases'] if case['id'] == 'C10-host')
OTHERS = [case for case in SERVICES['cases'] if case is not HOST]
# `host:secret`
PASSWORD = 'Basic aG9zdDpzZWNyZXQ='


def fields(event):
    """The header of a request with lowercase names. `URLSession` closes a connection now and then."""
    given = {name.lower(): value.removeprefix(' ') for name, value in event['headers']}
    require(len(given) == len(event['headers']) and given.pop('connection') in ('keep-alive', 'close'),
            f"{event['case']} {event['step']}: no field came twice")
    return given


class Expected(android.Expected):
    """What the case files ask for, as `URLSession` sends it."""

    def __init__(self, places, own):
        """`own` has what `URLSession` adds to a request of the host app itself."""
        super().__init__(places)
        self.own = own

    def outcome(self, step):
        serve = step.get('serve', {})
        outcome = super().outcome(step | {'serve': serve.get('next', serve)})
        text = outcome.get('value', {}).get('bodyText', '')
        if isinstance(text, str) and text.startswith('\ufeff'):
            # The app reports it like a long one.
            outcome['value']['bodyText'] = {'length': len(text.encode('utf-16-le')) // 2,
                                            'sha256': android.sha256(text.encode('utf-16-le'))}
        return outcome

    def receipt(self, case, step):
        receipt = super().receipt(case, step)
        if receipt is None:
            return None
        given = {name.lower(): value for name, value in receipt['headers']}
        given.pop('connection', None)
        for name, value in self.own.items():
            if given.get(name) in (None, 'okhttp/5.5.1'):
                given[name] = value
        # A mini app cannot ask for a packed answer.
        given['accept-encoding'] = 'identity'
        if receipt['method'] not in ('GET', 'HEAD'):
            given['content-length'] = str(len(receipt['body'].encode()))
        if receipt['method'] == 'POST' and receipt['body']:
            given.setdefault('content-type', '')
        if receipt['listener'] == 'second':
            given['priority'] = 'u=3, i'  # HTTP/2
        path, query = receipt['target'].split('?', 1)
        return receipt | {'headers': given, 'target': f'{path}?{query}'.replace("'", '%27')}


def receipts(expected, events, label):
    """The service received exactly the requests that the files say, in the order that they say."""
    def named(receipt):
        return receipt['case'], receipt['step']

    wanted = [receipt for case in OTHERS for step in case['steps'] if 'request' in step
              for receipt in [expected.receipt(case, step)] * step.get('times', 1) if receipt]
    require(list(dict.fromkeys(event['case'] for event in events)) == list(dict.fromkeys(receipt['case'] for receipt in wanted)),
            label + ' the cases ran in their order')
    received = [event for event in events if 'released' not in event]
    seen = [{key: value for key, value in event.items() if key != 'connection'} | {'headers': fields(event)}
            for event in received]
    require([named(receipt) for receipt in sorted(seen, key=named)] == [named(receipt) for receipt in sorted(wanted, key=named)],
            label + ' the service received each of these requests as often as it should, and no other')
    for receipt, right in zip(sorted(seen, key=named), sorted(wanted, key=named)):
        require(receipt == right, f"{label} {receipt['case']} {receipt['step']}: received as it should be")

    order = {(event['case'], event['step'], 'released' in event): index for index, event in enumerate(events)}
    for case in OTHERS:
        for step in case['steps']:
            if 'after' in step:
                # A request that was never held counts from its own arrival.
                before = order.get((case['id'], step['after'], True), order[case['id'], step['after'], False])
                require(order[case['id'], step['request'], False] > before,
                        f"{label} {case['id']} {step['request']}: sent only when {step['after']} had ended")

    connections = {}
    for event in received:
        connections.setdefault(event['connection'], set()).add(named(event))
    require(all(len(users) == 1 for users in connections.values()), label + ' C08 no two requests share a connection')


def registrations(report, label):
    for tried, refusal in zip(SERVICES['registrations'], report['registrations']['refusals'], strict=True):
        require(refusal == (None if tried['valid'] else 'invalidServiceRegistration'),
                f"{label} C05 {tried['services']} {'accepted' if tried['valid'] else 'refused'}")


def host_app(report, events, label):
    """C10: the host app's own client and web view keep what they have, and nobody else uses it."""
    require(report['hostBefore'] == {'page': ['Host', 'web=1'], 'seed': 200, 'before': 200, 'fetchBefore': 200, 'login': 200},
            label + ' C10 the host app has signed in twice')
    apps = [SERVICES['portals'][name]['app'] for name in ['A1', 'B', 'Shop']]
    require(report['hostAfter'] == {'after': 200, 'fetchAfter': 200, 'challenge': 401, 'stores': {
        'shared': ['host=1'], 'default': ['web=1'], **{app: [] for app in apps}}},
            label + ' C10 the host app goes on with its own cookies, and the web view of no mini app has one')
    own = [(event['step'], fields(event).get('cookie', ''), fields(event).get('authorization')) for event in events
           if event['case'] == HOST['id']]
    # After the login, `URLSession` sends the password with some requests before it is asked, and with others only then.
    passwords = [password for step, _, password in own[6:] if step != 'fetchAfter']
    require([entry[:2] for entry in own[6:]] == [('after', 'host=1'), ('fetchAfter', 'web=1')] + [('challenge', 'host=1')] * (len(own) - 8)
            and len(own) in (9, 10) and own[7][2] is None and PASSWORD in passwords[1:] and set(passwords) <= {None, PASSWORD}
            and own[:6] == [('page', '', None), ('seed', '', None), ('before', 'host=1', None), ('fetchBefore', 'web=1', None),
                            ('login', 'host=1', None), ('login', 'host=1', PASSWORD)],
            label + ' C10 the service received the cookies of each and the password from the host app')
    steps = [event['case'] == HOST['id'] for event in events]
    require(steps == [True] * 6 + [False] * (len(steps) - len(own)) + [True] * (len(own) - 6), label + ' C10 all other requests came between them')


def verify(report, label):
    bridge.build(report, label, 'IP01')
    events = report['fixture']['receipts']
    own = {name: value for name, value in fields(next(event for event in events if event['step'] == 'seed')).items()
           if name in ('accept', 'accept-language', 'user-agent')}
    require(re.fullmatch(r'Moonpool%20bridge/1 CFNetwork/\S+ Darwin/\S+', own['user-agent']), label + ' the client of the host app')
    require(report['firstRequest'] == {'outcome': '{"kind":"network"}'},
            label + ' C01 the first request was not sent for a document that had ended')
    expected = Expected(t42_fixture.places(report['fixture']['ports']), own)
    android.outcomes([case for case in OTHERS if 'by' not in case], expected, report['cases'], label)
    receipts(expected, [event for event in events if event['case'] != HOST['id']], label)
    require(report['fixture']['left'] == [['C06-statuses', 's101']],
            label + ' C08 no connection outlives its request, except after an answer 101')
    require(report['fixture']['asked'] == [['service.proxy.invalid:443', None]], label + ' C06 the proxy was asked once and got no password')
    android.cookies({'cookies': report['cookies']['cases']}, label)
    registrations(report, label)
    android.shop(report, expected, label)
    host_app(report, events, label)
    # The value of every protected cookie in the files has this word.
    require('secret' not in json.dumps([report['cases'], report['shop']]), label + ' C03 no page has seen a protected value')


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'services-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    print(f"{bridge.checks + android.bridge.checks} T43 service checks passed on iOS {first['device']['os']} "
          f"({first['device']['model']}).")


if __name__ == '__main__':
    main()
