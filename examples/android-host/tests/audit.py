"""
Who in a built app can reach the browser stores and the pages of its mini apps (T56, "Who else can write into the store")?

    python3 examples/android-host/tests/audit.py APP.apk

Lists each call to one of these parts of Android and the classes that make it, those of every package in the app included.
Give it a build that was not shrunk: R8 renames and merges classes, so it hides who calls. What is reached by reflection or
from native code does not show, and neither does what an app loads later.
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
    r'(Landroidx/webkit/(?:ProfileStore|Profile|WebViewCompat|ServiceWorker\w+|ProxyController|TracingController);\.\w+'
    r'|Landroid/webkit/(?:CookieManager|WebStorage|WebViewDatabase|GeolocationPermissions|ServiceWorkerController|WebSettings);\.\w+'
    # Without what every other view has too.
    r'|Landroid/webkit/WebView;\.(?!getContext|getParent|getSettings|canScroll|setBackgroundColor)[\w<>]+'
    r'|Landroid/app/ActivityManager;\.clearApplicationUserData'
    r'|Ljava/net/(?:CookieHandler|Authenticator|ProxySelector);\.setDefault)')
FOLDER = re.compile(r'const-string.*"[^"]*app_webview[^"]*"')
CLASS = re.compile(r"  Class descriptor  : 'L([^';]+);'")


def audit(apk):
    """{class: [what it calls]}, with the outermost class in the place of those inside it."""
    found = {}
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(apk) as app:
        for name in app.namelist():
            if re.fullmatch(r'classes\d*\.dex', name):
                code = Path(app.extract(name, folder))
                listing = subprocess.Popen([TOOLS / 'dexdump', '-d', code], stdout=subprocess.PIPE, text=True, errors='replace')
                owner = None
                for line in listing.stdout:
                    if line.startswith("  Class descriptor  : '"):
                        owner = CLASS.match(line)[1].split('$')[0].replace('/', '.')
                    elif 'invoke-' in line or 'const-string' in line:
                        call = WATCHED.search(line)
                        if call:
                            kind, _, method = call[1].rpartition(';.')
                            found.setdefault(owner, set()).add(f'{kind.rsplit("/")[-1]}.{method}')
                        elif FOLDER.search(line):
                            found.setdefault(owner, set()).add('the name app_webview')
                if listing.wait():
                    raise SystemExit(f'dexdump could not read {name}')
    return {owner: sorted(calls) for owner, calls in sorted(found.items())}


if __name__ == '__main__':
    print(json.dumps(audit(sys.argv[1]), indent=2))
