"""The example app with something changed in it, for the cases that need a broken, a hostile or a strange one."""
from pathlib import Path
import shutil

from device import run


def with_files(app, changes, folder):
    """The same app with other files in it: [changes] makes the new bytes of a path from the old ones, or None to leave it out."""
    target = Path(folder) / app.name
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(app, target, symlinks=True)
    for name, change in changes.items():
        new = change((target / name).read_bytes())
        if new is None:
            (target / name).unlink()
        else:
            (target / name).write_bytes(new)
    # Like Xcode for a simulator: without the key of anybody. What the app may do stays as it was.
    run('codesign', '--force', '--sign', '-', '--preserve-metadata=identifier,entitlements,flags', target)
    return target
