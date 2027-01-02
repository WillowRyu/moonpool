"""Check on the development machine what the storage of T50 keeps in files, without a simulator.

Compiles the storage of MoonpoolHostRuntime for macOS together with check_t50_storage.swift. For the case of a full
device it makes a disk image of 40 MB in a temporary folder, so that nothing of this computer gets full.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
LIBRARY = ROOT / 'Sources/MoonpoolHostRuntime'
SOURCES = [LIBRARY / 'DeviceStorage.swift', LIBRARY / 'HostProviders.swift', LIBRARY / 'HostService.swift', LIBRARY / 'ValueDatabase.swift',
           ROOT / 'check_t50_system.swift', ROOT / 'check_t50_storage.swift']


def main():
    with tempfile.TemporaryDirectory(prefix='moonpool-storage-') as folder:
        program, spy, image, disk = (f'{folder}/{name}' for name in ['program', 'spy.dylib', 'small.dmg', 'disk'])
        subprocess.run(['clang', '-dynamiclib', '-O', '-o', spy, str(ROOT / 'check_t50_system.c')], check=True)
        subprocess.run(['nice', '-n', '15', 'swiftc', '-swift-version', '6', '-warnings-as-errors', '-O', '-parse-as-library',
                        '-target', 'arm64-apple-macos15.4', '-module-name', 'CheckStorage', '-o', program, *map(str, SOURCES)], check=True)
        subprocess.run(['hdiutil', 'create', '-quiet', '-size', '40m', '-fs', 'APFS', '-volname', 'MoonpoolSmall', image], check=True)
        subprocess.run(['hdiutil', 'attach', '-quiet', '-nobrowse', '-mountpoint', disk, image], check=True)
        try:
            # A program of the system, like nice, would drop the variable.
            return subprocess.run([program, f'{folder}/files', disk], check=False, preexec_fn=lambda: os.nice(15),
                                  env=os.environ | {'DYLD_INSERT_LIBRARIES': spy}).returncode
        finally:
            subprocess.run(['hdiutil', 'detach', '-quiet', disk], check=True)


if __name__ == '__main__':
    sys.exit(main())
