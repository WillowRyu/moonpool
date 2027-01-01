"""Check the Kotlin cookie jar on the development machine, without a device.

Compiles the jar of native-http with the Kotlin compiler of Android Studio and replays

- the corpus of the cookie profile c04-3 and a few deletions, with their expected results,
- seeded generated cases, some of them for jars that hold only a few cookies, and
- every name that the Public Suffix List has a rule for, with its parents and a child, as a host and as a Domain.

The last two have no expected results: the Java reference of experiments/native-cookie-profile
must do the same in every step. The bridge app replays the first group again on Android.
"""
from datetime import datetime
from pathlib import Path
import argparse
import os
import random
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
PROFILE = WORKSPACE / 'experiments/native-cookie-profile'
LIST = ROOT.parent / 'shared/assets/moonpool/public_suffix_list.dat'
KOTLINC = '/Applications/Android Studio.app/Contents/plugins/Kotlin/kotlinc/bin/kotlinc'
SOURCES = [
    *sorted((ROOT / 'native-http/src/main/kotlin/org/moonpool/android/http').glob('Cookie*.kt')),
    ROOT / 'native-http/src/main/kotlin/org/moonpool/android/http/PublicSuffixList.kt',
    ROOT / 'bridge-app/src/main/kotlin/org/moonpool/android/bridge/CookieReplay.kt',
    ROOT / 'check_cookies.kt',
]
# cookies.set refuses the names of these two in the shared kernel, so they never reach a jar.
# packages/host/test/native-service-params.test.ts has them.
KERNEL_CASES = {'X04a', 'X04b'}


def deletion(number, title, fields, identity, deleted, left, **at):
    steps = [{'op': 'receive', 'fields': fields}, {'op': 'delete', 'fields': identity, 'expect': deleted, **at},
             {'op': 'header', 'expect': left}]
    return {'id': f'K{number:02d}', 'title': title, 'steps': steps}


# cookies.delete takes the whole identity (SPEC §6.5). The profile and its reference are older than that.
SHARED = {'name': 'a', 'domain': 'example.com', 'path': '/', 'hostOnly': False}
OWN = {**SHARED, 'domain': 'api.example.com', 'hostOnly': True}
DELETIONS = [
    deletion(1, 'the shared cookie', ['a=1; Domain=example.com; Path=/', 'a=2; Path=/'], SHARED, True, 'a=2'),
    deletion(2, 'the host-only cookie', ['a=1; Domain=example.com; Path=/', 'a=2; Path=/'], OWN, True, 'a=1'),
    deletion(3, 'a cookie with another path', ['a=1; Path=/', 'a=2; Path=/x'], {**OWN, 'path': '/x'}, True, 'a=1'),
    deletion(4, 'no such cookie', ['a=1; Path=/'], {**OWN, 'name': 'A'}, True, 'a=1'),
    deletion(5, 'a protected cookie', ['a=1; Path=/; HttpOnly'], OWN, False, 'a=1'),
    deletion(6, 'an expired protected cookie', ['a=1; Path=/; HttpOnly; Max-Age=60'], OWN, True, '', at=60),
]

sys.path.insert(0, str(PROFILE))
import check  # noqa: E402  The verifier of the profile, with the reference's build.


def corpus():
    """The profile and the cases with expected results that a jar decides."""
    profile = check.json.loads((PROFILE / 'vectors.json').read_text(encoding='utf-8'))
    cases = check.expand_repetitions(profile['cases'])
    if {case['id'] for case in cases if not all(map(reaches_jar, case['steps']))} != KERNEL_CASES:
        raise SystemExit('the kernel would refuse other cookies.set cases than expected')
    return profile, [case for case in cases if case['id'] not in KERNEL_CASES] + DELETIONS


def inputs(profile, cases):
    """What a jar is given: the cases without their expected results."""
    return list(check.inputs_for(cases, datetime.fromisoformat(profile['t0']), profile['url']))


def reaches_jar(step):
    """Whether the kernel would pass a cookies.set of the corpus or of a generated case on."""
    fields = step.get('fields')
    if step['op'] != 'set':
        return True
    return (re.fullmatch('[a-zA-Z]+', fields['name']) and re.fullmatch('[0-9]*|v=1|x+', fields['value'])
            and len(fields['name'] + fields['value']) <= 4096
            and fields.get('path', '/') in ('/', '/x', '/u') and type(fields.get('maxAge', 0)) is int)


