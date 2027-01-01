"""Check on the development machine what the host keeps for one Portal and which provider calls it runs (SPEC §4.8.1).

Compiles HeldTexts.kt, ProviderCalls.kt and TextBatches.kt with the Kotlin compiler of Android Studio and runs
check_limits.kt: the rules one by one, and long random sequences next to a slow model. P14 of run_t42.py checks the same
through real Portals.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from check_cookies import KOTLINC, ROOT

HOST = ROOT / 'host-runtime/src/main/kotlin/org/moonpool/android/host'
GUEST = ROOT / 'guest-bridge/src/main/kotlin/org/moonpool/android/guest'
SOURCES = [HOST / 'HeldTexts.kt', HOST / 'ProviderCalls.kt', GUEST / 'TextBatches.kt', ROOT / 'check_limits.kt']


def main():
    with tempfile.TemporaryDirectory(prefix='moonpool-limits-') as folder:
        jar = Path(folder) / 'limits.jar'
        subprocess.run(['nice', '-n', '15', KOTLINC, '-Werror', '-jvm-target', '17', '-include-runtime', '-d', str(jar), *map(str, SOURCES)],
                       check=True)
        return subprocess.run(['nice', '-n', '15', 'java', '-cp', str(jar), 'org.moonpool.android.host.Check_limitsKt'], check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
