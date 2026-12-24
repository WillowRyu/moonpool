#!/bin/zsh
# Boots the owned AVD headless with two cores, runs each argument as one command, and always shuts it down again.
# Usage: on_emulator.sh "python3 native/android/run_t42_services.py --run first --install" "…"
SDK=~/Library/Android/sdk
ADB=$SDK/platform-tools/adb
SERIAL=emulator-5580
cd ${0:A:h}/../../..
LOG=$PWD/native/android/build/emulator.log
mkdir -p ${LOG:h}
if $ADB devices | grep -q "^$SERIAL"; then echo "$SERIAL is already in use"; exit 1; fi
nice -n 15 $SDK/emulator/emulator -avd Moonpool_C10_Retirement_API37 -port 5580 -no-window -no-audio -no-boot-anim -no-snapshot-save -cores 2 > $LOG 2>&1 &
EMU=$!
stop() {
  $ADB -s $SERIAL emu kill > /dev/null 2>&1
  for i in {1..60}; do kill -0 $EMU 2>/dev/null || break; sleep 0.5; done
  kill -0 $EMU 2>/dev/null && kill $EMU
  echo "emulator stopped after ${SECONDS}s"
}
trap stop EXIT
for i in {1..180}; do
  [[ "$($ADB -s $SERIAL shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == 1 ]] && break
  kill -0 $EMU 2>/dev/null || { echo "the emulator ended"; tail -5 $LOG; exit 1; }
  sleep 1
done
[[ "$($ADB -s $SERIAL emu avd name 2>/dev/null | head -1 | tr -d '\r')" == Moonpool_C10_Retirement_API37 ]] || { echo "another AVD"; exit 1; }
echo "booted after ${SECONDS}s"
for command in "$@"; do
  echo "--- $command (at ${SECONDS}s)"
  eval "nice -n 10 $command" || echo "FAILED: $command"
done