def odd_line(rng):
    """One `Set-Cookie` line with what the generator of the profile leaves out: odd separators and forms of a date."""
    def pick(usual, rare):
        return rng.choice(usual if rng.random() < 0.9 else rare)

    def space():
        return pick(('', ' '), ('\t', ' \t ', '\n', '\v', '\f', '\r', '\x85', '\xa0'))

    def date():
        parts = [
            pick(('1', '09', '21', '30'), ('0', '31', '32', '021', '21st', 'x9')),
            pick(('Dec', 'Jan', 'feb', 'APR', 'September'), ('Okt', 'Ma', 'May5', 'Junk')),
            pick(('2027', '27'), ('2026', '69', '70', '100', '1600', '1601', '02027', '2027x', '7', '9999')),
            pick(('07:28:00', '7:8:9'), ('07:28', '24:00:00', '23:60:00', '23:59:60', '07:28:00x', '07:28:00:01', '007:28:00')),
        ]
        if rng.random() < 0.3:
            rng.shuffle(parts)
        if rng.random() < 0.1:
            parts[rng.randrange(4)] = rng.choice(parts)
        return pick(('', 'Wed, '), ('Wednesday ', '5 ', '12:00:00 ')) + rng.choice(' -/').join(parts) + pick(('', ' GMT'), ('Z', ' 5'))

    def attribute():
        name = rng.choice(('Domain', 'Path', 'Expires', 'Expires', 'Max-Age', 'Secure', 'HttpOnly', 'SameSite'))
        value = date() if name == 'Expires' else pick(*{
            'Domain': (('example.com', 'api.example.com', ''), ('.example.com', '..example.com', 'EXAMPLE.COM', '.', 'com', 'example..com')),
            'Path': (('/', '/x'), ('', 'x', '/X', '/x/')),
            'Max-Age': (('60', '0', '3600'), ('', '-', '-0', '-5', '+5', '5 5', '5a', '34560001', '9223372036854775808')),
            'SameSite': (('Lax', 'None'), ('', 'none', 'STRICT', 'x')),
        }.get(name, (('',), ('x',))))
        spelling = rng.choice((name, name.lower(), name.upper()))
        return space() + spelling + space() + (f'={space()}{value}{space()}' if value or rng.random() < 0.5 else '')

    name = pick(('a', 'b'), ('', 'A', 'a b', 'a,b', 'a~', 'a\x7f', '__Secure-a', '__HOST-a'))
    value = pick(('1', '2'), ('', 'a=b', '"1"', '1,b', '1, b', '1\t2', '1~', '1\x7f', '1\x1f'))
    pair = space() + name + space() + pick(('=',), ('', '==')) + space() + value + space()
    return ';'.join([pair, *(attribute() for _ in range(rng.choice((0, 1, 2, 2, 3))))])


def odd_cases(count, seed):
    rng = random.Random(seed)
    for number in range(count):
        steps = []
        for _ in range(3):
            comma = rng.choice((',', ', ', ',\t', ',\n', ',\v', ',\f', ',\r', ',\xa0', ',\x85'))
            fields = [comma.join(odd_line(rng) for _ in range(rng.choice((1, 1, 2)))) for _ in range(rng.choice((1, 1, 2)))]
            steps += [{'op': 'receive', 'fields': fields, 'at': len(steps) * 20}, {'op': 'header'}, {'op': 'jar'}]
        yield {'id': f'O{number:05d}', 'steps': steps}


def suffix_cases():
    """Each name that a rule could decide on, and a host below it, try to set a cookie for it and all names above."""
    names = set()
    for line in LIST.read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('//'):
            continue
        labels = ['w' if label == '*' else label if label.isascii() else 'xn--' + label.encode('punycode').decode()
                  for label in line.split()[0].removeprefix('!').split('.')]
        names |= {'.'.join(labels[index:]) for index in range(len(labels))} | {'.'.join(['c', *labels])}
    names = sorted(names)
    for start in range(0, len(names), 50):
        steps = []
        for name in names[start:start + 50]:
            labels = name.split('.')
            above = ['.'.join(labels[index:]) for index in range(len(labels))]
            for host in (name, f'h.{name}'):
                steps.append({'op': 'receive', 'url': f'https://{host}/',
                              'fields': [f'a{len(steps)}-{index}=1; Domain={domain}' for index, domain in enumerate(above)]})
        yield {'id': f'S{start:05d}', 'steps': [*steps, {'op': 'jar'}]}


def library(files):
    """The newest version of a library in the Gradle cache, which the builds of this folder fill."""
    gradle = Path(os.environ.get('GRADLE_USER_HOME', Path.home() / '.gradle'))
    found = [file for file in gradle.glob(f'caches/modules-2/files-2.1/{files}') if not file.stem.endswith('-sources')]
    if not found:
        raise SystemExit(f'no {files} in the Gradle cache')
    # The path is <group>/<module>/<version>/<digest>/<file>.
    return str(max(found, key=lambda file: [int(number) for number in re.findall('[0-9]+', file.parts[-3])]))


def json_library(okhttp=False):
    """org.json only carries the cases, so any version will do. The one that check.py names may have left the cache."""
    return library('org.json/json/*/*/json-*.jar')


check.classpath = json_library


def run_kotlin(cases):
    json_jar = json_library()
    with tempfile.TemporaryDirectory(prefix='moonpool-cookies-') as build:
        jar = f'{build}/cookies.jar'
        subprocess.run(['nice', '-n', '15', KOTLINC, '-Werror', '-include-runtime', '-cp', json_jar, '-d', jar,
                        *map(str, SOURCES)], check=True)
        return check.adapter(['java', '-cp', jar + os.pathsep + json_jar,
                              'org.moonpool.android.bridge.Check_cookiesKt', str(LIST)], cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generated', type=int, default=20000, help='how many cases to generate, as many with small limits, and half as many odd ones')
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()

    profile, cases = corpus()
    generated = check.generated_cases(args.generated, args.seed)
    for case in generated:
        case['steps'] = [step for step in case['steps'] if reaches_jar(step)]
    generated += [*check.limited_cases(args.generated, args.seed), *odd_cases(args.generated // 2, args.seed)]
    suffixes = list(suffix_cases())
    compared = inputs(profile, [*generated, *suffixes])

    results = run_kotlin([*inputs(profile, cases), *compared])
    failed = check.verify(cases, results[:len(cases)])
    reference, _ = check.run_reference(compared, LIST, profile['psl']['sha256'])
    differences = check.compare({'reference': reference, 'kotlin': results[len(cases):]})
    print('\n'.join(differences[:10]))
    domains = sum(len(step.get('fields', [])) for case in suffixes for step in case['steps'])
    print(f'{len(generated)} generated cases and {domains} domains from the Public Suffix List compared with the '
          f'reference, {len(differences)} differences')
    return 1 if failed or differences else 0


if __name__ == '__main__':
    sys.exit(main())
