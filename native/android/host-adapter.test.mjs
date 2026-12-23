import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const read = (relative) => readFile(new URL(relative, import.meta.url), 'utf8');
const vectors = JSON.parse(await read('./reference-app/src/main/assets/t36-vectors.json'));
const documents = JSON.parse(await read('./reference-app/src/main/assets/t36-documents.json'));
const adapterSource = await read('./host-runtime/src/main/assets/moonpool/host-adapter.js');
const hostSource = await read('../../native-runtime/dist/host/host.js');

const PORT = 'moonpool.host.outbound';

/** Stands in for the engine's named ports; Kotlin creates the channel first. */
function fakeEngine() {
  const messages = [];
  const generations = [];
  const waiting = new Set();
  const port = {
    postMessage(message) {
      assert.equal(typeof message, 'string');
      assert.match(message, /^[\x20-\x7e]*$/u, 'port messages are ASCII-only');
      const { documentGeneration, text } = JSON.parse(message);
      generations.push(documentGeneration);
      messages.push(text);
      for (const check of waiting) {
        check();
      }
    },
  };
  return {
    messages,
    generations,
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
const configure = (adapter, key, port = PORT) =>
  adapter.configure(JSON.stringify(vectors.configs[key]), port);
/** Configures the runtime and admits its first document. */
async function start(adapter, key) {
  await configure(adapter, key);
  assert.equal(adapter.admitDocument('1'), 'admitted');
}
const frame = (generation, id, method, params) =>
  JSON.stringify({ jsonrpc: '2.0', id, method, documentGeneration: generation, params });
const initialize = (generation, id = 1) =>
  frame(generation, id, 'portal.initialize', { protocolVersion: '0.2' });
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
    document: null,
    port: false,
    diagnostics: 1,
  });
});

test('A06: before configuration no document is admitted and guest text is refused', async () => {
  const { adapter, engine } = loadRuntime();

  assert.equal(adapter.admitDocument('1'), 'refused');
  assert.equal(adapter.receive('1', vectors.beforeConfiguration), 'refused');
  await settle();
  assert.deepEqual(engine.messages, []);
  assert.equal(state(adapter).document, null);
});

test('A06: a configured runtime without a document serves no text', async () => {
  const { adapter, engine } = loadRuntime();

  await configure(adapter, 'a');
  assert.equal(adapter.receive('1', vectors.beforeConfiguration), 'stale');
  await settle();
  assert.deepEqual(engine.messages, []);
  assert.deepEqual(state(adapter), {
    phase: 'configured',
    document: null,
    port: true,
    diagnostics: 0,
  });
});

test('A06: guest text is still refused while configuration waits for the port', async () => {
  const { adapter, engine } = loadRuntime();

  const configured = configure(adapter, 'a');
  assert.equal(state(adapter).phase, 'configuring');
  assert.equal(adapter.receive('1', vectors.a[0].input), 'refused');
  assert.equal(await configured, 'configured');
  await settle();
  assert.deepEqual(engine.messages, []);
});

test('A07: a configuration the kernel cannot use fails and retires the runtime', async () => {
  const { adapter, engine } = loadRuntime();

  await assert.rejects(
    adapter.configure(JSON.stringify(documents.otherProfile), PORT),
    named('TypeError', /document binding does not match/u),
  );
  assert.equal(state(adapter).phase, 'retired');
  assert.equal(adapter.admitDocument('1'), 'retired');
  assert.equal(adapter.receive('1', vectors.a[0].input), 'retired');
  await assert.rejects(configure(adapter, 'a'), named('Error', /retired/u));
  await settle();
  assert.deepEqual(engine.messages, []);
});

test('an invalid document generation retires the runtime', async () => {
  for (const invalid of ['0', '01', '1.0', '', 1, null]) {
    const { adapter } = loadRuntime();
    await configure(adapter, 'a');

    assert.throws(() => adapter.admitDocument(invalid), named('TypeError', /document binding/u));
    assert.equal(state(adapter).phase, 'retired');
    assert.equal(adapter.receive(invalid, vectors.a[0].input), 'retired');
  }
});

test('A07: a missing port fails configuration and retires the runtime', async () => {
  const { adapter } = loadRuntime();

  await assert.rejects(configure(adapter, 'a', 'other'), named('Error', /no such port/u));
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
  await start(adapter, 'a');

  for (const vector of vectors.a) {
    assert.equal(adapter.receive('1', vector.input), 'delivered');
  }

  assert.deepEqual(await engine.until(expected(vectors.a).length), expected(vectors.a));
  await settle();
  assert.deepEqual(engine.messages, expected(vectors.a));
  assert.deepEqual([...new Set(engine.generations)], ['1']);
});

test('A09/A10: retiring A stops its output and leaves B answering', async () => {
  const a = loadRuntime();
  const b = loadRuntime();
  await start(a.adapter, 'a');
  await start(b.adapter, 'b');

  a.adapter.receive('1', vectors.a[0].input);
  for (const vector of vectors.b) {
    b.adapter.receive('1', vector.input);
  }
  assert.deepEqual(await a.engine.until(1), expected(vectors.a.slice(0, 1)));
  assert.deepEqual(await b.engine.until(2), expected(vectors.b));

  a.adapter.retire();
  a.adapter.retire();
  assert.deepEqual(state(a.adapter), {
    phase: 'retired',
    document: null,
    port: false,
    diagnostics: 0,
  });
  assert.equal(a.adapter.receive('1', vectors.a[1].input), 'retired');

  b.adapter.receive('1', vectors.bAfterARetired[0].input);
  assert.deepEqual(await b.engine.until(3), [
    ...expected(vectors.b),
    ...expected(vectors.bAfterARetired),
  ]);
  await settle();
  assert.equal(a.engine.messages.length, 1);
});

