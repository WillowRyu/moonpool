"""Check the Swift cookie jar on the development machine, without a simulator.

Compiles MoonpoolNativeHTTP for macOS and replays the cases of
native/android/check_cookies.py: the corpus of the cookie profile and a few
deletions with their expected results, and then generated cases and the names of
the Public Suffix List, for which the Java reference has to do the same in every
step. The bridge app replays the first group again on iOS.
"""
from pathlib import Path
import argparse
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'android'))
import check_cookies as android  # noqa: E402

LIBRARY = ROOT / 'NativeHTTP/Sources/MoonpoolNativeHTTP'
PROGRAM = [ROOT / 'BridgeApp/CookieReplay.swift', ROOT / 'check_t43_cookies.swift']


def compile_program(folder, sources):
    """Links `sources` with the library, which imports nothing that macOS does not have."""
    swiftc = ['nice', '-n', '15', 'swiftc', '-swift-version', '6', '-warnings-as-errors', '-O', '-parse-as-library',
              '-target', 'arm64-apple-macos15.4']
    name = 'MoonpoolNativeHTTP'
    subprocess.run([*swiftc, '-module-name', name, '-emit-library', '-static', '-emit-module',
                    '-emit-module-path', f'{folder}/{name}.swiftmodule', '-o', f'{folder}/lib{name}.a',
                    *map(str, sorted(LIBRARY.glob('*.swift')))], check=True)
    subprocess.run([*swiftc, '-I', folder, '-L', folder, f'-l{name}', '-o', f'{folder}/program', *map(str, sources)],
                   check=True)
    return f'{folder}/program'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generated', type=int, default=20000, help='how many cases to generate, as many with small limits, and half as many odd ones')
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()

    profile, cases = android.corpus()
    generated = android.check.generated_cases(args.generated, args.seed)
    for case in generated:
        case['steps'] = [step for step in case['steps'] if android.reaches_jar(step)]
    generated += [*android.check.limited_cases(args.generated, args.seed), *android.odd_cases(args.generated // 2, args.seed),
                  *android.suffix_cases()]
    compared = android.inputs(profile, generated)

    with tempfile.TemporaryDirectory(prefix='moonpool-cookies-') as folder:
        command = [compile_program(folder, PROGRAM), str(android.LIST)]
        results = android.check.adapter(command, [*android.inputs(profile, cases), *compared])
    failed = android.check.verify(cases, results[:len(cases)])
    reference, _ = android.check.run_reference(compared, android.LIST, profile['psl']['sha256'])
    differences = android.check.compare({'reference': reference, 'swift': results[len(cases):]})
    print('\n'.join(differences[:10]))
    print(f'{len(compared)} cases compared with the reference, {len(differences)} differences')
    return 1 if failed or differences else 0


if __name__ == '__main__':
    sys.exit(main())
