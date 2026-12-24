"""Compare raw observations and server receipts with the oracle in cases.json.

A case that misses the oracle is a contract finding: state "fail", and verification still passes. Missing
evidence or a failed control does fail verification, because then nothing else in the run can be trusted.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from fixture import EXPECTED_AUTHORIZATION

ROOT = Path(__file__).resolve().parent
REPOSITORY = ROOT.parents[1]
PROFILE_ROOT = ROOT.parent / 'native-cookie-profile'
sys.path.insert(0, str(PROFILE_ROOT))
from check import expand_repetitions, verify as verify_corpus
CASES = json.loads((ROOT / 'cases.json').read_text())
EXCLUDED = {'build', '.gradle'}
BARRIERS = {'held', 'release', 'await', 'awaitEvent', 'startQueued'}
GUEST_OPS = {'request', 'cookiesGet', 'cookiesSet', 'cookiesDelete', 'reset'}
FORBIDDEN_RESPONSE_HEADERS = {'set-cookie', 'set-cookie2'}
VOLATILE_RESPONSE_HEADERS = {'date'}
MIGRATION_ENGINES = {'android': 'JavaScriptSandbox', 'ios': 'JavaScriptCore'}
OWNER_LIFETIME_CASE = 'c11-volatile-owner-lifetime'


def cookie_profile(vectors=None):
    vectors = vectors or profile_vectors()
    return {'id': vectors['profile'], 'psl': vectors['psl']}


def profile_vectors():
    return json.loads((PROFILE_ROOT / 'vectors.json').read_text())


def source_fingerprints(platform, *, archive=None):
    paths = [ROOT / name for name in ['build.py', 'fixture.py', 'cases.json']]
    migration_runtime = (ROOT / 'migration-runtime.mjs').relative_to(REPOSITORY).as_posix()
    if archive is None or migration_runtime in archive.namelist():
        paths.extend(ROOT / name for name in ('migration-client.mjs', 'migration-runtime.mjs'))
    paths += [path for path in (ROOT / platform).rglob('*') if path.is_file() and not EXCLUDED & set(path.relative_to(ROOT).parts)]
    paths.extend(PROFILE_ROOT / name for name in ('vectors.json', 'check.py'))
    reference = 'java' if platform == 'android' else 'swift'
    paths.extend((PROFILE_ROOT / 'reference' / reference / 'src').rglob('*.java' if platform == 'android' else '*.swift'))
    if platform == 'android':
        paths.extend((PROFILE_ROOT / 'reference/java/fixture').rglob('*.java'))
    else:
        paths.append(PROFILE_ROOT / 'reference/swift/test/Adapter.swift')
    return {
        os.path.relpath(path, ROOT): hashlib.sha256(
            archive.read(path.relative_to(REPOSITORY).as_posix()) if archive else path.read_bytes()
        ).hexdigest()
        for path in sorted(paths)
    }


def observation(report, case):
    return next(item for item in report['observations'] if item['case'] == case['id'])


def arrived(report, case, label):
    return [row for row in report['requests'] if row['case'] == case['id'] and row['step'] == label and row['event'] == 'arrived']


def operation_sequences(item, case):
    expected = []
    for step in case['steps']:
        operation = step['op']
        if operation == 'await':
            operation = 'request'
        elif operation in BARRIERS or (operation == 'request' and not step.get('wait', True)):
            continue
        expected.append((step['label'], operation))
    actual = [(step.get('label'), step.get('op')) for step in item['steps']]
    return actual, expected


def outcome_problems(label, expected, actual):
    problems = []
    if actual is None:
        return [f'{label}: no outcome']
    headers = actual.get('headers') or {}
    for key, value in expected.items():
        if key == 'hasHeaders':
            problems += [f'{label}: header {name} missing' for name in value if name not in headers]
        elif key == 'headerValues':
            problems += [f'{label}: header {name} is {headers.get(name)!r}' for name, wanted in value.items() if headers.get(name) != wanted]
        elif key == 'bodyContains':
            if value not in (actual.get('bodyText') or ''):
                problems.append(f'{label}: body lacks {value!r}')
        elif actual.get(key) != value:
            problems.append(f'{label}: {key} is {actual.get(key)!r}, expected {value!r}')
    return problems


def receipt_problems(label, expected, rows):
    problems = []
    if 'count' in expected and len(rows) != expected['count']:
        problems.append(f'{label}: {len(rows)} receipts, expected {expected["count"]}')
    if 'cookie' in expected and (not rows or rows[0]['cookieFields'] != expected['cookie']):
        problems.append(f'{label}: cookie {[row["cookieFields"] for row in rows]}, expected {expected["cookie"]}')
    for key in ('host', 'path'):
        if key in expected and (not rows or any(row[key] != expected[key] for row in rows)):
            problems.append(f'{label}: {key} {[row[key] for row in rows]}, expected {expected[key]!r}')
    if 'authorization' in expected and any(row['authorization'] != expected['authorization'] for row in rows):
        problems.append(f'{label}: authorization {[row["authorization"] for row in rows]}')
    if expected.get('noAuthorization') and any(row['authorization'] for row in rows):
        problems.append(f'{label}: authorization was sent')
    if expected.get('noAuthorization') and not rows:
        problems.append(f'{label}: no receipt')
    if 'cookieContains' in expected and not any(expected['cookieContains'] in field for row in rows for field in row['cookieFields']):
        problems.append(f'{label}: {expected["cookieContains"]} never arrived')
    if expected.get('authorizationSeen') and not any(row['authorization'] == EXPECTED_AUTHORIZATION for row in rows):
        problems.append(f'{label}: fixture credential never arrived')
    if 'method' in expected and any(row['method'] != expected['method'] for row in rows):
        problems.append(f'{label}: method {[row["method"] for row in rows]}, expected {expected["method"]}')
    if 'bodyLength' in expected and any(row['bodyLength'] != expected['bodyLength'] for row in rows):
        problems.append(f'{label}: body length {[row["bodyLength"] for row in rows]}, expected {expected["bodyLength"]}')
    return problems


def classify_case(report, case):
    expect = case['expect']
    item = observation(report, case)
    steps = {step['label']: step for step in item['steps']}
    host_labels = {step['label'] for step in case['steps'] if step['op'] == 'hostRequest'}
    problems = []
    recorded, planned = operation_sequences(item, case)
    if recorded != planned:
        problems.append('recorded operation sequence differs')
    for label, expected in expect.get('outcomes', {}).items():
        problems += outcome_problems(label, expected, steps.get(label, {}).get('outcome'))
    for label, expected in expect.get('exactOutcomes', {}).items():
        actual = steps.get(label, {}).get('outcome')
        if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
            problems.append(f'{label}: outcome differs from the fixed result')
    for label, expected in expect.get('receipts', {}).items():
        problems += receipt_problems(label, expected, arrived(report, case, label))
    if 'arrivalOrder' in expect:
        actual = [row['step'] for row in report['requests'] if row['case'] == case['id'] and row['event'] == 'arrived']
        if actual != expect['arrivalOrder']:
            problems.append('server arrival sequence differs')
    if any(row['case'] == case['id'] and row['event'] == 'rejected' for row in report['requests']):
        problems.append('an unplanned service request reached the fixture')
    if 'migration' in expect:
        client_result = dict(expect['migration'])
        if 'redirect' in client_result:
            location = (steps.get('moved', {}).get('outcome', {}).get('headers') or {}).get('location')
            if not isinstance(location, str) or not location:
                problems.append('native JavaScript client redirect location is missing')
            client_result['redirectLocation'] = location
        expected = {'engine': MIGRATION_ENGINES[report['platform']], 'result': client_result}
        if item.get('migration') != expected:
            problems.append('native JavaScript client result differs')
    for label, expected in expect.get('jar', {}).items():
        actual = steps.get(label, {}).get('jar')
        if actual is None or sorted(actual) != sorted(expected):
            problems.append(f'{label}: jar {actual}, expected {expected}')
    for label, expected in expect.get('persistent', {}).items():
        if steps.get(label, {}).get('persistent') != expected:
            problems.append(f'{label}: persistent cookie classification differs')
    guest = [step for step in item['steps'] if step['op'] in GUEST_OPS]
    text = json.dumps([step['outcome'] for step in guest])
    problems += [f'{marker} is visible to the guest' for marker in expect.get('hidden', []) if marker in text]
    for step in guest:
        exposed = FORBIDDEN_RESPONSE_HEADERS & {name.lower() for name in (step['outcome'].get('headers') or {})}
        if exposed:
            problems.append(f'{step["label"]}: guest headers include {sorted(exposed)}')
    rows = [row for row in report['requests'] if row['case'] == case['id'] and row['event'] == 'arrived' and row['step'] not in host_labels]
    if any('host_' in field for row in rows for field in row['cookieFields']):
        problems.append('a host cookie reached a broker request')
    if any(row['authorization'] == EXPECTED_AUTHORIZATION for row in rows):
        problems.append('a host credential reached a broker request')
    events = item.get('events', [])
    if 'commitOrder' in expect:
        commits = [event['label'] for event in events if event['kind'] == 'commit' and event['label'] in expect['commitOrder']]
        if commits != expect['commitOrder']:
            problems.append(f'commit order {commits}, expected {expect["commitOrder"]}')
    for label in expect.get('fenced', []):
        if not any(event['kind'] == 'fence' and event['label'] == label for event in events):
            problems.append(f'{label}: no fence event')
        if any(event['kind'] == 'commit' and event['label'] == label for event in events):
            problems.append(f'{label}: committed despite the fence')
    return {'contract': case['contract'], 'state': 'fail' if problems else 'pass', 'problems': problems}


def classify(report, cases=CASES):
    return {case['id']: classify_case(report, case) for case in cases}


def verify(report, cases=CASES):
    count = 0

    def require(value, message):
        nonlocal count
        assert value, message
        count += 1

    require(report.get('complete') is True, 'collection incomplete')
    require(report.get('errors') == [], 'native errors recorded')
    require([item['case'] for item in report['observations']] == [case['id'] for case in cases], 'missing/extra cases')
    for row in report['requests']:
        require(row['tls'] and row['run'] == report['run'], 'non-TLS or foreign run row')
    for case in cases:
        item = observation(report, case)
        require(item.get('timedOut') == [], f'{case["id"]}: barrier timed out: {item.get("timedOut")}')
        recorded, planned = operation_sequences(item, case)
        assert len(recorded) == len(planned), f'{case["id"]}: missing step or extra recorded operation'
        for actual, expected in zip(recorded, planned):
            require(actual == expected, f'{case["id"]}: recorded operation differs at {expected[0]}')
        for step in case['steps']:
            if step.get('serve', {}).get('hold') and arrived(report, case, step['label']):
                released = [row for row in report['requests'] if row['case'] == case['id'] and row['step'] == step['label'] and row['event'] == 'released']
                require(released, f'{case["id"]}: {step["label"]} was never released')
    states = classify(report, cases)
    for case in cases:
        if case['contract'] == 'control':
            require(states[case['id']]['state'] == 'pass', f'{case["id"]}: control failed: {states[case["id"]]["problems"]}')
    return count


def guest_headers(outcome):
    """Response headers a mini app reads, without what differs by run: the clock, and a Location's run tag and port."""
    headers = {name: value for name, value in (outcome.get('headers') or {}).items() if name not in VOLATILE_RESPONSE_HEADERS}
    if 'location' in headers:
        headers['location'] = re.sub(r'(://[^/:]+):\d+', r'\1', re.sub(r'run=[a-z0-9-]+', 'run=', headers['location']))
    return headers


