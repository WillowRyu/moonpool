"""Check on the development machine what the native sessions of T49 keep in files, without a device.

Compiles native-http with the Kotlin compiler of Android Studio and runs check_sessions.kt: cookies with an
expiry over several processes, and files that cannot be written, read or deleted. The libraries come from the
Gradle cache, which build_t40.py fills. No request is sent.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from check_cookies import KOTLINC, LIST, ROOT, json_library, library

SOURCES = [*sorted((ROOT / 'native-http/src/main/kotlin/org/moonpool/android/http').glob('*.kt')), ROOT / 'check_sessions.kt']
ANDROID = Path.home() / 'Library/Android/sdk/platforms/android-37.0/android.jar'


def main():
    with tempfile.TemporaryDirectory(prefix='moonpool-sessions-') as folder:
        build = Path(folder)
        with zipfile.ZipFile(library('com.squareup.okhttp3/okhttp-android/*/*/okhttp.aar')) as archive:
            archive.extract('classes.jar', build)
        # The JSON library comes before the stubs of the platform, which only throw.
        classpath = ':'.join([json_library(), library('com.squareup.okio/okio-jvm/*/*/okio-jvm-*.jar'), str(build / 'classes.jar'), str(ANDROID)])
        jar = build / 'sessions.jar'
        subprocess.run(['nice', '-n', '15', KOTLINC, '-Werror', '-jvm-target', '17', '-include-runtime', '-cp', classpath, '-d', str(jar),
                        *map(str, SOURCES)], check=True)
        (build / 'files').mkdir()
        return subprocess.run(['nice', '-n', '15', 'java', '-cp', f'{jar}:{classpath}', 'org.moonpool.android.http.Check_sessionsKt',
                               str(LIST), str(build / 'files')], check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
