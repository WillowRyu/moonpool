"""Check on the development machine how the host hands texts to its engine, without a device.

Compiles AdapterCall.kt with the Kotlin compiler of Android Studio, makes calls with every UTF-16 code unit and
with every order of three special ones, and evaluates them in Node. A letter outside ASCII has to stay one letter:
written as six characters it cost a Portal several times the memory. P08 sends the same texts through the engine.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from check_cookies import KOTLINC, ROOT

SOURCES = [ROOT / 'host-runtime/src/main/kotlin/org/moonpool/android/host/AdapterCall.kt', ROOT / 'check_calls.kt']


def main():
    with tempfile.TemporaryDirectory(prefix='moonpool-calls-') as folder:
        jar, calls = Path(folder) / 'calls.jar', Path(folder) / 'calls.txt'
        subprocess.run(['nice', '-n', '15', KOTLINC, '-Werror', '-jvm-target', '17', '-include-runtime', '-d', str(jar), *map(str, SOURCES)],
                       check=True)
        subprocess.run(['nice', '-n', '15', 'java', '-Dfile.encoding=UTF-8', '-cp', str(jar), 'org.moonpool.android.host.Check_callsKt',
                        str(calls)], check=True)
        return subprocess.run(['nice', '-n', '15', 'node', str(ROOT / 'check_calls.mjs'), str(calls)], check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
