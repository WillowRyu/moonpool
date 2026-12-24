"""Changes retained reports in many small ways and lists what a verifier does not notice.
Usage: alter.py <folder of the verifier> <module> <report name> <results folder> [samples of each long list] [processes]
"""
import importlib, io, json, multiprocessing, random, sys, time, contextlib
from pathlib import Path
sys.dont_write_bytecode = True
FOLDER, MODULE, NAME, RESULTS = sys.argv[1:5]
SAMPLES = int(sys.argv[5]) if len(sys.argv) > 5 else 12
PROCESSES = int(sys.argv[6]) if len(sys.argv) > 6 else 8
FILE = Path(RESULTS) / NAME
sys.path.insert(0, FOLDER)
ORIGINAL = Path.read_text

def walk(value, path=()):
    """Every place of the report, with a few of the elements of each long list."""
    if isinstance(value, dict):
        for key in value:
            yield (*path, key); yield from walk(value[key], (*path, key))
    elif isinstance(value, list):
        numbers = range(len(value))
        if len(value) > SAMPLES:
            numbers = sorted(random.Random(len(path)).sample(numbers, SAMPLES))
        for number in numbers:
            yield (*path, number); yield from walk(value[number], (*path, number))

def changed(value):
    if isinstance(value, bool): return not value
    if isinstance(value, (int, float)): return value + 1
    if isinstance(value, str): return value + 'x'
    if value is None: return 'x'
    if isinstance(value, dict): return value | {'extra': 1}
    return value + [value[-1] if value else 'x']

def start():
    global module, report, TEXT
    module = importlib.import_module(MODULE)
    report = json.loads(ORIGINAL(FILE, encoding='utf-8'))
    def read_text(self, *args, **kwargs):
        return TEXT if self.name == NAME and self.parent == FILE.parent else ORIGINAL(self, *args, **kwargs)
    Path.read_text = read_text

def noticed():
    global TEXT
    TEXT = json.dumps(report, ensure_ascii=False)
    sys.argv = [MODULE, RESULTS]
    with contextlib.redirect_stdout(io.StringIO()):
        try: module.main()
        except (AssertionError, SystemExit) as error: return str(error)[:90] or 'exit'
        except Exception as error: return f'{type(error).__name__}: {error}'[:90]
    return None

def attempt(task):
    kind, path = task
    if kind == 'none': return task, noticed()
    holder = report
    for key in path[:-1]: holder = holder[key]
    key, value = path[-1], holder[path[-1]]
    if kind == 'changed':
        holder[key] = changed(value); result = noticed(); holder[key] = value
    elif isinstance(holder, dict):
        items = list(holder.items()); del holder[key]; result = noticed(); holder.clear(); holder.update(items)
    else:
        holder.pop(key); result = noticed(); holder.insert(key, value)
    return task, result

if __name__ == '__main__':
    began = time.time()
    places = list(walk(json.loads(ORIGINAL(FILE, encoding='utf-8'))))
    def leaf(path):
        value = whole
        for key in path: value = value[key]
        return not isinstance(value, (dict, list))
    whole = json.loads(ORIGINAL(FILE, encoding='utf-8'))
    tasks = [('none', ())] + [(kind, path) for path in places for kind in ['changed', 'removed'] if kind == 'removed' or leaf(path)]
    with multiprocessing.get_context('fork').Pool(PROCESSES, start) as pool:
        results = pool.map(attempt, tasks, chunksize=8)
    print('unchanged report:', results[0][1] or 'passes')
    missed = [task for task, result in results[1:] if result is None]
    print(f'{NAME}: {len(tasks) - 1} changes, {len(missed)} not noticed, {time.time() - began:.0f} s')
    for kind, path in missed: print('  ', kind, '/'.join(map(str, path)))
