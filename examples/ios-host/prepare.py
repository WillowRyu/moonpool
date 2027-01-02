"""Puts into the packages of Moonpool what Git does not have: the shared scripts, their digests, and the Public Suffix List.

    python3 examples/ios-host/prepare.py

Run it once before Xcode opens the project, and again after a change in `packages/` or `native-runtime/`. It needs Node and pnpm.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'native/ios'))
from build import copy_script, copy_suffix_list, prepare_host_runtime  # noqa: E402
from build_t41 import CLIENT, TARGET  # noqa: E402

prepare_host_runtime()
copy_suffix_list()
copy_script(TARGET, 'client.js', CLIENT, {'clientBundle': 'client.js', 'guestAdapter': 'guest-adapter.js', 'guestRelay': 'guest-relay.js'})
