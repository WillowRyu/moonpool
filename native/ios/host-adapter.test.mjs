import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const read = (relative) => readFile(new URL(relative, import.meta.url), 'utf8');
// T37 uses the vectors T36 retained, so both platforms answer the same inputs.
const vectors = JSON.parse(await read('../android/reference-app/src/main/assets/t36-vectors.json'));
const documents = JSON.parse(
  await read('../android/reference-app/src/main/assets/t36-documents.json'),
);
const adapterSource = await read(
  './Sources/MoonpoolHostRuntime/Resources/moonpool/host-adapter.js',
);
const hostSource = await read('../../native-runtime/dist/host/host.js');

/** Stands in for the Swift block that configure receives as its sink. */
function fakeSink() {
  const calls = [];
  const generations = [];
  const waiting = new Set();
  const sink = (documentGeneration, text) => {
    generations.push(documentGeneration);
    calls.push(text);
    for (const check of waiting) {
      check();
    }
  };
  return {
    sink,
    calls,
    generations,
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
const configure = (runtime, key) =>
  runtime.adapter.configure(JSON.stringify(vectors.configs[key]), runtime.out.sink);
/** Configures the runtime and admits its first document. */
function start(runtime, key) {
  assert.equal(configure(runtime, key), 'configured');
  assert.equal(runtime.adapter.admitDocument('1'), 'admitted');
}
const frame = (generation, id, method, params) =>
  JSON.stringify({ jsonrpc: '2.0', id, method, documentGeneration: generation, params });
const initialize = (generation, id = 1) =>
  frame(generation, id, 'portal.initialize', { protocolVersion: '0.2' });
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
    document: null,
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

test('I06: before configuration no document is admitted and guest text is refused', async () => {
  const { adapter, out } = loadRuntime();

  assert.equal(adapter.admitDocument('1'), 'refused');
  assert.equal(adapter.receive('1', vectors.beforeConfiguration), 'refused');
  await settle();
  assert.deepEqual(out.calls, []);
  assert.equal(state(adapter).document, null);
});

test('I06: a configured runtime without a document serves no text', async () => {
  const runtime = loadRuntime();

  assert.equal(configure(runtime, 'a'), 'configured');
  assert.equal(runtime.adapter.receive('1', vectors.beforeConfiguration), 'stale');
  await settle();
  assert.deepEqual(runtime.out.calls, []);
  assert.deepEqual(state(runtime.adapter), {
    phase: 'configured',
    document: null,
    sink: true,
    diagnostics: 0,
  });
});

test('I07: a configuration the kernel cannot use fails and retires the runtime', async () => {
  const { adapter, out } = loadRuntime();

  assert.throws(
    () => adapter.configure(JSON.stringify(documents.otherProfile), out.sink),
    named('TypeError', /document binding does not match/u),
  );
  assert.equal(state(adapter).phase, 'retired');
  assert.equal(adapter.admitDocument('1'), 'retired');
  assert.equal(adapter.receive('1', vectors.a[0].input), 'retired');
  assert.throws(() => configure({ adapter, out }, 'a'), named('Error', /retired/u));
  await settle();
  assert.deepEqual(out.calls, []);
});

test('an invalid document generation retires the runtime', () => {
  for (const invalid of ['0', '01', '1.0', '', 1, null]) {
    const runtime = loadRuntime();
    configure(runtime, 'a');

    assert.throws(
      () => runtime.adapter.admitDocument(invalid),
      named('TypeError', /document binding/u),
    );
    assert.equal(state(runtime.adapter).phase, 'retired');
    assert.equal(runtime.adapter.receive(invalid, vectors.a[0].input), 'retired');
  }
});

test('I07: configuration without a native sink function retires the runtime', () => {
  const { adapter } = loadRuntime();

  assert.throws(
    () => adapter.configure(JSON.stringify(vectors.configs.a), 'sink'),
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
  start(runtime, 'a');

  for (const vector of vectors.a) {
    assert.equal(runtime.adapter.receive('1', vector.input), 'delivered');
  }

  assert.deepEqual(await runtime.out.until(expected(vectors.a).length), expected(vectors.a));
  await settle();
  assert.deepEqual(runtime.out.calls, expected(vectors.a));
  assert.deepEqual([...new Set(runtime.out.generations)], ['1']);
});

test('I09/I10: retiring A stops its output and leaves B answering', async () => {
  const a = loadRuntime();
  const b = loadRuntime();
  start(a, 'a');
  start(b, 'b');

  a.adapter.receive('1', vectors.a[0].input);
  for (const vector of vectors.b) {
    b.adapter.receive('1', vector.input);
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
    document: null,
    sink: false,
    diagnostics: 0,
  });
  assert.equal(a.adapter.receive('1', vectors.a[1].input), 'retired');

  b.adapter.receive('1', vectors.bAfterARetired[0].input);
  assert.deepEqual(await b.out.until(3), [
    ...expected(vectors.b),
    ...expected(vectors.bAfterARetired),
  ]);
  await settle();
  assert.equal(a.out.calls.length, 1);
});

test('I13: a new document ends the previous one and starts uninitialized from id 1', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'a');
  adapter.receive('1', initialize('1', 7));
  await out.until(1);

  assert.equal(adapter.admitDocument('2'), 'admitted');
  assert.equal(state(adapter).document, '2');
  // The old document's text is not even decoded: malformed text gets no reply.
  assert.equal(adapter.receive('1', frame('1', 8, 'portal.ping')), 'stale');
  assert.equal(adapter.receive('1', '{bad'), 'stale');
  // Neither the new label on old text nor the old label on new text is served.
  assert.equal(adapter.receive('1', frame('2', 1, 'portal.ping')), 'stale');
  assert.equal(adapter.receive('2', frame('1', 1, 'portal.ping')), 'delivered');

  adapter.receive('2', frame('2', 1, 'portal.ping'));
  adapter.receive('2', initialize('2', 2));
  const replies = (await out.until(3)).slice(1).map((text) => JSON.parse(text));
  await settle();

  assert.equal(out.calls.length, 3);
  assert.deepEqual(out.generations, ['1', '2', '2']);
  assert.equal(replies[0].error.code, -32005);
  assert.deepEqual(replies[1].result.grantedScopes, ['profile']);
  assert.deepEqual(
    replies.map((reply) => reply.documentGeneration),
    ['2', '2'],
  );
});

