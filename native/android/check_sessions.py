"""Check on the development machine what the native sessions of T49 keep in files, without a device.

Compiles native-http with the Kotlin compiler of Android Studio and runs check_sessions.kt: cookies with an
expiry over several processes, files that cannot be written, read or deleted, calls that wait for their turn, and
how much memory the header of a response needs (T54). Node then compares how the library counts response bodies
with every letter: it has to count what `JSON.stringify` writes, because that decides whether a text is too long.
The libraries come from the Gradle cache, which build_t40.py fills. Requests go to this computer only.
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
        responses = build / 'responses.txt'
        return subprocess.run(['nice', '-n', '15', 'java', '-Dfile.encoding=UTF-8', '-cp', f'{jar}:{classpath}',
                               'org.moonpool.android.http.Check_sessionsKt', str(LIST), str(build / 'files'), str(responses)],
                              check=False).returncode or subprocess.run(
            ['nice', '-n', '15', 'node', str(ROOT / 'check_responses.mjs'), str(responses)], check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
