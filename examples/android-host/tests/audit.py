"""
Who in a built app can reach the browser stores and the pages of its mini apps (T56, "Who else can write into the store")?

    python3 examples/android-host/tests/audit.py APP.apk

Lists each call to one of these parts of Android and the classes that make it, those of every package in the app included.
A class that the app or an SDK has made out of WebView counts as WebView. Give it a build that was not shrunk: R8 renames and
merges classes, so it hides who calls. What is reached by reflection or from native code does not show, and neither does what an
app loads later.
"""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile
import zipfile

from packages import TOOLS

# What opens, binds, reads or empties a store, and what gets into a page.
WATCHED = re.compile(
    r'L(androidx/webkit/(?:ProfileStore|Profile|WebViewCompat|ServiceWorker\w+|ProxyController|TracingController);\.\w+'
    r'|android/webkit/(?:CookieManager|WebStorage|WebViewDatabase|GeolocationPermissions|ServiceWorkerController|WebSettings);\.\w+'
    r'|android/app/ActivityManager;\.clearApplicationUserData'
    r'|java/net/(?:CookieHandler|Authenticator|ProxySelector);\.setDefault)')
CALL = re.compile(r'L([^;]+);\.([\w<>$-]+)')
# What every other view has too.
NOTHING_SPECIAL = re.compile(r'getContext|getParent|getSettings|getScroll|canScroll|setBackgroundColor|requestRectangleOnScreen')
WEBVIEW = 'android/webkit/WebView'
FOLDER = re.compile(r'const-string.*"[^"]*app_webview[^"]*"')


def listing(*options):
    """What dexdump says, line by line."""
    with subprocess.Popen([TOOLS / 'dexdump', *options], stdout=subprocess.PIPE, text=True, errors='replace') as dump:
        yield from dump.stdout
    if dump.returncode:
        raise SystemExit(f'dexdump could not read {options[-1]}')


def named(line):
    return line.split("'")[1].strip('L;')


def made_out_of_webview(files):
    parents, webviews, name = {}, {WEBVIEW}, None
    for line in (line for file in files for line in listing(file)):
        if line.startswith('  Class descriptor'):
            name = named(line)
        elif line.startswith('  Superclass'):
            parents[name] = named(line)
    while more := {name for name, parent in parents.items() if parent in webviews} - webviews:
        webviews |= more
    return webviews


def audit(apk):
    """{class: [what it calls]}, with the outermost class in the place of those inside it."""
    found, owner = {}, None
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(apk) as app:
        files = [Path(app.extract(name, folder)) for name in app.namelist() if re.fullmatch(r'classes\d*\.dex', name)]
        webviews = made_out_of_webview(files)
        for line in (line for file in files for line in listing('-d', file)):
            if line.startswith('  Class descriptor'):
                owner = named(line).split('$')[0].replace('/', '.')
            elif 'invoke-' in line and (call := CALL.search(line)):
                kind, method = call.groups()
                if kind in webviews and not NOTHING_SPECIAL.match(method):
                    found.setdefault(owner, set()).add(f'WebView.{method}')
                elif WATCHED.search(line):
                    found.setdefault(owner, set()).add(f'{kind.rsplit("/")[-1]}.{method}')
            elif FOLDER.search(line):
                found.setdefault(owner, set()).add('the name app_webview')
    return {owner: sorted(calls) for owner, calls in sorted(found.items())}


if __name__ == '__main__':
    print(json.dumps(audit(sys.argv[1]), indent=2))
