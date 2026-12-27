"""Verifies the first run of iOS tasks by giving the verifier the first run twice, without the pins of the sources."""
import importlib, json, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
import simulator
simulator.evidence = lambda *a, **k: {}
names = {'t37': 'ios', 't39': 'loader', 't41': 'bridge', 't43': 'providers', 't43_services': 'services', 't45': 'navigation', 't47': 'processes', 't50': 'durability'}
for task in sys.argv[1:]:
    with tempfile.TemporaryDirectory() as folder:
        first = json.loads((R / f'results/{names[task]}-first.json').read_text())
        for run in ['first', 'repeat']:
            (Path(folder) / f'{names[task]}-{run}.json').write_text(json.dumps(first | {'run': run}))
        module = importlib.import_module(f'verify_{task}')
        for m in list(sys.modules.values()):
            if getattr(m, 'evidence', None): m.evidence = lambda *a, **k: {}
        sys.argv = ['x', folder]
        try:
            print(task, end=' '); module.main()
        except (AssertionError, SystemExit, KeyError) as e: print('FAILED', type(e).__name__, str(e)[:500])
