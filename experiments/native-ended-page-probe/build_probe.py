"""Build the probe's app with the real Portal library and record what was built.

Uses the steps of native/ios/build.py: SwiftPM builds MoonpoolPortalWeb for the
simulator from a clean state, and swiftc links the app against it. Writes
local-results/build.json.
"""
from pathlib import Path
import json
import shutil
import sys

ROOT = Path(__file__).resolve().parent
IOS = ROOT.parents[1] / 'native/ios'
sys.path.insert(0, str(IOS))
import build as ios  # noqa: E402

APP = ROOT / 'build/MoonpoolEndedPage.app'
EXECUTABLE = 'MoonpoolEndedPage'
BUNDLE_ID = 'org.moonpool.ios.endedpage'
METADATA = ROOT / 'local-results/build.json'


def sources():
    own = [ROOT / name for name in ['build_probe.py', 'run_probe.py', 'page.html', 'ios/Probe.swift']]
    own += [IOS / 'Shared/Stage.swift', IOS / 'PortalWeb/Package.swift']
    paths = [*own, *(IOS / 'PortalWeb/Sources').rglob('*.swift')]
    return {str(path.relative_to(ROOT.parents[1])): ios.sha256(path.read_bytes()) for path in sorted(paths)}


def main():
    before = sources()
    archive, modules, library = ios.build_library(IOS / 'PortalWeb', 'MoonpoolPortalWeb', ios.jobs(__doc__))
    shutil.rmtree(APP, ignore_errors=True)
    ios.copy_files({'page.html': ROOT / 'page.html'}, APP)
    plist = ios.info_plist(EXECUTABLE, BUNDLE_ID, 'Ended page', 'EndedPageSceneDelegate') | {
        # The page asks a loopback server for its images.
        'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True},
    }
    app = ios.build_app(APP, plist, [ROOT / 'ios/Probe.swift', IOS / 'Shared/Stage.swift'], archive, modules)
    if sources() != before:
        raise SystemExit('a source file changed during the build')
    swift = ios.run(['swift', '--version'])
    METADATA.parent.mkdir(exist_ok=True)
    METADATA.write_text(json.dumps({
        'sources': before,
        'executableSha256': ios.sha256((APP / EXECUTABLE).read_bytes()),
        'warnings': library + app,
        'xcode': ' / '.join(ios.run(['xcodebuild', '-version']).stdout.split('\n')[:2]),
        'swift': (swift.stdout or swift.stderr).splitlines()[0],
        'target': ios.TRIPLE,
    }, indent=2) + '\n')
    print(f'Built {APP.name} with {len(library + app)} warnings')


if __name__ == '__main__':
    main()
