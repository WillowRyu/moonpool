"""Build the iOS app of the capacity probe with the real libraries, as a release build, and record what was built.

Uses the steps of native/ios/build.py. Writes local-results/ios-build.json.
"""
from pathlib import Path
import json
import shutil
import sys

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
IOS = WORKSPACE / 'native/ios'
sys.path.insert(0, str(IOS))
import build as ios  # noqa: E402
from build_t41 import CLIENT, GUEST_BUNDLE, HTTP_BUNDLE, PACKAGE, TARGET  # noqa: E402

APP = ROOT / 'build/MoonpoolCapacity.app'
EXECUTABLE = 'MoonpoolCapacity'
BUNDLE_ID = 'org.moonpool.ios.capacity'
METADATA = ROOT / 'local-results/ios-build.json'
APPS = [f'com.example.capacity.{letter}' for letter in 'abcdefghijkl']


def manifest(app):
    return json.dumps({'manifestVersion': 1, 'id': app, 'name': 'Capacity', 'version': '1.0.0', 'entry': 'index.html',
                       'protocolVersion': '0.2', 'permissions': ['storage']}).encode()


def packages():
    """Twelve mini apps with the same page."""
    page = {path.name: path.read_bytes() for path in (ROOT / 'page').iterdir()}
    return {f'{app}/{name}': content for app in APPS for name, content in (page | {'moonpool.json': manifest(app)}).items()}


def sources():
    own = [ROOT / name for name in ['build_ios.py', 'ios/Probe.swift']] + sorted((ROOT / 'page').iterdir())
    library = [path for pattern in ['Package.swift', '*/Package.swift', 'Sources/MoonpoolHostRuntime/*.swift', '*/Sources/Moonpool*/*.swift',
                                    '*/Sources/Moonpool*/Resources/moonpool/*.js', 'Shared/*.swift'] for path in IOS.glob(pattern)]
    return {str(path.relative_to(WORKSPACE)): ios.sha256(path.read_bytes()) for path in [*own, *sorted(library)]}


def main():
    limit = ios.jobs(__doc__)
    ios.prepare_host_runtime()
    ios.copy_suffix_list()
    ios.copy_script(TARGET, 'client.js', CLIENT, {'clientBundle': 'client.js', 'guestAdapter': 'guest-adapter.js', 'guestRelay': 'guest-relay.js'})
    before = sources()
    archive, modules, library = ios.build_library(PACKAGE, 'MoonpoolGuestBridge', limit, 'release')
    shutil.rmtree(APP, ignore_errors=True)
    for bundle in [ios.RESOURCE_BUNDLE, GUEST_BUNDLE, HTTP_BUNDLE]:
        shutil.copytree(archive.parent / bundle, APP / bundle)
    ios.copy_files({f'Packages/{name}': content for name, content in packages().items()}, APP)
    plist = ios.info_plist(EXECUTABLE, BUNDLE_ID, 'Capacity', 'CapacitySceneDelegate')
    app = ios.build_app(APP, plist, [ROOT / 'ios/Probe.swift', *IOS.glob('Shared/*.swift')], archive, modules, 'release')
    if sources() != before:
        raise SystemExit('a source file changed during the build')
    METADATA.parent.mkdir(exist_ok=True)
    METADATA.write_text(json.dumps({
        'sources': before, 'configuration': 'release', 'executableSha256': ios.sha256((APP / EXECUTABLE).read_bytes()), 'warnings': library + app,
        'xcode': ' / '.join(ios.run(['xcodebuild', '-version']).stdout.split('\n')[:2]), 'target': ios.TRIPLE,
    }, indent=2) + '\n')
    print(f'Built {APP.name}:', '\n'.join(library + app) or 'no warnings')


if __name__ == '__main__':
    main()
