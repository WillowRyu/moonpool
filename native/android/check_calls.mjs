// The second half of check_calls.py: evaluates every script, and compares what the adapter would get.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';

const lines = (await readFile(process.argv[2], 'utf8')).split('\n');
assert.equal(lines.pop(), '');
const context = vm.createContext({ __moonpoolAndroidHost: { echo: (...texts) => texts } });
const hex = (text) =>
  Array.from({ length: text.length }, (_, index) =>
    text.charCodeAt(index).toString(16).padStart(4, '0'),
  ).join('');

const NAME = '__moonpoolAndroidHost.echo("",)'.length;
const LETTERS = 20_000;
let calls = 0;
for (let index = 0; index < lines.length; index += 2) {
  const [, count, script] = lines[index + 1].match(/^(\d+) (.*)$/su);
  const texts = vm.runInContext(script, context);
  assert.equal(texts.length, Number(count));
  assert.equal(Array.from(texts, hex).join(','), lines[index], `call ${calls}`);
  if (texts[0]?.length >= LETTERS && !/["\n]/u.test(texts[0])) {
    assert.equal(script.length, NAME + texts[0].length, 'letters stay as they are');
  }
  calls += 1;
}
console.log(`${calls} calls arrive as they were made`);
