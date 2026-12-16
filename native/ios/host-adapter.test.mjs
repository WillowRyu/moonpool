import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const read = (relative) => readFile(new URL(relative, import.meta.url), 'utf8');
// T37 uses the vectors T36 retained, so both platforms answer the same inputs.
const vectors = JSON.parse(await read('../android/reference-app/src/main/assets/t36-vectors.json'));
const adapterSource = await read(
  './Sources/MoonpoolHostRuntime/Resources/moonpool/host-adapter.js',
);
const hostSource = await read('../../native-runtime/dist/host/host.js');

/** Stands in for the Swift block that configure receives as its sink. */
function fakeSink() {
  const calls = [];
  const waiting = new Set();
  const sink = (value) => {
    calls.push(value);
    for (const check of waiting) {
      check();
    }
  };
  return {
    sink,
    calls,
    until(count) {
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          waiting.delete(check);
          reject(new Error(`expected ${count} texts, got ${calls.length}`));
        }, 1000);
        const check = () => {
          if (calls.length >= count) {
            clearTimeout(timer);
            waiting.delete(check);
            resolve(calls.slice());
          }
        };
        waiting.add(check);
        check();
      });
    },
  };
}

/**
 * A fresh V8 context has the language builtins but no queueMicrotask or timers,
 * like a bare JSContext. Evaluate in the order Swift uses.
 */
function loadRuntime(host = hostSource) {
  const realm = vm.createContext({});
  vm.runInContext(adapterSource, realm);
  vm.runInContext(host, realm);
  return { realm, adapter: realm.__moonpoolIosHost, out: fakeSink() };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));
const state = (adapter) => JSON.parse(adapter.state());
const expected = (list) => list.flatMap((vector) => vector.outputs);
const configure = (runtime, key, generation = vectors.documentGeneration) =>
  runtime.adapter.configure(JSON.stringify(vectors.configs[key]), generation, runtime.out.sink);
// Errors thrown by the runtime come from its own realm, not this one.
const named = (name, pattern) => (error) => error.name === name && pattern.test(error.message);

test('I04/I05: the adapter records bare primitives and proves its load check', async () => {
  const { adapter, realm } = loadRuntime();
  const check = JSON.parse(await adapter.loadCheck());

  assert.equal(check.protocolVersion, '0.2');
  assert.equal(check.endpointFactory, 'function');
  assert.equal(check.wellFormedText, true);
  // The same names as T36 A04, so the two platform records line up.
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
  for (const name of names) {
    assert.equal(check.primitivesBeforeAdapter[name], vm.runInContext(`typeof ${name}`, bare));
  }
  assert.equal(check.primitivesBeforeAdapter.queueMicrotask, 'undefined');
  assert.deepEqual(check.microtask, { order: [1, 2, 3], capturedDiagnostics: 1 });
  assert.equal(typeof realm.queueMicrotask, 'function');
  // The load check's own thrown microtask is the one captured diagnostic.
  assert.deepEqual(state(adapter), {
    phase: 'loaded',
    endpoint: false,
    sink: false,
    diagnostics: 1,
  });
});

test('I02: a context without isWellFormed fails the load check that Swift requires', async () => {
  const realm = vm.createContext({});
  vm.runInContext('delete String.prototype.isWellFormed;', realm);
  vm.runInContext(adapterSource, realm);
  vm.runInContext(hostSource, realm);
  const check = JSON.parse(await realm.__moonpoolIosHost.loadCheck());

  // PortalHostRuntime refuses to load unless this is true.
  assert.equal(check.wellFormedText, false);
});

test('I06: guest text before configuration is refused and creates no endpoint', async () => {
  const { adapter, out } = loadRuntime();

  assert.equal(adapter.receive(vectors.beforeConfiguration), 'refused');
  await settle();
  assert.deepEqual(out.calls, []);
  assert.equal(state(adapter).endpoint, false);
});

test('I06: configuration is synchronous and sends nothing by itself', async () => {
  const runtime = loadRuntime();

  assert.equal(configure(runtime, 'a'), 'configured');
  assert.deepEqual(state(runtime.adapter), {
    phase: 'configured',
    endpoint: true,
    sink: true,
    diagnostics: 0,
  });
  await settle();
  assert.deepEqual(runtime.out.calls, []);
});

