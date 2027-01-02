"""Build the bridge app of T41, T43, T45, T47, T50, T52 and T55 and record what it packages.

Runs `pnpm run build:native` and copies the client bundle into the
MoonpoolGuestBridge package, the host bundle into the host runtime and the Public
Suffix List into the native services. It generates the compiled script digests and
builds the package, with the three that it depends on, for the iOS simulator from a
clean state, so every warning is counted. It then links the bridge app against that
library and signs it ad hoc. All of this happens twice, for a debug and for a release
build, and each writes local-results/t41-<configuration>-build-metadata.json with the
hashes of what the app packages and of every source file.
"""
import shutil
import sys

from build import (HOST_SCRIPTS, RESOURCE_BUNDLE, ROOT, SUFFIX_LIST, VECTORS, WORKSPACE, build_app, build_library,
                   copy_files, copy_script, copy_suffix_list, digests, info_plist, jobs, prepare_host_runtime,
                   write_metadata)

sys.path.insert(0, str(ROOT.parent / 'android'))
from build_t40 import nested_manifest  # noqa: E402

CONFIGURATIONS = {'first': 'debug', 'repeat': 'release'}
PACKAGE = ROOT / 'GuestBridge'
TARGET = PACKAGE / 'Sources/MoonpoolGuestBridge'
GUEST_BUNDLE = 'MoonpoolGuestBridge_MoonpoolGuestBridge.bundle'
HTTP_BUNDLE = 'MoonpoolNativeHTTP_MoonpoolNativeHTTP.bundle'
CLIENT = WORKSPACE / 'native-runtime/dist/client/client.js'
PACKAGES = ROOT / 'BridgeApp/Packages'
# T43 uses the mini apps, the request vectors, the service cases and the service of T42. T52 expects the answers of T51, and
# T55 asks the service of T54.
ANDROID = ROOT.parent / 'android/bridge-app/src/main/assets'
SHARED_SOURCES = [ANDROID / 't42-services.json', *(ROOT.parent / 'android' / name for name in [
    't38_fixture.py', 't42_fixture.py', 'check_cookies.py', 'verify_t42_services.py', 'build_t40.py', 'run_t40.py', 'verify_t40.py',
    'run_t54_load.py', 'verify_t51.py'])]
SHARED_PACKAGES = [path for path in (ANDROID / 'moonpool-apps').glob('com.example.*/*')
                   if path.parent.name.split('.')[2] in ('hostile', 'kept', 'limits', 'provider', 'refused', 'service')]
LIBRARY_FILES = HOST_SCRIPTS | {
    f'{HTTP_BUNDLE}/moonpool/{SUFFIX_LIST.name}': SUFFIX_LIST,
    f'{GUEST_BUNDLE}/moonpool/client.js': CLIENT,
    **{f'{GUEST_BUNDLE}/moonpool/{name}': TARGET / 'Resources/moonpool' / name for name in ['guest-adapter.js', 'guest-relay.js']},
}
FIXTURES = {
    **{name: ROOT / 'BridgeApp' / name for name in ['t41-hook.js', 't45-page.js', 't45-ways.json', 't50-hook.js', 't52-page.js', 't55-start.js']},
    't36-vectors.json': VECTORS['t36-vectors.json'],
    'native-text-vectors.json': WORKSPACE / 'packages/protocol/test/fixtures/native-text-vectors.json',
    't42-vectors.json': ANDROID / 't42-vectors.json', 't49-page.js': ANDROID / 't49-page.js',
    't51-page.js': ANDROID / 't51-page.js', 't54-page.js': ANDROID / 't54-page.js', 't51-frames.json': ANDROID / 't51-frames.json',
} | {f'Packages/{path.relative_to(PACKAGES)}': path for path in PACKAGES.rglob('*') if path.is_file()} | {
    f'Packages/{path.relative_to(ANDROID / "moonpool-apps")}': path for path in SHARED_PACKAGES} | {
    'Packages/com.example.hostile.nested/moonpool.json': nested_manifest(),
    'Packages/com.example.kept.a/large.json': b'"' + b'0123456789abcdef' * (1 << 18) + b'"',
    'Packages/com.example.kept.a/small.json': b'"' + b'0' * 4094 + b'"'}
EXECUTABLE = 'MoonpoolBridge'
BUNDLE_ID = 'org.moonpool.ios.bridge'
"""The first run of every task takes the debug build, and the second one the release build that a host app would ship."""
BUILDS = {run: (ROOT / f'build/{configuration}/{EXECUTABLE}.app', ROOT / f'local-results/t41-{configuration}-build-metadata.json')
          for run, configuration in CONFIGURATIONS.items()}


def source_files():
    patterns = ['Package.swift', '*/Package.swift', 'Sources/MoonpoolHostRuntime/*.swift',
                '*/Sources/Moonpool*/*.swift', 'BridgeApp/*.swift', 'BridgeApp/t43-services.json', 'Shared/*.swift',
                '*t41*.py', '*t43*.*', '*t45*.py', '*t47*.py', '*t50.py', '*t52.py', '*t55*.*', 'build.py', 'simulator.py']
    return [*sorted({path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()}), *SHARED_SOURCES]


def main():
    limit = jobs(__doc__)
    sources = digests(source_files())
    prepare_host_runtime()
    copy_suffix_list()
    copy_script(TARGET, 'client.js', CLIENT, {'clientBundle': 'client.js', 'guestAdapter': 'guest-adapter.js', 'guestRelay': 'guest-relay.js'})
    # Without the first, iOS and not the library would stop a page's way to the other site of T45. Without the others,
    # it and not the library would refuse a page the camera and the microphone (T52).
    plist = info_plist(EXECUTABLE, BUNDLE_ID, 'Moonpool bridge', 'MoonpoolBridgeSceneDelegate') | {
        'NSAppTransportSecurity': {'NSAllowsArbitraryLoadsInWebContent': True},
        **{f'NS{what}UsageDescription': 'For the host app alone.' for what in ['Camera', 'Microphone', 'SpeechRecognition']}}
    for run, configuration in CONFIGURATIONS.items():
        app, metadata = BUILDS[run]
        archive, modules, library = build_library(PACKAGE, 'MoonpoolGuestBridge', limit, configuration)
        shutil.rmtree(app, ignore_errors=True)
        for bundle in [RESOURCE_BUNDLE, GUEST_BUNDLE, HTTP_BUNDLE]:
            shutil.copytree(archive.parent / bundle, app / bundle)
        copy_files(FIXTURES, app)
        linked = build_app(app, plist, [*ROOT.glob('BridgeApp/*.swift'), *ROOT.glob('Shared/*.swift')], archive, modules, configuration)
        write_metadata(metadata, app, EXECUTABLE, sources, {'library': library, 'app': linked}, configuration)


if __name__ == '__main__':
    main()
