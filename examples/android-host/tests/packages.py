"""What the checks build themselves: the example with other files in its mini app, two neighbours that want the address of a link, and a tool."""
from pathlib import Path
import os
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
SDK = Path(os.environ.get('ANDROID_HOME', Path.home() / 'Library/Android/sdk'))
TOOLS = SDK / 'build-tools/36.0.0'
JAR = SDK / 'platforms/android-36/android.jar'
KEYSTORE = Path.home() / '.android/debug.keystore'
WEB_PAGES = {
    # Any web page, so Android takes it for a browser.
    'browser': '<data android:scheme="http" /><data android:scheme="https" />',
    # The shop's pages only, like an app that the shop has made.
    'claimer': '<data android:scheme="https" android:host="corner.example" />',
}


def run(*command, **options):
    # dexdump prints Java's own kind of UTF-8, which Python does not read.
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, errors='replace', **options)
    if done.returncode:
        raise SystemExit(f'{command[0]} failed: {done.stdout}{done.stderr}')
    return done.stdout


def compiled(sources, target):
    """Java for a computer and then for Android. [target] is a folder or a .jar file."""
    with tempfile.TemporaryDirectory() as folder:
        run('javac', '--release', '17', '-cp', JAR, '-d', folder, *sources.glob('*.java'))
        run(TOOLS / 'd8', '--min-api', '31', '--lib', JAR, '--output', target, *Path(folder).rglob('*.class'))
    return target


def sign(apk):
    """Like every debug build: with the key that each developer has, whose password is known to all."""
    run(TOOLS / 'apksigner', 'sign', '--ks', KEYSTORE, '--ks-pass', 'pass:android', apk)


def with_files(apk, changes, target):
    """The same app with other files in it: [changes] makes the new bytes of a path from the old ones, or None to leave it out."""
    with tempfile.TemporaryDirectory() as folder:
        loose = Path(folder) / 'loose.apk'
        with zipfile.ZipFile(apk) as before, zipfile.ZipFile(loose, 'w') as after:
            assert set(changes) <= set(before.namelist()), changes.keys()
            for entry in before.infolist():
                new = changes.get(entry.filename, lambda text: text)(before.read(entry))
                if new is not None and not entry.filename.startswith('META-INF/CERT'):
                    after.writestr(entry.filename, new, compress_type=entry.compress_type)
        run(TOOLS / 'zipalign', '-f', '-P', '16', '4', loose, target)
    sign(target)
    return target


def neighbour(name, target):
    """A small app that shows what it was given. It is the browser, or has claimed the pages of the shop. Each can also be the
    password manager of the device."""
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        manifest = (HERE / 'neighbour/AndroidManifest.xml').read_text()
        (folder / 'AndroidManifest.xml').write_text(manifest.replace('NAME', name).replace('WEB_PAGES', WEB_PAGES[name]))
        compiled(HERE / 'neighbour', folder)
        run(TOOLS / 'aapt2', 'link', '-o', folder / 'loose.apk', '-I', JAR, '--manifest', folder / 'AndroidManifest.xml',
            '--min-sdk-version', '31', '--target-sdk-version', '36')
        with zipfile.ZipFile(folder / 'loose.apk', 'a') as apk:
            apk.write(folder / 'classes.dex', 'classes.dex')
        run(TOOLS / 'zipalign', '-f', '4', folder / 'loose.apk', target)
    sign(target)
    return target