def normalized(report, case):
    """What a mini app and the server would see, leaving out what the case declares as a measurement."""
    measured = set(case['expect'].get('measure', []))
    item = observation(report, case)
    by_label = {step['label']: step for step in item['steps']}
    found = {}
    for step in case['steps']:
        label = step['label']
        if step['op'] in BARRIERS or label in measured or step['op'] in {'hostRequest', 'hostSeed', 'hostClear', 'hostInspect', 'tlsNegative'}:
            continue
        seen = by_label.get(label, {})
        outcome = seen.get('outcome') or {}
        found[label] = {'outcome': {key: outcome.get(key) for key in ['ok', 'status', 'code', 'reason', 'cookies', 'delivered', 'bodyText'] if key in outcome}, 'headers': guest_headers(outcome)}
        if step['op'] == 'snapshot':
            found[label]['jar'] = sorted(seen.get('jar') or [])
            if 'persistent' in seen:
                found[label]['persistent'] = seen['persistent']
        if step['op'] == 'request':
            rows = arrived(report, case, label)
            found[label]['cookieFields'] = rows[0]['cookieFields'] if rows else None
            # iOS may resend after a Basic challenge. The accepted rule documents it, so the count stays a measurement.
            if step.get('serve', {}).get('challenge') != 'Basic':
                found[label]['receipts'] = len(rows)
    return found


