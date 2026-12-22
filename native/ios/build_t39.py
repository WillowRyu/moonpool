"""Build the T39 loader app and record what it packages.

Builds the MoonpoolPortalWeb package for the iOS simulator with SwiftPM from a
clean state, so every warning is counted. It then links the loader app against
that library, copies the fixtures byte for byte, signs the app ad hoc and writes
local-results/t39-build-metadata.json with the hashes of what the app packages
and of every source file.
"""
import json
import plistlib
import shutil

from build import ROOT, TRIPLE, info_plist, run, sha256, warnings

PACKAGE = ROOT / 'PortalWeb'
PRODUCTS = PACKAGE / '.build/arm64-apple-ios-simulator/debug'
FIXTURES = ROOT / 'LoaderApp/Fixtures'
# T39 answers the same identities and manifests as T38, from the file T38 packages.
SHARED = ROOT.parent / 'android/loader-app/src/main/assets/t38-vectors.json'
APP = ROOT / 'build/MoonpoolLoader.app'
EXECUTABLE = 'MoonpoolLoader'
BUNDLE_ID = 'org.moonpool.ios.loader'
METADATA = ROOT / 'local-results/t39-build-metadata.json'


def source_files():
    # build.py is a source too: its helpers build this app.
    patterns = ['PortalWeb/Package.swift', 'PortalWeb/Sources/**/*.swift', 'LoaderApp/**/*', '*t39*.py', 'build.py']
    return sorted({path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()})


def packaged(app):
    """The digest of every file in an app except its executable, property list and signature."""
    files = (path for path in app.rglob('*') if path.is_file())
    names = {str(path.relative_to(app)): path for path in files}
    return {name: sha256(path.read_bytes()) for name, path in sorted(names.items())
            if name not in (EXECUTABLE, 'Info.plist', 'PkgInfo') and not name.startswith('_CodeSignature/')}


def main():
    sdk = run(['xcrun', '--sdk', 'iphonesimulator', '--show-sdk-path']).stdout.strip()
    shutil.rmtree(PACKAGE / '.build', ignore_errors=True)
    library = run(['swift', 'build', '--package-path', str(PACKAGE), '--triple', TRIPLE, '--sdk', sdk,
                   '--product', 'MoonpoolPortalWeb'])

    shutil.rmtree(APP, ignore_errors=True)
    shutil.copytree(FIXTURES, APP)
    shutil.copyfile(SHARED, APP / 't38-vectors.json')
    app = run(['xcrun', '--sdk', 'iphonesimulator', 'swiftc', '-swift-version', '6', '-parse-as-library',
               '-module-name', EXECUTABLE, '-sdk', sdk, '-target', TRIPLE, '-I', str(PRODUCTS / 'Modules'),
               *map(str, sorted((ROOT / 'LoaderApp').glob('*.swift'))),
               str(PRODUCTS / 'libMoonpoolPortalWeb.a'), '-o', str(APP / EXECUTABLE)])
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
        'sources': {str(path.relative_to(ROOT)): sha256(path.read_bytes()) for path in source_files()},
        'warnings': {'library': warnings(library.stdout + library.stderr),
                     'app': warnings(app.stdout + app.stderr)},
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
