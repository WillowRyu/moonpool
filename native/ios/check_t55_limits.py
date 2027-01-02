"""Check on the development machine what the host keeps for one Portal and which provider calls it runs (SPEC §4.8.1).

Compiles HeldTexts.swift and ProviderCalls.swift for macOS and runs check_t55_limits.swift: the rules one by one, and
long random sequences next to a slow model. native/android/check_limits.py does the same for Android.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
LIBRARY = ROOT / 'Sources/MoonpoolHostRuntime'
SOURCES = [LIBRARY / 'HeldTexts.swift', LIBRARY / 'ProviderCalls.swift', ROOT / 'check_t55_limits.swift']


def main():
    with tempfile.TemporaryDirectory(prefix='moonpool-limits-') as folder:
        program = f'{folder}/program'
        subprocess.run(['nice', '-n', '15', 'swiftc', '-swift-version', '6', '-warnings-as-errors', '-O', '-parse-as-library',
                        '-target', 'arm64-apple-macos15.4', '-module-name', 'CheckLimits', '-o', program, *map(str, SOURCES)], check=True)
        return subprocess.run(['nice', '-n', '15', program], check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