test('I13: the second document emits the exact vector outputs in order', async () => {
  const runtime = loadRuntime();
  start(runtime, 'a');
  runtime.adapter.admitDocument('2');

  for (const vector of documents.secondDocument) {
    assert.equal(runtime.adapter.receive('2', vector.input), 'delivered');
  }
  await runtime.out.until(expected(documents.secondDocument).length);
  await settle();

  assert.deepEqual(runtime.out.calls, expected(documents.secondDocument));
});

test('I13: a document is no longer active when its endpoint closes, and then the next one starts', () => {
  const runtime = loadRuntime();
  const { realm, adapter, out } = runtime;
  const host = realm.MoonpoolNativeHost;
  const steps = [];
  const bindings = [];
  realm.MoonpoolNativeHost = {
    createNativeHostEndpoint(config, binding) {
      const generation = binding.documentGeneration;
      const endpoint = host.createNativeHostEndpoint(config, binding);
      steps.push(`create ${generation}`);
      bindings.push(binding);
      return {
        ...endpoint,
        close() {
          steps.push(`close ${generation}, active: ${binding.isActive()}`);
          endpoint.close();
        },
      };
    },
  };

  // The first endpoint only checks the configuration.
  start(runtime, 'a');
  adapter.admitDocument('2');
  adapter.retire();

  assert.deepEqual(steps, [
    'create 1',
    'create 1',
    'close 1, active: false',
    'create 2',
    'close 2, active: false',
  ]);
  // Work of an ended document that finishes late.
  for (const binding of bindings) {
    binding.sendText('late');
    binding.sendText('\ud800');
  }
  assert.deepEqual(out.calls, []);
});

test('I13: an ended document without a successor is served nothing', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'a');

  assert.equal(adapter.endDocument(), 'ended');
  assert.equal(adapter.endDocument(), 'ended');
  assert.equal(adapter.receive('1', initialize('1')), 'stale');
  await settle();

  assert.deepEqual(out.calls, []);
  assert.deepEqual(state(adapter), {
    phase: 'configured',
    document: null,
    sink: true,
    diagnostics: 0,
  });
  assert.equal(adapter.admitDocument('2'), 'admitted');
});

