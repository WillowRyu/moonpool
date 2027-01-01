// The second half of check_sessions.py: a response is counted as JSON.stringify would write it.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const lines = (await readFile(process.argv[2], 'utf8')).split('\n');
assert.equal(lines.pop(), '');
for (let index = 0; index < lines.length; index += 2) {
  const body = (lines[index].match(/.{4}/gu) ?? [])
    .map((unit) => String.fromCharCode(Number.parseInt(unit, 16)))
    .join('');
  const [length, text] = lines[index + 1].split(/ (.*)/u);
  assert.equal(Number(length), JSON.stringify(body).length, lines[index]);
  // Only the body stands beside the text.
  const result = { status: 200, headers: { server: 'x' } };
  assert.deepEqual(JSON.parse(text), { kind: 'result', result });
}
console.log(`${lines.length / 2} responses are counted as JSON.stringify writes them`);
