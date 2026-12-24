"""Rewrites the case file with one line for each step where it fits, and invisible characters escaped."""
import json, re, subprocess
from pathlib import Path
ANDROID = Path(__file__).resolve().parents[1]
p = ANDROID / 'bridge-app/src/main/assets/t42-services.json'
c = json.loads(p.read_text())
def line(value):
    text = json.dumps(value, ensure_ascii=False)
    return re.sub('[\x7f-\xa0\u2028\u2029\ufeff]', lambda m: f'\\u{ord(m.group()):04x}', text)
out = ['{"registrations": [', ',\n'.join(line(r) for r in c['registrations']), '], "portals": {']
out.append(',\n'.join(f'{line(n)}: {line(d)}' for n, d in c['portals'].items()))
out.append('}, "cases": [')
cases = []
for case in c['cases']:
    steps = ',\n'.join(line(s) for s in case['steps'])
    cases.append(f'{{\n"id": {line(case["id"])},{chr(10) + '"by": ' + line(case["by"]) + "," if "by" in case else ""}\n"about": {line(case["about"])},\n"steps": [\n{steps}\n]}}')
out.append(',\n'.join(cases))
out.append(']}')
p.write_text('\n'.join(out) + '\n')
assert json.loads(p.read_text()) == c
subprocess.run(['pnpm', 'exec', 'biome', 'format', '--write', str(p)], cwd=ANDROID.parents[1], check=True)
assert json.loads(p.read_text()) == c
print(len(p.read_text().splitlines()), 'lines')