test('I07: an invalid document generation fails configuration and retires the runtime', () => {
  const runtime = loadRuntime();

  assert.throws(
    () => configure(runtime, 'a', vectors.invalidDocumentGeneration),
    named('TypeError', /document binding/u),
  );
  assert.equal(state(runtime.adapter).phase, 'retired');
  assert.equal(runtime.adapter.receive(vectors.a[0].input), 'retired');
  assert.throws(() => configure(runtime, 'a'), named('Error', /retired/u));
});

test('I07: configuration without a native sink function retires the runtime', () => {
  const { adapter } = loadRuntime();

  assert.throws(
    () => adapter.configure(JSON.stringify(vectors.configs.a), vectors.documentGeneration, 'sink'),
    named('TypeError', /native sink/u),
  );
  assert.equal(state(adapter).phase, 'retired');
});

test('configuration is accepted once', () => {
  const runtime = loadRuntime();

  assert.equal(configure(runtime, 'a'), 'configured');
  assert.throws(() => configure(runtime, 'b'), named('Error', /already configured/u));
});

test('I08: the configured runtime emits the exact vector outputs in order', async () => {
  const runtime = loadRuntime();
  configure(runtime, 'a');

  for (const vector of vectors.a) {
    assert.equal(runtime.adapter.receive(vector.input), 'delivered');
  }

  assert.deepEqual(await runtime.out.until(expected(vectors.a).length), expected(vectors.a));
  await settle();
  assert.deepEqual(runtime.out.calls, expected(vectors.a));
});

test('I09/I10: retiring A stops its output and leaves B answering', async () => {
  const a = loadRuntime();
  const b = loadRuntime();
  configure(a, 'a');
  configure(b, 'b');

  a.adapter.receive(vectors.a[0].input);
  for (const vector of vectors.b) {
    b.adapter.receive(vector.input);
  }
  assert.deepEqual(await a.out.until(1), expected(vectors.a.slice(0, 1)));
  assert.deepEqual(await b.out.until(2), expected(vectors.b));
  // B's host name kept its astral character, and its unpaired surrogate came
  // back as a JSON escape: the text Swift receives is well-formed.
  assert.match(b.out.calls[0], /Moonpool B \u{1F319}\\ud800/u);

  a.adapter.retire();
  a.adapter.retire();
  assert.deepEqual(state(a.adapter), {
    phase: 'retired',
    endpoint: false,
    sink: false,
    diagnostics: 0,
  });
  assert.equal(a.adapter.receive(vectors.a[1].input), 'retired');

  b.adapter.receive(vectors.bAfterARetired[0].input);
  assert.deepEqual(await b.out.until(3), [
    ...expected(vectors.b),
    ...expected(vectors.bAfterARetired),
  ]);
  await settle();
  assert.equal(a.out.calls.length, 1);
});

test('host text that Swift cannot hold exactly retires the runtime instead', async () => {
  // A stand-in host bundle whose endpoint sends an unpaired surrogate.
  const host = `globalThis.MoonpoolNativeHost = {
    NATIVE_PROTOCOL_VERSION: '0.2',
    createNativeHostEndpoint(config, binding) {
      return {
        receiveVerifiedText() { binding.sendText('{"x":"\\ud800"}'); },
        close() {},
      };
    },
  };`;
  const runtime = loadRuntime(host);
  configure(runtime, 'a');

  assert.equal(runtime.adapter.receive('{}'), 'delivered');
  await settle();

  // The sink is told once, with no text, so Swift retires the runtime too.
  assert.deepEqual(runtime.out.calls, [undefined]);
  assert.equal(state(runtime.adapter).phase, 'retired');
  assert.equal(runtime.adapter.receive('{}'), 'retired');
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

  vm.runInContext('globalThis.__moonpoolIosHost = null;', realm);
  assert.equal(realm.__moonpoolIosHost, adapter);
  assert.equal(Object.isFrozen(adapter), true);
});

test('the native sink is not reachable from the global object', () => {
  const runtime = loadRuntime();
  configure(runtime, 'a');

  const globals = Object.getOwnPropertyNames(runtime.realm);
  for (const name of globals) {
    assert.notEqual(runtime.realm[name], runtime.out.sink, `global ${name} exposes the sink`);
  }
});
