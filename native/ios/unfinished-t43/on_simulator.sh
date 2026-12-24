#!/bin/zsh
# Boots the owned simulator, runs each argument as one command, and always shuts it down again.
# Usage: on_simulator.sh "python3 native/ios/run_t37.py …" "…"
cd "${0:A:h}/../../.."
UDID=$(python3 -c "import json; print(json.load(open('native/ios/local-results/ios-ownership.json'))['owned'])") || exit 1
state() { xcrun simctl list devices | grep $UDID | grep -o "(Booted)\|(Shutdown)" }
[[ "$(state)" == "(Shutdown)" ]] || { echo "the owned simulator is $(state)"; exit 1; }
stop() { xcrun simctl shutdown $UDID; echo "simulator $(state) after ${SECONDS}s"; }
trap stop EXIT
xcrun simctl boot $UDID && xcrun simctl bootstatus $UDID > /dev/null || exit 1
echo "booted after ${SECONDS}s"
for command in "$@"; do
  echo "--- $command (at ${SECONDS}s)"
  eval "nice -n 10 $command" || echo "FAILED: $command"
done
