"""
Who in a built app can reach the browser stores and the pages of its mini apps (T56, "Who else can write into the store")?

    python3 examples/ios-host/tests/audit.py Corner.app

Lists each message to one of these parts of WebKit and Foundation, and the modules whose code sends it, those of every package and
framework in the app included. It needs an app whose symbols have not been removed. What is sent by a name that is put together at
run time does not show.
"""
from pathlib import Path
import json
import re
import sys

from device import run

# What opens, reads or empties a store, what gets into a page or answers for one, and what holds for the whole process.
WATCHED = re.compile(
    r'(?:dataStoreForIdentifier|fetchAllDataStoreIdentifiers|removeDataStoreForIdentifier|defaultDataStore|nonPersistentDataStore|[sS]?e?t?[wW]ebsiteDataStore'
    r'|httpCookieStore|getAllCookies|setCookies?|deleteCookie|fetchDataRecordsOfTypes|removeDataOfTypes|fetchDataOfTypes|restoreData'
    r'|evaluateJavaScript|callAsyncJavaScript|addUserScript|removeAllUserScripts|addScriptMessageHandler\w*|setURLSchemeHandler'
    r'|loadRequest|loadHTMLString|loadData|loadFileURL|loadSimulatedRequest|setNavigationDelegate|setUIDelegate|setInspectable'
    r'|sharedHTTPCookieStorage|sharedCredentialStorage|registerClass|setSharedURLCache)(?::|$)')
MESSAGE = re.compile(r'"?_objc_msgSend\$([\w:]+)"?|Objc (?:message|selector ref): (?:[-+]\[\S+ )?([\w:]+)')
# What the compiler puts between Swift code and an initializer of Objective-C. It belongs to whoever calls it.
BRIDGE = re.compile(r'_\$sSo\w+TO\b')
# The code of a Swift module, of a class of Objective-C, or of a function of C.
SWIFT, CLASS = re.compile(r'\$s(\d+)(\w+)'), re.compile(r'"?[-+]\[(\w+)')


def owner(symbol):
    swift, objective = SWIFT.search(symbol), CLASS.match(symbol)
    return swift[2][:int(swift[1])] if swift else objective[1] if objective else symbol


def binaries(app):
    magic = b'\xcf\xfa\xed\xfe'
    return [file for file in sorted(app.rglob('*')) if file.is_file() and file.open('rb').read(4) == magic]


def audit(app):
    """{module: [what it sends]}"""
    found, bridges, symbol = {}, {}, None
    for file in binaries(Path(app)):
        for line in run('xcrun', 'otool', '-tV', file).splitlines():
            if line.endswith(':') and '\t' not in line:
                symbol = line[:-1]
                continue
            message, bridge = MESSAGE.search(line), BRIDGE.search(line)
            name = message and (message[1] or message[2])
            if name and WATCHED.match(name):
                found.setdefault(symbol if BRIDGE.match(symbol) else owner(symbol), set()).add(name)
            if bridge and not BRIDGE.match(symbol):
                bridges.setdefault(bridge[0], set()).add(owner(symbol))
    for bridge, callers in bridges.items():
        for caller in callers if bridge in found else []:
            found.setdefault(caller, set()).update(found[bridge])
    return {name: sorted(sent) for name, sent in sorted(found.items()) if name not in bridges}


if __name__ == '__main__':
    print(json.dumps(audit(sys.argv[1]), indent=1))
