import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const read = (relative) => readFile(new URL(relative, import.meta.url), 'utf8');
const vectors = JSON.parse(await read('./reference-app/src/main/assets/t36-vectors.json'));
const adapterSource = await read('./host-runtime/src/main/assets/moonpool/host-adapter.js');
const hostSource = await read('../../native-runtime/dist/host/host.js');

const PORT = 'moonpool.host.outbound';

/** Stands in for the engine's named ports; Kotlin creates the channel first. */
function fakeEngine() {
  const messages = [];
  const waiting = new Set();
  const port = {
    postMessage(message) {
      assert.equal(typeof message, 'string');
      assert.match(message, /^[\x20-\x7e]*$/u, 'port messages are ASCII-only');
      messages.push(JSON.parse(message).text);
      for (const check of waiting) {
        check();
      }
    },
  };
  return {
    messages,
    android: {
      getNamedPort(name) {
        return name === PORT ? Promise.resolve(port) : Promise.reject(new Error('no such port'));
      },
    },
    until(count) {
      return new Promise((resolve, reject) => {
        const check = () => {
          if (messages.length >= count) {
            waiting.delete(check);
            resolve(messages.slice());
          }
        };
        waiting.add(check);
        check();
        setTimeout(
          () => reject(new Error(`expected ${count} texts, got ${messages.length}`)),
          1000,
        );
      });
    },
  };
}

/**
 * A fresh V8 context has the language builtins but no queueMicrotask or timers,
 * like a bare JavaScriptSandbox isolate. Evaluate in the order Kotlin uses.
 */
function loadRuntime() {
  const engine = fakeEngine();
  const realm = vm.createContext({ android: engine.android });
  vm.runInContext(adapterSource, realm);
  vm.runInContext(hostSource, realm);
  return { realm, engine, adapter: realm.__moonpoolAndroidHost };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));
const state = (adapter) => JSON.parse(adapter.state());
const expected = (list) => list.flatMap((vector) => vector.outputs);
const configure = (adapter, key, generation = vectors.documentGeneration, port = PORT) =>
  adapter.configure(JSON.stringify(vectors.configs[key]), generation, port);
// Errors thrown by the runtime come from its own realm, not this one.
const named = (name, pattern) => (error) => error.name === name && pattern.test(error.message);

test('A04/A05: the adapter records bare primitives and proves its load check', async () => {
  const { adapter, realm } = loadRuntime();
  const check = JSON.parse(await adapter.loadCheck());

  assert.equal(check.protocolVersion, '0.2');
  assert.equal(check.endpointFactory, 'function');
  assert.equal(check.namedPorts, true);
  // The record matches an untouched context. V8 itself supplies `console`.
  const bare = vm.createContext({});
  const names = Object.keys(check.primitivesBeforeAdapter);
  assert.deepEqual(names, [
    'queueMicrotask',
    'setTimeout',
    'clearTimeout',
    'console',
    'TextEncoder',
    'structuredClone',
    'window',
    'document',
    'android',
  ]);
  for (const name of names.filter((entry) => entry !== 'android')) {
    assert.equal(check.primitivesBeforeAdapter[name], vm.runInContext(`typeof ${name}`, bare));
  }
  assert.equal(check.primitivesBeforeAdapter.queueMicrotask, 'undefined');
  assert.equal(check.primitivesBeforeAdapter.android, 'object');
  assert.deepEqual(check.microtask, { order: [1, 2, 3], capturedDiagnostics: 1 });
  assert.equal(typeof realm.queueMicrotask, 'function');
  // The load check's own thrown microtask is the one captured diagnostic.
  assert.deepEqual(state(adapter), {
    phase: 'loaded',
    endpoint: false,
    port: false,
    diagnostics: 1,
  });
});

test('A06: guest text before configuration is refused and creates no endpoint', async () => {
  const { adapter, engine } = loadRuntime();

  assert.equal(adapter.receive(vectors.beforeConfiguration), 'refused');
  await settle();
  assert.deepEqual(engine.messages, []);
  assert.equal(state(adapter).endpoint, false);
});

test('A06: guest text is still refused while configuration waits for the port', async () => {
  const { adapter, engine } = loadRuntime();

  const configured = configure(adapter, 'a');
  assert.equal(state(adapter).phase, 'configuring');
  assert.equal(adapter.receive(vectors.a[0].input), 'refused');
  assert.equal(await configured, 'configured');
  await settle();
  assert.deepEqual(engine.messages, []);
});

