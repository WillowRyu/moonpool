// The second half of check_sessions.py: the results of requests are what JSON.stringify writes.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const lines = (await readFile(process.argv[2], 'utf8')).split('\n');
assert.equal(lines.pop(), '');
for (let index = 0; index < lines.length; index += 2) {
  const bodyText = (lines[index].match(/.{4}/gu) ?? [])
    .map((unit) => String.fromCharCode(Number.parseInt(unit, 16)))
    .join('');
  const result = { status: 200, headers: { server: 'x' }, bodyText };
  assert.equal(lines[index + 1], JSON.stringify({ kind: 'result', result }), lines[index]);
}
console.log(`${lines.length / 2} responses are written as JSON.stringify does`);
