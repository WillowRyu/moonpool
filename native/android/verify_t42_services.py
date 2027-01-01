"""Verify retained T42 service reports against the README criteria C01-C12.

Usage: python3 native/android/verify_t42_services.py [results-directory]
Reads services-first.json and services-repeat.json. What each step must give, and what
the service must have received, comes from t42-services.json, the cookie profile
and SPEC.md, not from the reports. Run `pnpm run build:native` first: P01 compares both
packaged bundles.
"""
from pathlib import Path
from urllib.parse import urlsplit
import json
import sys

import check_cookies
import verify_t40 as bridge
from t42_fixture import places
from verify_t40 import ROOT, require, sha256

SERVICES = json.loads((ROOT / 'bridge-app/src/main/assets/t42-services.json').read_text(encoding='utf-8'))
HOST = next(case for case in SERVICES['cases'] if case['id'] == 'C10-host')
SHOP = next(case for case in SERVICES['cases'] if case['id'] == 'C12-shop')
# A longer text is reported by its length and digest.
LONG_TEXT = 1000


def error(kind, method):
    """The whole error that a page gets (SPEC sections 4.4 and 6.5)."""
    scope = method.split('.')[0]
    code, message, data = {
        'scope': (-32000, f"scope '{scope}' not granted to this mini app", {'scope': scope}),
        'denied': (-32000, 'Permission denied', None),
        'invalidParams': (-32602, 'Invalid params', None),
        'unknown': (-32601, f'unknown method: {method}', None),
        'unavailable': (-32001, 'Capability unavailable', None),
        'network': (-32007, 'Host unavailable', {'reason': 'network'}),
        'sessionReset': (-32007, 'Host unavailable', {'reason': 'sessionReset'}),
        'storageFull': (-32007, 'Host unavailable', {'reason': 'storageFull'}),
    }[kind]
    return {'name': 'MoonpoolError', 'code': code, 'message': message} | ({'data': data} if data else {})