test('A07: an invalid document generation fails configuration and retires the runtime', async () => {
  const { adapter } = loadRuntime();

  await assert.rejects(
    configure(adapter, 'a', vectors.invalidDocumentGeneration),
    named('TypeError', /document binding/u),
  );
  assert.equal(state(adapter).phase, 'retired');
  assert.equal(adapter.receive(vectors.a[0].input), 'retired');
  await assert.rejects(configure(adapter, 'a'), named('Error', /retired/u));
});

test('A07: a missing port fails configuration and retires the runtime', async () => {
  const { adapter } = loadRuntime();

  await assert.rejects(configure(adapter, 'a', '1', 'other'), named('Error', /no such port/u));
  assert.equal(state(adapter).phase, 'retired');
});

test('a runtime without named ports cannot be configured', async () => {
  const realm = vm.createContext({});
  vm.runInContext(adapterSource, realm);
  vm.runInContext(hostSource, realm);
  const adapter = realm.__moonpoolAndroidHost;

  await assert.rejects(configure(adapter, 'a'), named('Error', /no named message ports/u));
  assert.equal(state(adapter).phase, 'retired');
});

test('configuration is accepted once', async () => {
  const { adapter } = loadRuntime();

  assert.equal(await configure(adapter, 'a'), 'configured');
  await assert.rejects(configure(adapter, 'b'), named('Error', /already configured/u));
});

test('A08: the configured runtime emits the exact vector outputs in order', async () => {
  const { adapter, engine } = loadRuntime();
  await configure(adapter, 'a');

  for (const vector of vectors.a) {
    assert.equal(adapter.receive(vector.input), 'delivered');
  }

  assert.deepEqual(await engine.until(expected(vectors.a).length), expected(vectors.a));
  await settle();
  assert.deepEqual(engine.messages, expected(vectors.a));
});

test('A09/A10: retiring A stops its output and leaves B answering', async () => {
  const a = loadRuntime();
  const b = loadRuntime();
  await configure(a.adapter, 'a');
  await configure(b.adapter, 'b');

  a.adapter.receive(vectors.a[0].input);
  for (const vector of vectors.b) {
    b.adapter.receive(vector.input);
  }
  assert.deepEqual(await a.engine.until(1), expected(vectors.a.slice(0, 1)));
  assert.deepEqual(await b.engine.until(2), expected(vectors.b));

  a.adapter.retire();
  a.adapter.retire();
  assert.deepEqual(state(a.adapter), {
    phase: 'retired',
    endpoint: false,
    port: false,
    diagnostics: 0,
  });
  assert.equal(a.adapter.receive(vectors.a[1].input), 'retired');

  b.adapter.receive(vectors.bAfterARetired[0].input);
  assert.deepEqual(await b.engine.until(3), [
    ...expected(vectors.b),
    ...expected(vectors.bAfterARetired),
  ]);
  await settle();
  assert.equal(a.engine.messages.length, 1);
});

test('retirement while waiting for the port leaves no endpoint', async () => {
  const { adapter, engine } = loadRuntime();

  const configured = configure(adapter, 'a');
  adapter.retire();
  await assert.rejects(configured, named('Error', /retired/u));
  assert.equal(adapter.receive(vectors.a[0].input), 'retired');
  assert.equal(state(adapter).endpoint, false);
  assert.deepEqual(engine.messages, []);
});

test('host-only microtask failures are counted without keeping their messages', async () => {
  const { adapter, realm } = loadRuntime();
  const order = [];
  realm.order = order;

  vm.runInContext(
    "queueMicrotask(() => order.push('a')); queueMicrotask(() => { throw new Error('secret value'); }); queueMicrotask(() => order.push('b'));",
    realm,
  );
  await settle();

  assert.deepEqual(order, ['a', 'b']);
  const text = adapter.state();
  assert.equal(JSON.parse(text).diagnostics, 1);
  assert.doesNotMatch(text, /secret/u);
});

test('like the standard queueMicrotask, a callback result is ignored', async () => {
  const { adapter, realm } = loadRuntime();
  const calls = [];
  realm.calls = calls;

  // A returned thenable must not be adopted: its then would run and its
  // rejection would be counted as a host failure.
  vm.runInContext(
    "queueMicrotask(() => ({ then(resolve, reject) { calls.push('then'); reject(new Error('x')); } }));",
    realm,
  );
  await settle();

  assert.deepEqual(calls, []);
  assert.equal(state(adapter).diagnostics, 0);
});

test('the adapter global cannot be replaced by later scripts', () => {
  const { adapter, realm } = loadRuntime();

  vm.runInContext('globalThis.__moonpoolAndroidHost = null;', realm);
  assert.equal(realm.__moonpoolAndroidHost, adapter);
  assert.equal(Object.isFrozen(adapter), true);
});
