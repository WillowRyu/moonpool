"""Build the T39 loader app and record what it packages.

Builds the MoonpoolPortalWeb package for the iOS simulator with SwiftPM from a
clean state, so every warning is counted. It then links the loader app against
that library, copies the fixtures byte for byte, signs the app ad hoc and writes
local-results/t39-build-metadata.json with the hashes of what the app packages
and of every source file.
"""
from pathlib import Path
import json
import os
import plistlib
import re
import shutil

from build import ROOT, TRIPLE, info_plist, run, sha256, warnings

PACKAGE = ROOT / 'PortalWeb'
FIXTURES = ROOT / 'LoaderApp/Fixtures'
# T39 answers the same identities, manifests and remote images as T38, from the files T38 packages.
ASSETS = ROOT.parent / 'android/loader-app/src/main/assets'
SHARED = ['t38-vectors.json', 't38-images.json', 'moonpool-apps/com.example.images.a', 'moonpool-apps/com.example.images.b']
APP = ROOT / 'build/MoonpoolLoader.app'
EXECUTABLE = 'MoonpoolLoader'
BUNDLE_ID = 'org.moonpool.ios.loader'
METADATA = ROOT / 'local-results/t39-build-metadata.json'


def source_files():
    # build.py is a source too: its helpers build this app. T38's fixture serves most of the images.
    patterns = ['PortalWeb/Package.swift', 'PortalWeb/Sources/**/*.swift', 'LoaderApp/**/*', '*t39*.py', 'build.py']
    own = {path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()}
    return [*sorted(own), ROOT.parent / 'android/t38_fixture.py']


def packaged(app):
    """The digest of every file in an app except its executable, property list and signature."""
    files = (path for path in app.rglob('*') if path.is_file())
    names = {str(path.relative_to(app)): path for path in files}
    return {name: sha256(path.read_bytes()) for name, path in sorted(names.items())
            if name not in (EXECUTABLE, 'Info.plist', 'PkgInfo') and not name.startswith('_CodeSignature/')}


def counted(result):
    """The warnings of a build. Swift 6.4 colors them even in a file."""
    return warnings(re.sub(r'\x1b\[[0-9;]*m', '', result.stdout + result.stderr))


def main():
    sdk = run(['xcrun', '--sdk', 'iphonesimulator', '--show-sdk-path']).stdout.strip()
    shutil.rmtree(PACKAGE / '.build', ignore_errors=True)
    build = ['swift', 'build', '--package-path', str(PACKAGE), '--triple', TRIPLE, '--sdk', sdk]
    library = run([*build, '--product', 'MoonpoolPortalWeb'])
    # Swift 6.4 puts the module beside the archive, earlier versions into a folder of its own.
    products = Path(run([*build, '--show-bin-path']).stdout.strip())
    modules = next(path.parent for path in products.glob('**/MoonpoolPortalWeb.swiftmodule'))

    shutil.rmtree(APP, ignore_errors=True)
    shutil.copytree(FIXTURES, APP)
    for name in SHARED:
        copy = shutil.copytree if (ASSETS / name).is_dir() else shutil.copyfile
        copy(ASSETS / name, APP / name)
    app = run(['xcrun', '--sdk', 'iphonesimulator', 'swiftc', '-swift-version', '6', '-parse-as-library',
               '-module-name', EXECUTABLE, '-sdk', sdk, '-target', TRIPLE, '-I', str(modules),
               *map(str, sorted((ROOT / 'LoaderApp').glob('*.swift'))),
               str(products / 'libMoonpoolPortalWeb.a'), '-o', str(APP / EXECUTABLE)])
    plist = info_plist() | {
        'CFBundleExecutable': EXECUTABLE, 'CFBundleIdentifier': BUNDLE_ID, 'CFBundleName': 'Moonpool T39',
        # The control page reaches a loopback server, so that a refusal is the policy's and not the platform's.
        'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True},
    }
    scenes = plist['UIApplicationSceneManifest']['UISceneConfigurations']['UIWindowSceneSessionRoleApplication']
    scenes[0]['UISceneDelegateClassName'] = 'MoonpoolLoaderSceneDelegate'
    with (APP / 'Info.plist').open('wb') as file:
        plistlib.dump(plist, file)
    run(['codesign', '--force', '--sign', '-', str(APP)])
    run(['codesign', '--verify', '--deep', '--strict', str(APP)])

    build = run(['xcrun', 'vtool', '-show-build', str(APP / EXECUTABLE)]).stdout
    if 'platform IOSSIMULATOR' not in build or 'minos 17.0' not in build:
        raise SystemExit('unexpected executable platform or deployment target')

    swift = run(['swift', '--version'])
    metadata = {
        'executableSha256': sha256((APP / EXECUTABLE).read_bytes()),
        'packaged': packaged(APP),
        'sources': {os.path.relpath(path, ROOT): sha256(path.read_bytes()) for path in source_files()},
        'warnings': {'library': counted(library), 'app': counted(app)},
        'toolchain': {
            'xcode': ' / '.join(run(['xcodebuild', '-version']).stdout.split('\n')[:2]),
            'swift': (swift.stdout or swift.stderr).splitlines()[0],
            'simulatorSdk': run(['xcrun', '--sdk', 'iphonesimulator', '--show-sdk-version']).stdout.strip(),
            'target': TRIPLE,
        },
    }
    METADATA.parent.mkdir(exist_ok=True)
    METADATA.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + '\n')
    counts = {key: len(value) for key, value in metadata['warnings'].items()}
    print(f'Built {APP.relative_to(ROOT)}; warnings {counts}')


if __name__ == '__main__':
    main()