test('notifications reach only the current document, once it is initialized', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'a');

  assert.equal(await adapter.notifyLifecycle('1', 'paused'), 'notified');
  await settle();
  assert.deepEqual(out.calls, []);

  adapter.receive('1', initialize('1'));
  await out.until(1);
  assert.equal(await adapter.notifyLifecycle('1', 'paused'), 'notified');
  assert.equal(await adapter.notifyEnvironment('{"colorScheme":"dark"}'), 'notified');
  assert.deepEqual((await out.until(3)).slice(1), [
    '{"jsonrpc":"2.0","method":"portal.lifecycle","params":{"state":"paused"},"documentGeneration":"1"}',
    '{"jsonrpc":"2.0","method":"portal.environmentChanged","params":{"colorScheme":"dark"},"documentGeneration":"1"}',
  ]);

  adapter.admitDocument('2');
  assert.equal(await adapter.notifyLifecycle('1', 'resumed'), 'stale');
  assert.equal(await adapter.notifyLifecycle('2', 'resumed'), 'notified');
  assert.equal(await adapter.notifyEnvironment('{"colorScheme":"light"}'), 'notified');
  await settle();
  assert.equal(out.calls.length, 3);

  adapter.retire();
  assert.equal(await adapter.notifyLifecycle('2', 'resumed'), 'retired');
  assert.equal(await adapter.notifyEnvironment('{"colorScheme":"light"}'), 'retired');
});

test('I14: every handshake answers the environment as it is by then', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  const change = (changes) => adapter.notifyEnvironment(JSON.stringify(changes));
  /** The environment that the current document's handshake answers. */
  async function handshake(generation, id = 1) {
    const next = out.calls.length + 1;
    adapter.receive(generation, initialize(generation, id));
    return JSON.parse((await out.until(next)).at(-1)).result.environment;
  }
  assert.equal(await change({ locale: 'en-GB' }), 'refused');
  configure(runtime, 'a');
  assert.deepEqual(vectors.configs.a.environment, { locale: 'ko-KR', colorScheme: 'light' });

  // No document is there yet.
  assert.equal(await change({ locale: 'en-GB' }), 'notified');
  adapter.admitDocument('1');
  // This one has not initialized.
  assert.equal(await change({ colorScheme: 'dark' }), 'notified');
  assert.deepEqual(await handshake('1'), { locale: 'en-GB', colorScheme: 'dark' });

  // This one hears of the change, and the next handshake has it.
  assert.equal(await change({ colorScheme: 'light' }), 'notified');
  assert.equal(out.calls.length, 2);
  assert.deepEqual(await handshake('1', 2), { locale: 'en-GB', colorScheme: 'light' });
  adapter.admitDocument('2');
  assert.deepEqual(await handshake('2'), { locale: 'en-GB', colorScheme: 'light' });
});

test('I14: a change the kernel refuses is refused with and without a document, and is not kept', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  async function refusesEach() {
    for (const changes of ['{"colorScheme":"blue"}', '{"theme":"dark"}', '[]']) {
      await assert.rejects(adapter.notifyEnvironment(changes), named('TypeError', /invalid/u));
    }
  }
  configure(runtime, 'a');
  await refusesEach();
  adapter.admitDocument('1');
  await refusesEach();
  // The second handshake comes after the document has initialized.
  for (const id of [1, 2]) {
    adapter.receive('1', initialize('1', id));
    const answer = (await out.until(id)).at(-1);
    assert.deepEqual(JSON.parse(answer).result.environment, vectors.configs.a.environment);
    await refusesEach();
  }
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
  start(runtime, 'a');

  assert.equal(runtime.adapter.receive('1', '{}'), 'delivered');
  await settle();

  // The sink is told once, with no text, so Swift retires the runtime too.
  assert.deepEqual(runtime.out.calls, [undefined]);
  assert.equal(state(runtime.adapter).phase, 'retired');
  assert.equal(runtime.adapter.receive('1', '{}'), 'retired');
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