test('A13: a new document ends the previous one and starts uninitialized from id 1', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'a');
  adapter.receive('1', initialize('1', 7));
  await engine.until(1);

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
  const replies = (await engine.until(3)).slice(1).map((text) => JSON.parse(text));
  await settle();

  assert.equal(engine.messages.length, 3);
  assert.deepEqual(engine.generations, ['1', '2', '2']);
  assert.equal(replies[0].error.code, -32005);
  assert.deepEqual(replies[1].result.grantedScopes, ['profile']);
  assert.deepEqual(
    replies.map((reply) => reply.documentGeneration),
    ['2', '2'],
  );
});

test('A13: the second document emits the exact vector outputs in order', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'a');
  adapter.admitDocument('2');

  for (const vector of documents.secondDocument) {
    assert.equal(adapter.receive('2', vector.input), 'delivered');
  }
  await engine.until(expected(documents.secondDocument).length);
  await settle();

  assert.deepEqual(engine.messages, expected(documents.secondDocument));
});

test('A13: a document is no longer active when its endpoint closes, and then the next one starts', async () => {
  const { realm, adapter, engine } = loadRuntime();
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
  await start(adapter, 'a');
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
  }
  assert.deepEqual(engine.messages, []);
});

test('A13: an ended document without a successor is served nothing', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'a');

  assert.equal(adapter.endDocument(), 'ended');
  assert.equal(adapter.endDocument(), 'ended');
  assert.equal(adapter.receive('1', initialize('1')), 'stale');
  await settle();

  assert.deepEqual(engine.messages, []);
  assert.deepEqual(state(adapter), {
    phase: 'configured',
    document: null,
    port: true,
    diagnostics: 0,
  });
  assert.equal(adapter.admitDocument('2'), 'admitted');
});

test('notifications reach only the current document, once it is initialized', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'a');

  assert.equal(await adapter.notifyLifecycle('1', 'paused'), 'notified');
  await settle();
  assert.deepEqual(engine.messages, []);

  adapter.receive('1', initialize('1'));
  await engine.until(1);
  assert.equal(await adapter.notifyLifecycle('1', 'paused'), 'notified');
  assert.equal(await adapter.notifyEnvironment('{"colorScheme":"dark"}'), 'notified');
  assert.deepEqual((await engine.until(3)).slice(1), [
    '{"jsonrpc":"2.0","method":"portal.lifecycle","params":{"state":"paused"},"documentGeneration":"1"}',
    '{"jsonrpc":"2.0","method":"portal.environmentChanged","params":{"colorScheme":"dark"},"documentGeneration":"1"}',
  ]);

  adapter.admitDocument('2');
  assert.equal(await adapter.notifyLifecycle('1', 'resumed'), 'stale');
  assert.equal(await adapter.notifyLifecycle('2', 'resumed'), 'notified');
  assert.equal(await adapter.notifyEnvironment('{"colorScheme":"light"}'), 'notified');
  await settle();
  assert.equal(engine.messages.length, 3);

  adapter.retire();
  assert.equal(await adapter.notifyLifecycle('2', 'resumed'), 'retired');
  assert.equal(await adapter.notifyEnvironment('{"colorScheme":"light"}'), 'retired');
});

test('every handshake answers the environment as it is by then', async () => {
  const { adapter, engine } = loadRuntime();
  const change = (changes) => adapter.notifyEnvironment(JSON.stringify(changes));
  /** The environment that the current document's handshake answers. */
  async function handshake(generation, id = 1) {
    const next = engine.messages.length + 1;
    adapter.receive(generation, initialize(generation, id));
    return JSON.parse((await engine.until(next)).at(-1)).result.environment;
  }
  assert.equal(await change({ locale: 'en-GB' }), 'refused');
  await configure(adapter, 'a');
  assert.deepEqual(vectors.configs.a.environment, { locale: 'ko-KR', colorScheme: 'light' });

  // No document is there yet.
  assert.equal(await change({ locale: 'en-GB' }), 'notified');
  adapter.admitDocument('1');
  // This one has not initialized.
  assert.equal(await change({ colorScheme: 'dark' }), 'notified');
  assert.deepEqual(await handshake('1'), { locale: 'en-GB', colorScheme: 'dark' });

  // This one hears of the change, and the next handshake has it.
  assert.equal(await change({ colorScheme: 'light' }), 'notified');
  assert.equal(engine.messages.length, 2);
  assert.deepEqual(await handshake('1', 2), { locale: 'en-GB', colorScheme: 'light' });
  adapter.admitDocument('2');
  assert.deepEqual(await handshake('2'), { locale: 'en-GB', colorScheme: 'light' });
});

test('a change the kernel refuses is refused without a document too, and is not kept', async () => {
  const { adapter, engine } = loadRuntime();
  await configure(adapter, 'a');
  for (const changes of ['{"colorScheme":"blue"}', '{"theme":"dark"}', '[]']) {
    await assert.rejects(adapter.notifyEnvironment(changes), named('TypeError', /invalid/u));
  }
  adapter.admitDocument('1');
  adapter.receive('1', initialize('1'));
  const [answer] = await engine.until(1);
  assert.deepEqual(JSON.parse(answer).result.environment, vectors.configs.a.environment);
});

test('retirement while waiting for the port leaves no endpoint', async () => {
  const { adapter, engine } = loadRuntime();

  const configured = configure(adapter, 'a');
  adapter.retire();
  await assert.rejects(configured, named('Error', /retired/u));
  assert.equal(adapter.receive('1', vectors.a[0].input), 'retired');
  assert.equal(state(adapter).port, false);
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
