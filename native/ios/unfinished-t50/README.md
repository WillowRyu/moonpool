# Temporary helpers of T50

They go away before T50 is merged. [HANDOFF.md](../../../HANDOFF.md) has the state of the task.

- `defects.py <kind[:index]>…` plants defects one at a time, runs the check that should notice, and restores the sources. The kinds `storage` and
  `sessions` run on the Mac. `model` and `app` need the owned simulator. Edit no source while it runs. If it is stopped, look at `git diff`.
- `on_simulator.sh <udid> "command"…` boots one of Moonpool's simulators, runs the commands and shuts it down.
- `checkfirst.py t39 t50 …` verifies a first run alone. T39, T41, T45 and T47 then fail in "repeat" only, because they get the same run twice.
