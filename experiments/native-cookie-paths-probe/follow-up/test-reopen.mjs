import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const script = await readFile(new URL('./reopen.js', import.meta.url), 'utf8');
async function observe(phase, marker) {
  const origin = 'moonpool://fixture';
  const window = { origin };
  const writes = [];
  await vm.runInNewContext(script, {
    window,
    parent: {},
    location: { href: `${origin}/child` },
    navigator: {},
    crypto,
    document: { body: { dataset: { phase } } },
    async workerAdmissionData(value) {
      if (value !== undefined) {
        writes.push(value);
        marker = value;
      }
      return marker;
    },
  });
  return { result: window.c09Store, writes };
}
test('provisioning commits a new marker; cold reading never creates or repairs one', async () => {
  const { result, writes } = await observe('seed', null);
  assert.match(result.marker, /^[0-9a-f]{32}$/);
  assert.deepEqual(writes, [result.marker]);
  for (const value of [result.marker, null]) {
    const cold = await observe('reopen', value);
    assert.equal(cold.result.before, value);
    assert.equal(cold.result.marker, value);
    assert.deepEqual(cold.writes, []);
  }
  assert.deepEqual((await observe('seed', 'preexisting')).writes, []);
});

test('the trusted marker page only reads IndexedDB and reports its own challenge and origin', async () => {
  const html = await readFile(new URL('./host-marker.html', import.meta.url), 'utf8');
  const [_, program] = /<script>([\s\S]*?)<\/script>/.exec(html);
  const window = {
    origin: 'moonpool://com.example.paths.child',
    async workerAdmissionData(...args) {
      assert.deepEqual(args, []);
      return 'already committed';
    },
  };
  const url = `${window.origin}/host-marker`;
  await vm.runInNewContext(program.replace('PUBLIC_NONCE', 'test-challenge'), {
    window,
    location: { href: url },
  });
  assert.deepEqual(
    { ...window.c09HostMarker },
    {
      nonce: 'test-challenge',
      origin: window.origin,
      url,
      marker: 'already committed',
    },
  );
});