def shown(text):
    if len(text) <= LONG_TEXT:
        return text
    return {'length': len(text.encode('utf-16-le')) // 2, 'sha256': sha256(text.encode('utf-16-le'))}


def field(event, name):
    """The values of a header field that the service received."""
    return [value.strip() for each, value in event['headers'] if each.lower() == name]


class Expected:
    """What the case file asks for, with the origins of one run in place of their names."""

    def __init__(self, places):
        self.places = places

    def fill(self, text):
        for name, place in self.places.items():
            text = text.replace('{' + name + '}', place)
        return text

    def outcome(self, step):
        if 'error' in step:
            return error(step['error'], step.get('call', 'http.request'))
        if 'call' in step:
            return {'value': step.get('result', {})}
        serve = step.get('serve', {})
        result = {'status': serve.get('status', 200), 'headers': {},
                  'bodyText': serve.get('body', step['request']) * serve.get('repeat', 1)} | step.get('result', {})
        headers = {name: self.fill(value) for name, value in result['headers'].items()}
        return {'value': result | {'headers': headers, 'bodyText': shown(result['bodyText'])}}

    def receipt(self, case, step):
        """The one request that the service gets because of the step, or None if there is none."""
        if not step.get('received', step.get('error') in (None, 'network', 'sessionReset')):
            return None
        params, size = step.get('params', {}), step.get('size', {})
        method, body = params.get('method', 'GET'), params.get('body', '')
        url = urlsplit(self.fill(step.get('url', '{main}/s')))
        own = {'Host': url.netloc, 'Connection': 'Keep-Alive', 'Accept-Encoding': 'gzip', 'User-Agent': 'okhttp/5.5.1'}
        if step.get('client') == 'image':
            own |= {'Accept': 'image/gif', 'Accept-Encoding': 'identity'}
        if 'cookie' in step:
            own['Cookie'] = step['cookie']
        if 'body' in params or method in ('POST', 'PUT', 'PATCH'):
            own['Content-Length'] = str(len(body.encode()))
        guest = {name.lower(): value.strip(' \t') for name, value in params.get('headers', {}).items()}
        if 'headers' in size:
            guest['x'] = 'a' * (size['headers'] - 33)
        # A coding of the body cannot be undone for a part of it.
        replaced = guest.keys() | ({'accept-encoding'} if 'range' in guest else set())
        headers = [[name, value] for name, value in own.items() if name.lower() not in replaced] + [*map(list, guest.items())]
        listener = 'second' if url.netloc == urlsplit(self.places['second']).netloc else 'main'
        target = f"{step.get('target') or url.path}?case={case['id']}&step={step['request']}"
        if 'url' in size:
            target = f'{target}&'.ljust(size['url'] - len(f'https://{url.netloc}'), 'a')
        return {'case': case['id'], 'step': step['request'], 'listener': listener, 'method': method,
                'target': target, 'headers': sorted(headers), 'body': body}


def outcomes(cases, expected, seen, label):
    """Every step gave what the file says."""
    require(set(seen) == {case['id'] for case in cases}, label + ' every case ran')
    for case in cases:
        steps = {step['request']: step for step in case['steps'] if 'request' in step}
        require(len(seen[case['id']]) == len(case['steps']), f"{label} {case['id']} every step ran")
        for number, (step, outcome) in enumerate(zip(case['steps'], seen[case['id']])):
            called = steps[step['answered']] if 'answered' in step else step
            wanted = expected.outcome(called) if ('request' in called or 'call' in called) and 'later' not in step else None
            require(outcome == wanted, f"{label} {case['id']} step {number}: {json.dumps(step, ensure_ascii=False)[:150]}")


def receipts(cases, expected, events, label):
    """The service received exactly the requests that the file says, in the order that it says."""
    def named(receipt):
        return receipt['case'], receipt['step']

    wanted, users = [], {}
    for case in cases:
        for step in case['steps']:
            if 'request' in step:
                wanted += filter(None, [expected.receipt(case, step)])
                # The host fetches images with a client that all apps share.
                users[case['id'], step['request']] = step.get('client') or SERVICES['portals'][step['in']]['app']
    require(list(dict.fromkeys(event['case'] for event in events)) == list(dict.fromkeys(receipt['case'] for receipt in wanted)),
            label + ' the cases ran in their order')
    received = [event for event in events if 'released' not in event]
    seen = [{key: value for key, value in event.items() if key not in ('connection', 'resumed')}
            | {'headers': sorted([name, value.removeprefix(' ')] for name, value in event['headers'])} for event in received]
    require([named(receipt) for receipt in sorted(seen, key=named)] == [named(receipt) for receipt in sorted(wanted, key=named)],
            label + ' the service received each of these requests once, and no other')
    for receipt, right in zip(sorted(seen, key=named), sorted(wanted, key=named)):
        require(receipt == right, f"{label} {receipt['case']} {receipt['step']}: received as it should be")

    order = {(event['case'], event['step'], 'released' in event): index for index, event in enumerate(events)}
    for case in cases:
        for step in case['steps']:
            if 'after' in step:
                # A request that was never held counts from its own arrival.
                before = order.get((case['id'], step['after'], True), order[case['id'], step['after'], False])
                require(order[case['id'], step['request'], False] > before,
                        f"{label} {case['id']} {step['request']}: sent only when {step['after']} had ended")

    # Some servers take a connection for a session, so no other session may use it.
    connections = {}
    for event in received:
        connections.setdefault(event['connection'], []).append((event['case'], users[named(event)]))
    require(all(len(set(each)) == 1 for each in connections.values()) and any(len(each) > 1 for each in connections.values()),
            label + ' C08 a connection carries several requests, but only of one app and one session')
    # Within a session a later connection may resume the TLS session of an earlier one.
    first = {}
    for event in sorted(received, key=lambda event: event['connection']):
        first.setdefault((event['case'], users[named(event)]), event['resumed'])
    require(not any(first.values()), label + ' C08 no session resumes the TLS session of another')


def cookies(report, label):
    """C04: the jar gives what the cookie profile and the deletions of check_cookies.py say."""
    _, cases = check_cookies.corpus()
    require([seen['id'] for seen in report['cookies']] == [case['id'] for case in cases], label + ' C04 every case replayed')
    for case, seen in zip(cases, report['cookies']):
        require(len(seen['observations']) == len(case['steps']), f"{label} C04 {case['id']} every step replayed")
        for number, (step, observed) in enumerate(zip(case['steps'], seen['observations'])):
            wanted = step.get('expect')
            if step['op'] == 'jar':
                wanted, observed = check_cookies.check.jar_views(wanted, observed)
            require(observed == wanted, f"{label} C04 {case['id']} step {number}: {step['op']}")


def registrations(report, label):
    for tried, refusal in zip(SERVICES['registrations'], report['registrations'], strict=True):
        require(refusal == (None if tried['valid'] else 'INVALID_SERVICE_REGISTRATION'),
                f"{label} C05 {tried['services']} {'accepted' if tried['valid'] else 'refused'}")


def shop(report, expected, label):
    """C09, C12: the app works through the host, and its old ways have no effect."""
    answers = {step['request']: expected.outcome(step)['value'] for step in SHOP['steps'] if 'client' not in step}
    require(report['shop'] == {'value': {
        'answers': answers,
        'app': {'name': '민아', 'missing': 'no such order', 'basket': [], 'signedOut': 401},
        'browser': {'cookie': '', 'prototype': '', 'fetched': 'TypeError', 'xhr': 'error', 'worker': 'error'},
        'picture': [1, 1],
        'cookies': [{'name': 'theme', 'value': 'dark', 'domain': 'localhost', 'path': '/', 'hostOnly': True}],
    }}, label + ' C12 login, profile, 404, a redirect, its own cookie, sign-out, and nothing from the browser')


def host_app(report, events, label):
    """C10: the host app's own client and web view keep their cookies, and nobody else uses them."""
    before, after = report['hostBefore'], report['hostAfter']
    require(before == {'page': {'title': 'Host', 'cookie': 'web=1'}, 'seed': 200, 'before': 200, 'fetchBefore': 200},
            label + ' C10 the host app has signed in twice')
    require(after['after'] == after['fetchAfter'] == 200 and after['challenge'] == 401, label + ' C10 the host app goes on')
    require(after['passwordsBefore'] == 0 and after['passwords'] == 2,
            label + ' C10 the password was asked for only by the host app itself')
    require(after['stores'] == {SERVICES['portals'][name]['app']: False for name in ['A1', 'B', 'Shop']},
            label + ' C10 the web view of no mini app has a cookie')
    own = [(event['step'], ' '.join(field(event, 'cookie')), field(event, 'authorization'))
           for event in events if event['case'] == HOST['id']]
    wanted = [(step['request'], step.get('cookie', ''), []) for step in HOST['steps'] for _ in range(step.get('received', 1))]
    # `host:secret`, only after the host app's client was asked.
    wanted[-1] = (*wanted[-1][:2], ['Basic aG9zdDpzZWNyZXQ='])
    require(own == wanted, label + ' C10 the service received the cookies of each from the host app')
    steps = [event['case'] == HOST['id'] for event in events]
    require(steps == [True] * 4 + [False] * (len(steps) - 8) + [True] * 4, label + ' C10 all other requests came between them')


def verify(report, label):
    bridge.build(report, label, 'P01')
    expected = Expected(places(report['fixture']['ports']))
    events = report['fixture']['events']
    outcomes([case for case in SERVICES['cases'] if 'by' not in case], expected, report['cases'], label)
    receipts([case for case in SERVICES['cases'] if case is not HOST], expected,
             [event for event in events if event['case'] != HOST['id']], label)
    cookies(report, label)
    registrations(report, label)
    shop(report, expected, label)
    host_app(report, events, label)
    # The value of every protected cookie in the file has this word.
    require('secret' not in json.dumps([report['cases'], report['shop']]), label + ' C03 no page has seen a protected value')


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'services-{run}.json').read_text(encoding='utf-8'))
               for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    require(first['device'] == repeat['device'] and first['avd'] == repeat['avd'], 'both runs used the same device')
    print(f"{bridge.checks} T42 service checks passed on Android {first['device']['release']} / "
          f"WebView {first['device']['webView']}.")


if __name__ == '__main__':
    main()