def compare(first, second, cases=CASES):
    differences = []
    for case in cases:
        left, right = normalized(first, case), normalized(second, case)
        if left != right:
            labels = sorted(label for label in left if left[label] != right.get(label))
            differences.append({'case': case['id'], 'labels': {label: {first['platform']: left[label], second['platform']: right.get(label)} for label in labels}})
    return differences


def verify_owner_restart(first, second, cases):
    owner = first.get('deviceOwnerSha256')
    assert (isinstance(owner, str) and re.fullmatch('[0-9a-f]{64}', owner)
            and first.get('platform') == second.get('platform')
            and owner == second.get('deviceOwnerSha256')), 'restart must use the same owned device'
    artifact = first.get('build', {}).get('artifactSha256')
    assert (artifact and artifact == second.get('build', {}).get('artifactSha256')
            and first.get('release') == second.get('release')), 'restart must use the same artifact and runtime'
    processes = (first.get('processId'), second.get('processId'))
    assert (all(type(pid) is int and pid > 0 for pid in processes)
            and processes[0] != processes[1]), 'restart must use distinct native processes'
    start, end = (first.get('capturedUtc'), second.get('capturedUtc'))
    utc = r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z'
    assert (all(isinstance(value, str) and re.fullmatch(utc, value) for value in (start, end))
            and start < end and first['run'] != second['run']), 'restart reports must be distinct and ordered'
    case = next((item for item in cases if item['id'] == OWNER_LIFETIME_CASE), None)
    assert case, 'owner lifetime scenario is missing from the measured suite'
    for report in (first, second):
        result = classify_case(report, case)
        assert result['state'] == 'pass', f"{report['run']}: owner lifetime observation failed: {result['problems']}"


