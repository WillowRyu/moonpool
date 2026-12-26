"""The merged cases on the desktop: what differs from the file, and which own fields does the client send?"""
import json, sys, time
from collections import Counter
import desk
import t43_services, verify_t42_services as V
started = time.time(); program = desk.build(desk.OUT); print(f'built in {time.time() - started:.0f} s')
file = desk.selected(t43_services.service_cases(), sys.argv[1:])
started = time.time(); result, places, outcomes, receipts = desk.run(program, file, t43_services.Fixture)
print(result.stdout[-2000:], result.stderr[-2000:], f'ran in {time.time() - started:.1f} s')
class Expected(V.Expected):
    def outcome(self, step):
        serve = step.get('serve', {})
        outcome = super().outcome(step | {'serve': serve.get('next', serve)})
        text = outcome.get('value', {}).get('bodyText')
        if isinstance(text, str) and text.startswith('\ufeff'):
            outcome['value']['bodyText'] = {'length': len(text.encode('utf-16-le')) // 2, 'sha256': V.sha256(text.encode('utf-16-le'))}
        return outcome
def compared(outcomes): return {k: [V.error(o['kind'], 'http.request') if o and o.get('kind', 'failed') != 'failed' else o for o in v] for k, v in outcomes.items()}
expected = Expected(places); seen = compared(outcomes)
for case in file['cases']:
    steps = {s['request']: s for s in case['steps'] if 'request' in s}
    for step, outcome in zip(case['steps'], seen[case['id']]):
        called = steps[step['answered']] if 'answered' in step else step
        wanted = expected.outcome(called) if ('request' in called or 'call' in called) and 'later' not in step else None
        if outcome != wanted: print(case['id'], json.dumps(step, ensure_ascii=False)[:200], '\n      wanted', json.dumps(wanted, ensure_ascii=False)[:300], '\n      seen  ', json.dumps(outcome, ensure_ascii=False)[:300])
print('left', receipts.left, 'asked', receipts.asked, 'registrations', [t for t, ok in zip(file['registrations'], receipts.registrations) if t['valid'] != ok])
hits = Counter((e['case'], e['step']) for e in receipts if 'method' in e)
wanted = Counter()
for c in file['cases']:
    for s in c['steps']:
        if 'request' in s and expected.receipt(c, s): wanted[c['id'], s['request']] += s.get('times', 1)
print('receipts', {k: (wanted[k], hits[k]) for k in wanted | hits if wanted[k] != hits[k]})
shapes = Counter()
for e in receipts:
    if 'method' not in e: continue
    case = next(c for c in file['cases'] if c['id'] == e['case']); step = next(s for s in case['steps'] if s.get('request') == e['step'])
    base = expected.receipt(case, step)
    a = {n.lower(): v for n, v in base['headers']}; b = {n: v.strip(' ') for n, v in e['headers']}
    shapes[e['listener'], e['method'], 'body' if e['body'] else '-', json.dumps({n: v for n, v in b.items() if a.get(n.lower()) != v}), json.dumps({n: v for n, v in a.items() if n not in {x.lower() for x in b}})] += 1
for shape, count in shapes.most_common(): print(count, *shape)
(desk.OUT / 'receipts.json').write_text(json.dumps(receipts, indent=1, ensure_ascii=False))
