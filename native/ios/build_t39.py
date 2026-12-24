"""Build the T39 loader app and record what it packages.

Builds the MoonpoolPortalWeb package, with the one that it depends on, for the iOS
simulator with SwiftPM from a clean state, so every warning is counted. It then
links the loader app against that library, copies the fixtures byte for byte, signs
the app ad hoc and writes local-results/t39-build-metadata.json with the hashes of
what the app packages and of every source file.
"""
from pathlib import Path
import shutil

from build import (ROOT, build_app, build_library, copy_files, copy_suffix_list, digests, info_plist, jobs,
                   write_metadata)

PACKAGE = ROOT / 'PortalWeb'
FIXTURES = ROOT / 'LoaderApp/Fixtures'
# T39 answers the same identities, manifests and remote images as T38, from the files T38 packages.
ASSETS = ROOT.parent / 'android/loader-app/src/main/assets'
SHARED = ['t38-vectors.json', 't38-images.json', 'moonpool-apps/com.example.images.a', 'moonpool-apps/com.example.images.b']
APP = ROOT / 'build/MoonpoolLoader.app'
EXECUTABLE = 'MoonpoolLoader'
BUNDLE_ID = 'org.moonpool.ios.loader'
METADATA = ROOT / 'local-results/t39-build-metadata.json'


def packaged_files():
    """Everything in the app besides its executable, property list and signature: names and sources."""
    shared = [path for name in SHARED for path in [ASSETS / name, *(ASSETS / name).rglob('*')]]
    return {str(path.relative_to(folder)): path for folder, paths in [(FIXTURES, FIXTURES.rglob('*')), (ASSETS, shared)]
            for path in paths if path.is_file()}


def source_files():
    # The helpers of the other two scripts build and run this app. T38's fixture serves most of the images.
    patterns = ['PortalWeb/Package.swift', 'PortalWeb/Sources/**/*.swift', 'NativeHTTP/Package.swift',
                'NativeHTTP/Sources/**/*.swift', 'LoaderApp/**/*', 'Shared/*.swift', '*t39*.py', 'build.py',
                'simulator.py']
    own = {path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()}
    return [*sorted(own), ROOT.parent / 'android/t38_fixture.py']


def main():
    limit = jobs(__doc__)
    sources = digests(source_files())
    copy_suffix_list()
    archive, modules, library = build_library(PACKAGE, 'MoonpoolPortalWeb', limit)
    shutil.rmtree(APP, ignore_errors=True)
    copy_files(packaged_files(), APP)
    plist = info_plist(EXECUTABLE, BUNDLE_ID, 'Moonpool T39', 'MoonpoolLoaderSceneDelegate') | {
        # The control page reaches a loopback server, so that a refusal is the policy's and not the platform's.
        'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True},
    }
    app = build_app(APP, plist, [*ROOT.glob('LoaderApp/*.swift'), *ROOT.glob('Shared/*.swift')], archive, modules)
    write_metadata(METADATA, APP, EXECUTABLE, sources, {'library': library, 'app': app})


if __name__ == '__main__':
    main()
