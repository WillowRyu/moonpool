"""Check on the development machine what the native sessions of T50 keep in files, without a simulator.

Compiles MoonpoolNativeHTTP for macOS together with check_t50_sessions.swift, which goes through the cases of
native/android/check_sessions.kt: cookies with an expiry over several processes, and files that cannot be written, read
or deleted. No request is sent.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

from check_t43_cookies import LIBRARY, ROOT, android


def main():
    with tempfile.TemporaryDirectory(prefix='moonpool-sessions-') as folder:
        program, spy = f'{folder}/program', f'{folder}/spy.dylib'
        # Where the library looks for the list in an app.
        bundle = Path(folder) / 'MoonpoolNativeHTTP_MoonpoolNativeHTTP.bundle/moonpool'
        bundle.mkdir(parents=True)
        shutil.copy(android.LIST, bundle / 'public_suffix_list.dat')
        subprocess.run(['clang', '-dynamiclib', '-O', '-o', spy, str(ROOT / 'check_t50_system.c')], check=True)
        subprocess.run(['nice', '-n', '15', 'swiftc', '-swift-version', '6', '-warnings-as-errors', '-O', '-parse-as-library',
                        '-target', 'arm64-apple-macos15.4', '-module-name', 'CheckSessions', '-o', program,
                        *map(str, sorted(LIBRARY.glob('*.swift'))), str(ROOT / 'check_t50_system.swift'),
                        str(ROOT / 'check_t50_sessions.swift')], check=True)
        # A program of the system, like nice, would drop the variable.
        return subprocess.run([program, str(android.LIST), f'{folder}/files'], check=False, preexec_fn=lambda: os.nice(15),
                              env=os.environ | {'DYLD_INSERT_LIBRARIES': spy}).returncode


if __name__ == '__main__':
    sys.exit(main())
