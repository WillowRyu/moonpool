#!/bin/zsh
# on_simulator.sh <udid> "cmd1" "cmd2" ... : boots one of Moonpool's simulators, runs the commands, shuts it down.
case $1 in 57E38870-6FB2-4CCB-AE9F-ADCD8006B736|2E190BEB-4302-43E2-A19A-14D64BE51E29) ;; *) echo "not ours"; exit 1;; esac
export UDID=$1; shift
xcrun simctl boot $UDID || exit 1; xcrun simctl bootstatus $UDID -b >/dev/null
for c in "$@"; do nice -n 10 sh -c "$c"; done
xcrun simctl shutdown $UDID; xcrun simctl list devices booted | grep Booted
