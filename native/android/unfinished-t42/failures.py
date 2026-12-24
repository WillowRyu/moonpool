"""Verifies one service report and lists every failed check instead of the first. Usage: failures.py <report>"""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verify_t40, verify_t42_services as V
failed = []; count = 0
def require(ok, text):
    global count; count += 1
    if not ok: failed.append(text)
verify_t40.require = V.require = require
report = json.loads(Path(sys.argv[1]).read_text())
print(report.get('error'))
V.verify(report, report['run'])
print(count, 'checks,', len(failed), 'failed'); print('\n'.join(failed[:60]))