def measurements(report, cases=CASES):
    """Facts the oracle deliberately does not judge, with attempt counts from the server."""
    found = {}
    for case in cases:
        for label in case['expect'].get('measure', []):
            step = next((s for s in observation(report, case)['steps'] if s['label'] == label), {})
            rows = arrived(report, case, label)
            outcome = step.get('outcome') or {}
            found[f"{case['id']}/{label}"] = {'jar': step.get('jar'), 'status': outcome.get('status'), 'cookies': outcome.get('cookies'), 'attempts': len(rows),
                                              'authorizations': [row['authorization'] for row in rows]}
    return found


def sources_of(metadata, platform):
    """The scenarios and the cookie corpus that a report was collected with: the present ones or those of an archive."""
    if metadata['sources'] == source_fingerprints(platform):
        return CASES, profile_vectors()
    for path in sorted((ROOT / 'results').glob('*-broker-sources.zip')):
        with ZipFile(path) as archive:
            try:
                expected = source_fingerprints(platform, archive=archive)
            except KeyError:
                continue
            if metadata['sources'] == expected:
                return [json.loads(archive.read(source.relative_to(REPOSITORY).as_posix()))
                        for source in (ROOT / 'cases.json', PROFILE_ROOT / 'vectors.json')]
    raise AssertionError('source fingerprints differ')


def integrity(report):
    metadata = report['build']
    platform = report['platform']
    assert platform in {'android', 'ios'}, 'unknown platform'
    scenarios, vectors = sources_of(metadata, platform)
    profile = cookie_profile(vectors)
    assert metadata['cookieProfile'] == profile, 'different cookie profile'
    assert report['pslSha256'] == profile['psl']['sha256'], 'different PSL loaded by probe'
    assert report['installedArtifactSha256'] == metadata['artifactSha256']
    if 'migration-runtime.mjs' in metadata['sources']:
        script = metadata.get('migrationSha256')
        assert isinstance(script, str) and re.fullmatch('[0-9a-f]{64}', script) and report.get('migrationSha256') == script, (
            'missing or different migration script loaded by probe'
        )
    return scenarios, vectors['cases']


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('reports', nargs='+', type=Path)
    parser.add_argument('--summary', action='store_true')
    parser.add_argument('--receipts-log', type=Path, help='verify report rows against the independent JSONL log')
    parser.add_argument('--owner-restart', action='store_true', help='verify two ordered captures on the same owned device')
    arguments = parser.parse_args()
    loaded = {path.stem: json.loads(path.read_text()) for path in arguments.reports}
    if arguments.owner_restart and len(loaded) != 2:
        parser.error('--owner-restart expects two distinct reports')
    summary = {}
    scenario_sets = {}
    raw_receipts = None
    if arguments.receipts_log:
        with arguments.receipts_log.open() as log:
            raw_receipts = [json.loads(line) for line in log]
    for name, report in loaded.items():
        if raw_receipts is not None:
            assert report['requests'] == [row for row in raw_receipts if row['run'] == report['run']], (
                f'{name}: report rows differ from the independent receipt log'
            )
        scenarios, corpus = integrity(report)
        scenario_sets[name] = scenarios
        assert verify_corpus(expand_repetitions(corpus), report['profileObservations']) == 0, f'{name}: C04 corpus failed'
        print(f'{name}: {verify(report, scenarios)} checks')
        states = classify(report, scenarios)
        summary[name] = {'failed': {key: item['problems'] for key, item in states.items() if item['state'] == 'fail'},
                         'passed': sum(item['state'] == 'pass' for item in states.values()), 'measurements': measurements(report, scenarios)}
    names = list(loaded)
    for left, right in zip(names, names[1:]):
        assert loaded[left]['profileObservations'] == loaded[right]['profileObservations'], (
            f'{left} and {right}: C04 corpus observations differ'
        )
        assert scenario_sets[left] == scenario_sets[right], f'{left} and {right}: scenario sets differ'
        if arguments.owner_restart:
            verify_owner_restart(loaded[left], loaded[right], scenario_sets[left])
        if any(case.get('migrationClient') for case in scenario_sets[left]):
            assert loaded[left]['migrationSha256'] == loaded[right]['migrationSha256'], (
                f'{left} and {right}: migration script hashes differ'
            )
        summary[f'{left} vs {right}'] = compare(loaded[left], loaded[right], scenario_sets[left])
    if arguments.summary:
        print(json.dumps(summary, indent=1))
