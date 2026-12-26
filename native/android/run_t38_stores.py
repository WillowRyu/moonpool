"""Run the T38 first-registration scenario on the owned emulator and export the report.

Needs what run_t38.py needs, but no fixture. Always starts from cleared app data
and starts the app four times. Each time `am force-stop` kills the process while
its screen is open, so that nothing gets a chance to save: the first time before
WebView has written down its Profiles, which takes it ten seconds, and the other
times after that.
"""
import json
import time

from run_t38 import PACKAGE, arguments, clear, device, retain

# Where WebView writes down its Profiles.
STATE = 'app_webview/pref_store'


def main():
    args = arguments(__doc__)
    adb, build = device(args.install)
    adb('shell', 'am', 'force-stop', PACKAGE)
    clear(adb)

    def inside(*command):
        """What a command prints that runs as the app, in its data directory."""
        return adb('exec-out', 'run-as', PACKAGE, *command, check=False).stdout

    def await_(what, read, seconds=200):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            value = read()
            if value:
                return value
            time.sleep(0.2)
        raise SystemExit('no ' + what)

    def report_of(step):
        try:
            return json.loads(inside('cat', f'files/t38-stores-{step}.json'))
        except json.JSONDecodeError:
            return None

    def files_with(text):
        """The WebView's files that contain the text: the directory of each and what follows."""
        found = inside('grep', '-rlF', text, 'app_webview').splitlines()
        return [name.split('/', 2)[1:] for name in found if name.count('/') > 1]

    steps = []
    for step in range(1, 5):
        begun = time.monotonic()
        adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.StoreActivity', '--ei', 'step', str(step))
        report = await_(f'report of step {step}', lambda: report_of(step))
        if 'error' in report:
            raise SystemExit(report['error'])

        def written():
            """The Profiles that the next process will find. Every app has the default one."""
            state = inside('cat', STATE)
            return [name for name in report['profiles'] if name == 'Default' or name in state]

        if step == 1:
            marks = {'first': report['first']['page']['mark'], 'host': report['host']['mark']}
            # The last thing to reach the disk. A process that dies before that leaves less for the next Profile.
            await_('local storage on the disk', lambda: all(
                any(rest.startswith('Local Storage/') for _, rest in files_with(mark)) for mark in marks.values()), 10)
        else:
            await_('list of Profiles', lambda: written() == report['profiles'], 40)
        # Android would start a process again that only died with its screen open.
        adb('shell', 'am', 'force-stop', PACKAGE)
        report['seconds'] = round(time.monotonic() - begun, 1)
        report['directories'] = sorted(name for name in inside('ls', '-1', 'app_webview').replace('\\', '').splitlines()
                                       if name.startswith('Profile'))
        report['written'] = written()
        steps.append(report)
        if step == 2:
            marks['halted'] = report['halted']['left']['mark']
        report['filesWithMarkOf'] = {name: sorted({directory for directory, _ in files_with(mark)})
                                     for name, mark in marks.items()}
    out = retain({'run': args.run, 'steps': steps} | build, f'stores-{args.run}.json')
    print(f'T38 stores {args.run}: {len(steps)} steps; {out}')


if __name__ == '__main__':
    main()
