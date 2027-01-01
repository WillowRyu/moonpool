import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const read = (relative) => readFile(new URL(relative, import.meta.url), 'utf8');
const vectors = JSON.parse(await read('./reference-app/src/main/assets/t36-vectors.json'));
const documents = JSON.parse(await read('./reference-app/src/main/assets/t36-documents.json'));
const { manifests } = JSON.parse(await read('./loader-app/src/main/assets/t38-vectors.json'));
const adapterSource = await read('./host-runtime/src/main/assets/moonpool/host-adapter.js');
const hostSource = await read('../../native-runtime/dist/host/host.js');

const BRIDGE = './bridge-app/src/main/assets';
const PORT = 'moonpool.host.outbound';
/** The engine's own limit for one text, in bytes of UTF-8. */
const LONGEST = String(20 * 1024 * 1024);

/** Stands in for the engine's named ports; Kotlin creates the channel first. */
function fakeEngine() {
  const messages = [];
  const generations = [];
  /** Provider calls, requests to close, and their order with the host texts. */
  const calls = [];
  const closes = [];
  const sent = [];
  /** Everything the port carried, with what Kotlin keeps its count by. */
  const port = [];
  let longest = 0;
  /** The message whose text comes next, in pieces, and the texts that came that way. */
  let first = null;
  const plain = [];
  const pieces = [];
  const waiting = new Set();
  const namedPort = {
    postMessage(message) {
      assert.equal(typeof message, 'string');
      assert.ok(message.isWellFormed(), 'the port carries UTF-8, which has no half of a pair');
      longest = Math.max(longest, Buffer.byteLength(message));
      const { follows, ...head } = first ?? JSON.parse(message);
      if (first !== null) {
        pieces.push(message.length);
        first.text += message;
        assert.ok(first.text.length <= follows);
        if (first.text.length < follows) {
          return;
        }
        head.text = first.text;
        plain.push(head.text);
        first = null;
      } else if (follows !== undefined) {
        assert.equal(head.text, undefined);
        first = { follows, ...head, text: '' };
        return;
      }
      const { documentGeneration, text, ...rest } = head;
      if (rest.close !== undefined) {
        assert.deepEqual(rest, { close: true });
        closes.push({ documentGeneration, ...(text === undefined ? {} : { reason: text }) });
        sent.push('close');
        port.push(['close']);
      } else if (rest.method !== undefined) {
        const args = [...rest.arguments, ...(text === undefined ? [] : [text])];
        calls.push({ documentGeneration, ...rest, arguments: args });
        sent.push(rest.method);
        port.push(['call', rest.call]);
      } else if (rest.done !== undefined) {
        assert.deepEqual([rest, text], [{ done: true }, undefined]);
        port.push(['done', documentGeneration]);
      } else {
        generations.push(documentGeneration);
        messages.push(text);
        sent.push(JSON.parse(text).id);
        port.push(['text', JSON.parse(text).id, rest]);
      }
      for (const check of waiting) {
        check();
      }
    },
  };
  return {
    messages,
    generations,
    calls,
    closes,
    sent,
    port,
    plain,
    pieces,
    get longest() {
      return longest;
    },
    android: {
      getNamedPort(name) {
        return name === PORT
          ? Promise.resolve(namedPort)
          : Promise.reject(new Error('no such port'));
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
const configure = (
  adapter,
  key,
  { port = PORT, providers = [], longest = LONGEST, closes = false } = {},
) =>
  adapter.configure(
    JSON.stringify(vectors.configs[key]),
    port,
    JSON.stringify(providers),
    longest,
    String(closes),
  );
/** Configures the runtime and admits its first document. */
async function start(adapter, key, options) {
  assert.equal(await configure(adapter, key, options), 'configured');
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
    adapter.configure(JSON.stringify(documents.otherProfile), PORT, '[]'),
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

  await assert.rejects(configure(adapter, 'a', { port: 'other' }), named('Error', /no such port/u));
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
    ...host,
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

test('SPEC §4.9: before a planned end a document hears that it is hidden, unless it knows', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'a');
  const told = async (generation) => {
    const before = engine.port.length;
    assert.equal(await adapter.tellHidden(generation), 'told');
    const [end, ...earlier] = engine.port.slice(before).reverse();
    assert.deepEqual(end, ['done', generation], 'the port says when it knows');
    return earlier.map(() => engine.messages.at(-1));
  };
  const paused = (generation) => [
    `{"jsonrpc":"2.0","method":"portal.lifecycle","params":{"state":"paused"},"documentGeneration":"${generation}"}`,
  ];

  assert.deepEqual(await told('1'), [], 'it has not initialized');
  adapter.receive('1', initialize('1'));
  assert.deepEqual(await told('1'), paused('1'));
  assert.deepEqual(await told('1'), []);
  await adapter.notifyLifecycle('1', 'resumed');
  assert.deepEqual(await told('1'), paused('1'));
  await adapter.notifyLifecycle('1', 'resumed');
  await adapter.notifyLifecycle('1', 'paused');
  assert.deepEqual(await told('1'), []);

  adapter.admitDocument('2');
  // Nobody heard this, because the document has not initialized.
  await adapter.notifyLifecycle('2', 'paused');
  adapter.receive('2', initialize('2'));
  assert.deepEqual(await told('2'), paused('2'));
  assert.equal(await adapter.tellHidden('1'), 'stale');
  adapter.retire();
  assert.equal(await adapter.tellHidden('2'), 'retired');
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

test('P02: a manifest that breaks any SPEC §7 rule is told apart and retires the runtime', async () => {
  const { manifest, ...host } = vectors.configs.a;
  const broken = [
    ...manifests.filter(({ valid, field }) => !valid && field !== 'json').map(({ text }) => text),
    ...[
      { name: '' },
      { name: 'n'.repeat(41) },
      { version: '1.0' },
      { protocolVersion: 0.2 },
      { permissions: 'storage' },
      { permissions: ['storage', 'camera'] },
      { permissions: ['portal'] },
      { permissions: undefined },
    ].map((change) => JSON.stringify({ ...manifest, ...change })),
  ];
  assert.ok(broken.length > 30);
  for (const text of broken) {
    const { adapter, engine } = loadRuntime();
    const config = `${JSON.stringify(host).slice(0, -1)},"manifest":${text}}`;

    assert.equal(await adapter.configure(config, PORT, '[]', LONGEST), 'invalid manifest', text);
    assert.equal(state(adapter).phase, 'retired');
    assert.equal(adapter.admitDocument('1'), 'retired');
    assert.deepEqual(engine.sent, []);
  }
});

test('an unknown provider name retires the runtime before any document', async () => {
  const { adapter } = loadRuntime();

  await assert.rejects(
    configure(adapter, 'b', { providers: ['storage', 'camera'] }),
    named('TypeError', /unknown native provider/u),
  );
  assert.equal(state(adapter).phase, 'retired');
});

test('P04/P05: requests lead to exactly the provider calls and host texts of the vectors', async () => {
  const { host, profile, portals } = JSON.parse(await read(`${BRIDGE}/t42-vectors.json`));
  for (const { about, app, grantedScopes, providers, exchanges } of portals) {
    const { adapter, engine } = loadRuntime();
    const manifest = JSON.parse(await read(`${BRIDGE}/moonpool-apps/${app}/moonpool.json`));
    const config = JSON.stringify({ ...host, manifest, grantedScopes });
    assert.equal(
      await adapter.configure(config, PORT, JSON.stringify(providers), LONGEST),
      'configured',
    );
    assert.equal(adapter.admitDocument('1'), 'admitted');

    // Like the Android sample host, this one keeps a value as the text it came in.
    const stored = new Map();
    const provide = {
      'profile.get': () => JSON.stringify(profile),
      'storage.get': (key) => stored.get(key) ?? 'null',
      'storage.set': (key, value) => stored.set(key, value) && '',
      'storage.delete': (key) => {
        stored.delete(key);
        return '';
      },
    };
    for (const { case: name, input, call, output } of exchanges) {
      const texts = engine.messages.length;
      const calls = engine.calls.length;
      assert.equal(adapter.receive('1', input), 'delivered');
      const made = engine.calls.slice(calls);
      for (const { documentGeneration, call: id, method, arguments: args } of made) {
        adapter.answerCall(documentGeneration, id, provide[method](...args));
      }
      await settle();
      const at = `${about}: ${name}`;
      const heard = made.map(({ method, arguments: args }) => [method, ...args]);
      assert.deepEqual(heard, call === undefined ? [] : [call], at);
      assert.deepEqual(engine.messages.slice(texts), output === undefined ? [] : [output], at);
    }
    assert.equal(state(adapter).diagnostics, 0);
  }
});

test('P04: a provider call names its document and its own id, and its answer becomes the reply', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage'] });
  adapter.receive('1', initialize('1'));
  // `JSON.stringify` would drop the sign of the zero.
  adapter.receive(
    '1',
    frame('1', 2, 'storage.set', { key: 'k \ud800', value: { zero: 'Z', a: [null] } }).replace(
      '"Z"',
      '-0',
    ),
  );
  adapter.receive('1', frame('1', 3, 'storage.get', { key: 'k' }));
  adapter.receive('1', frame('1', 4, 'portal.ping'));
  adapter.receive('1', frame('1', 5, 'storage.delete', { key: 'k' }));

  assert.deepEqual(engine.calls, [
    {
      documentGeneration: '1',
      call: '1',
      method: 'storage.set',
      arguments: ['k \ud800', '{"zero":-0,"a":[null]}'],
    },
    { documentGeneration: '1', call: '2', method: 'storage.get', arguments: ['k'] },
    { documentGeneration: '1', call: '3', method: 'storage.delete', arguments: ['k'] },
  ]);
  // Calls and host text share the port, so Kotlin sees them in the kernel's order.
  assert.deepEqual(engine.sent, [1, 'storage.set', 'storage.get', 4, 'storage.delete']);

  // The answers may come in any order. The text of a write is not used.
  assert.equal(adapter.answerCall('1', '2', '{"half":"\\ud800","zero":-0}'), 'answered');
  assert.equal(adapter.answerCall('1', '3', ''), 'answered');
  assert.equal(adapter.answerCall('1', '1', ''), 'answered');
  assert.deepEqual((await engine.until(5)).slice(2), [
    '{"jsonrpc":"2.0","id":3,"result":{"value":{"half":"\\ud800","zero":-0}},"documentGeneration":"1"}',
    '{"jsonrpc":"2.0","id":5,"result":{},"documentGeneration":"1"}',
    '{"jsonrpc":"2.0","id":2,"result":{},"documentGeneration":"1"}',
  ]);
  assert.equal(state(adapter).diagnostics, 0);
});

test('P06: a failed call and an unusable answer give one fixed error and one diagnostic each', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage'] });
  adapter.receive('1', initialize('1'));
  const failures = [
    ['storage.get', { key: 'k' }],
    ['storage.get', { key: 'k' }, '{private'],
    ['storage.get', { key: 'k' }, '1e400'],
    ['storage.set', { key: 'k', value: 1 }],
    ['storage.delete', { key: 'k' }],
  ];
  for (const [index, [method, params, ...answer]] of failures.entries()) {
    const id = index + 2;
    adapter.receive('1', frame('1', id, method, params));
    assert.equal(adapter.answerCall('1', String(index + 1), ...answer), 'answered');
    const reply = (await engine.until(id)).at(-1);
    assert.deepEqual(JSON.parse(reply), {
      jsonrpc: '2.0',
      id,
      error: { code: -32603, message: `${method} failed inside the host` },
      documentGeneration: '1',
    });
    await settle();
    assert.equal(state(adapter).diagnostics, index + 1);
  }
});

test('P07: the end of a document forgets its calls, and an id is never used again', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage'] });
  adapter.receive('1', initialize('1'));
  adapter.receive('1', frame('1', 2, 'storage.get', { key: 'old' }));
  adapter.admitDocument('2');
  adapter.receive('2', initialize('2'));
  adapter.receive('2', frame('2', 2, 'storage.get', { key: 'new' }));

  assert.deepEqual(
    engine.calls.map(({ documentGeneration, call }) => [documentGeneration, call]),
    [
      ['1', '1'],
      ['2', '2'],
    ],
  );
  assert.equal(adapter.answerCall('1', '1', '"old"'), 'stale');
  // The old call under the new document's name, and a second answer.
  assert.equal(adapter.answerCall('2', '1', '"old"'), 'unknown');
  assert.equal(adapter.answerCall('2', '2', '"new"'), 'answered');
  assert.equal(adapter.answerCall('2', '2', '"again"'), 'unknown');
  const replies = await engine.until(3);
  await settle();
  assert.equal(engine.messages.length, 3);
  assert.deepEqual(JSON.parse(replies[2]).result, { value: 'new' });
  assert.equal(state(adapter).diagnostics, 0);

  adapter.receive('2', frame('2', 3, 'storage.get', { key: 'pending' }));
  adapter.retire();
  assert.equal(adapter.answerCall('2', '3', '1'), 'retired');
  await settle();
  assert.equal(engine.messages.length, 3);
});

test('P08: every UTF-16 code unit crosses the port unchanged, in a call and in its answer', async () => {
  const everyUnit = Array.from({ length: 65536 }, (_, unit) => String.fromCharCode(unit)).join('');
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage'] });
  adapter.receive('1', initialize('1'));
  adapter.receive('1', frame('1', 2, 'storage.set', { key: everyUnit, value: everyUnit }));
  const [{ call, arguments: args }] = engine.calls;
  assert.deepEqual([args[0], JSON.parse(args[1])], [everyUnit, everyUnit]);
  adapter.answerCall('1', call, '');
  adapter.receive('1', frame('1', 3, 'storage.get', { key: 'k' }));
  adapter.answerCall('1', '2', args[1]);
  assert.equal(JSON.parse((await engine.until(3)).at(-1)).result.value, everyUnit);
});

test('P08: a letter outside ASCII costs the port no more than its own bytes', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage'] });
  adapter.receive('1', initialize('1'));
  await engine.until(1);
  const before = engine.longest;
  adapter.receive('1', frame('1', 2, 'storage.set', { key: 'k', value: '가'.repeat(1000) }));
  assert.ok(engine.longest > 3000 && engine.longest < 3000 + before);
});

test('P08: a long text crosses the port by itself, as it is', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage', 'nativeService'], closes: true });
  adapter.receive('1', initialize('1'));
  // Written as JSON once more, each of these letters would be two.
  const long = '"'.repeat(20_000);
  const value = JSON.stringify(long);
  adapter.receive('1', frame('1', 2, 'storage.set', { key: 'k', value: long }));
  assert.deepEqual(engine.calls.at(-1).arguments, ['k', value]);
  assert.deepEqual(engine.plain, [value]);

  adapter.receive('1', frame('1', 3, 'storage.get', { key: 'k' }));
  adapter.answerCall('1', '2', value);
  const reply = (await engine.until(2)).at(-1);
  assert.equal(JSON.parse(reply).result.value, long);
  assert.deepEqual(engine.plain.splice(0), [value, reply]);
  assert.deepEqual(engine.port.at(-1), ['text', 3, { call: '2' }]);

  // Only what is long and has a form in UTF-8. Everything else is a part of its message.
  const reasons = ['r'.repeat(16_383), 'r'.repeat(16_384), `${'r'.repeat(16_384)}\ud800`];
  for (const [index, reason] of reasons.entries()) {
    adapter.receive('1', frame('1', index + 4, 'portal.close', { reason }));
  }
  await settle();
  assert.deepEqual(
    engine.closes.map(({ reason }) => reason),
    reasons,
  );
  assert.deepEqual(engine.plain, [reasons[1]]);
});

test('P08: a longer text of a call crosses the port in pieces, and both halves of a pair in the same one', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage'] });
  adapter.receive('1', initialize('1'));
  const PIECE = 131_072;
  // With the quotation mark each pair begins at an odd place, so one lies across the end of a piece.
  const values = ['v'.repeat(PIECE - 2), 'v'.repeat(PIECE - 1), '😀'.repeat(PIECE)];
  const expected = [[PIECE], [PIECE, 1], [PIECE + 1, PIECE, 1]];
  for (const [index, value] of values.entries()) {
    adapter.receive('1', frame('1', 2 * index + 2, 'storage.set', { key: 'k', value }));
    assert.deepEqual(engine.pieces.splice(0), expected[index]);
    assert.equal(engine.calls.at(-1).arguments[1], JSON.stringify(value));
    adapter.answerCall('1', engine.calls.at(-1).call, '');
    adapter.receive('1', frame('1', 2 * index + 3, 'storage.get', { key: 'k' }));
    adapter.answerCall('1', engine.calls.at(-1).call, JSON.stringify(value));
    const reply = (await engine.until(2 * index + 3)).at(-1);
    assert.equal(JSON.parse(reply).result.value, value);
    assert.deepEqual(engine.pieces.splice(0), [reply.length], 'a host text is one string');
  }
});

test('SPEC §6.5: the body of a request and of its response stands beside the JSON text', async () => {
  const { adapter, engine } = loadRuntime();
  const { manifest, ...host } = vectors.configs.b;
  const scopes = ['http'];
  const config = { ...host, grantedScopes: scopes, manifest: { ...manifest, permissions: scopes } };
  await adapter.configure(JSON.stringify(config), PORT, '["nativeService"]', LONGEST, 'false');
  adapter.admitDocument('1');
  adapter.receive('1', initialize('1'));
  const url = 'https://api.example.com/';
  const body = '"한😀'.repeat(10_000);
  for (const [index, sent] of ['', body].entries()) {
    const params = { url, method: 'POST', body: sent };
    adapter.receive('1', frame('1', index + 2, 'http.request', params));
    const { call, arguments: args } = engine.calls.at(-1);
    assert.deepEqual(args, [`{"url":"${url}","method":"POST","credentials":"include"}`, sent]);
    const answer = '{"kind":"result","result":{"status":200,"headers":{}}}';
    assert.equal(adapter.answerCall('1', call, answer, sent), 'answered');
    const reply = JSON.parse((await engine.until(index + 2)).at(-1));
    assert.deepEqual(reply.result, { status: 200, headers: {}, bodyText: sent });
  }
  assert.equal(engine.plain[0], body);
});

test('P08: a text that is too long for the port is not sent, and only its call fails', async () => {
  const { adapter, engine } = loadRuntime();
  const longest = 1000;
  await start(adapter, 'b', { providers: ['storage'], longest: String(longest) });
  adapter.receive('1', initialize('1'));
  /** The value with which the port's message for it, as `carry` writes it, has exactly `length` bytes. */
  const valueFor = (length, carry) => {
    const value = 'é가😀\ud800'; // 2, 3 and 4 bytes, and an escape for half of a pair.
    return value + 'x'.repeat(length - Buffer.byteLength(JSON.stringify(carry(value))));
  };
  const call = (value) => ({
    documentGeneration: '1',
    call: '1',
    method: 'storage.set',
    arguments: ['k'],
    text: JSON.stringify(value),
  });
  const reply = (value) => ({
    documentGeneration: '1',
    text: JSON.stringify({ jsonrpc: '2.0', id: 2, result: { value }, documentGeneration: '1' }),
    call: '2',
  });
  const failed = (id, method) => ({
    jsonrpc: '2.0',
    id,
    error: { code: -32603, message: `${method} failed inside the host` },
    documentGeneration: '1',
  });
  const lastOf = async (count) => JSON.parse((await engine.until(count)).at(-1));

  adapter.receive('1', frame('1', 2, 'storage.set', { key: 'k', value: valueFor(1000, call) }));
  assert.equal(engine.calls.length, 1);
  adapter.answerCall('1', '1', '');
  assert.deepEqual((await lastOf(2)).result, {});
  adapter.receive('1', frame('1', 3, 'storage.set', { key: 'k', value: valueFor(1001, call) }));
  assert.deepEqual(await lastOf(3), failed(3, 'storage.set'));
  assert.equal(engine.calls.length, 1);

  for (const [id, length] of [
    [4, 1000],
    [5, 1001],
  ]) {
    adapter.receive('1', frame('1', id, 'storage.get', { key: 'k' }));
    const { call: asked } = engine.calls.at(-1);
    adapter.answerCall('1', asked, JSON.stringify(valueFor(length, reply)));
  }
  assert.equal((await engine.until(5))[3].length > 0, true);
  assert.deepEqual(await lastOf(5), failed(5, 'storage.get'));
  await settle();
  assert.equal(state(adapter).diagnostics, 2);
  assert.equal(engine.longest, longest);

  // An error does not repeat such a name (SPEC §4.8.1), so it always has room.
  adapter.receive('1', frame('1', 6, `storage.${'m'.repeat(longest)}`));
  assert.equal((await lastOf(6)).error.code, -32601);
});

test('P08: nothing of a long text goes to the port if it is too long for it', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage'], longest: '20000' });
  adapter.receive('1', initialize('1'));
  for (const [id, length] of [
    [2, 20_000],
    [3, 20_001],
  ]) {
    adapter.receive(
      '1',
      frame('1', id, 'storage.set', { key: 'k', value: 'v'.repeat(length - 2) }),
    );
  }
  assert.deepEqual(engine.port.slice(1), [
    ['done', '1'],
    ['call', '1'],
    ['done', '1'],
    ['text', 3, { own: true }],
    ['done', '1'],
  ]);
  assert.equal(JSON.parse((await engine.until(2))[1]).error.code, -32603);
  assert.equal(engine.longest, 20_000);
});

test('SPEC §4.8.1: the port tells the end of a guest text, after everything that it led to at once', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage'], closes: true, longest: '1000' });
  /** What the port carries for one text, without waiting for anything. */
  const led = (text) => {
    const before = engine.port.length;
    assert.equal(adapter.receive('1', text), 'delivered');
    return engine.port.slice(before);
  };
  const own = { own: true };
  const end = ['done', '1'];

  assert.deepEqual(led(initialize('1')), [['text', 1, own], end]);
  assert.deepEqual(led(frame('1', 2, 'storage.get', { key: 'k' })), [['call', '1'], end]);
  assert.deepEqual(led(frame('1', 3, 'storage.get')), [['text', 3, own], end]);
  assert.deepEqual(led(frame('1', 4, 'portal.close')), [['text', 4, own], ['close'], end]);
  assert.deepEqual(led('{'), [['text', null, own], end]);
  // These get no answer: a notification, and an object with too many members.
  assert.deepEqual(led('{"jsonrpc":"2.0","method":"portal.ping","documentGeneration":"1"}'), [end]);
  const members = Array.from({ length: 4097 }, (_, index) => `"${index}":0`);
  assert.deepEqual(led(`{${members.join()}}`), [end]);
  // No entry has such a key, so nobody is asked for it. And a call can be too long for the port.
  const key = 'k'.repeat(524_288);
  for (const [id, method, params] of [
    [5, 'storage.get', { key }],
    [6, 'storage.delete', { key }],
    [7, 'storage.set', { key, value: 1 }],
    [8, 'storage.get', { key: 'k'.repeat(1000) }],
    [9, 'storage.set', { key: 'k', value: 'v'.repeat(1000) }],
  ]) {
    assert.deepEqual(led(frame('1', id, method, params)), [['text', id, own], end], `${id}`);
  }

  adapter.admitDocument('2');
  const before = engine.port.length;
  assert.equal(adapter.receive('1', initialize('1')), 'stale');
  assert.equal(engine.port.length, before);
});

test('SPEC §4.8.1: a host text says whether it answers a guest text, a provider call or nothing', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'b', { providers: ['storage'], longest: '1000' });
  /** One evaluation, as the engine makes it: what it has led to is done before the next one begins. */
  const evaluate = async (name, ...args) => {
    const before = engine.port.length;
    await adapter[name](...args);
    await settle();
    return engine.port.slice(before).filter(([kind]) => kind === 'text');
  };
  const get = (id, key = 'k') => evaluate('receive', '1', frame('1', id, 'storage.get', { key }));

  assert.deepEqual(await evaluate('receive', '1', initialize('1')), [['text', 1, { own: true }]]);
  assert.deepEqual([...(await get(2)), ...(await get(3)), ...(await get(4))], []);
  assert.deepEqual(await evaluate('answerCall', '1', '2', '"second"'), [
    ['text', 3, { call: '2' }],
  ]);
  assert.deepEqual(await evaluate('notifyLifecycle', '1', 'paused'), [['text', undefined, {}]]);
  // The provider has failed, or its answer is too long for the port: the error is the answer.
  assert.deepEqual(await evaluate('answerCall', '1', '1'), [['text', 2, { call: '1' }]]);
  assert.deepEqual(await evaluate('answerCall', '1', '3', `"${'v'.repeat(1000)}"`), [
    ['text', 4, { call: '3' }],
  ]);
  assert.deepEqual(await evaluate('notifyEnvironment', '{"locale":"en-GB"}'), [
    ['text', undefined, {}],
  ]);
  // No provider hears of a call that is too long for the port, so the kernel answers itself.
  assert.deepEqual(await get(5, 'k'.repeat(1000)), [['text', 5, { own: true }]]);
  assert.equal(engine.calls.length, 3);
});

test('N09: an accepted portal.close is answered first and then reaches Kotlin with its reason', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'a', { closes: true });
  adapter.receive('1', initialize('1'));

  const reasons = [undefined, '', ' done ', '\ud800"\u2028한'];
  for (const [index, reason] of reasons.entries()) {
    adapter.receive('1', frame('1', index + 2, 'portal.close', { reason }));
  }
  adapter.receive('1', frame('1', 6, 'portal.close'));
  const replies = (await engine.until(6)).slice(1).map((text) => JSON.parse(text));
  await settle();

  assert.deepEqual(
    replies.map(({ id, result }) => ({ id, result })),
    [2, 3, 4, 5, 6].map((id) => ({ id, result: {} })),
  );
  assert.deepEqual(
    engine.closes,
    [...reasons, undefined].map((reason) => ({
      documentGeneration: '1',
      ...(reason === undefined ? {} : { reason }),
    })),
  );
  for (const id of [2, 3, 4, 5, 6]) {
    assert.ok(engine.sent.indexOf(id) < engine.sent.indexOf('close', engine.sent.indexOf(id)));
  }
  assert.equal(engine.sent[2], 'close', 'the first request follows its own answer');
});

test('N09: a portal.close that is not accepted never reaches Kotlin', async () => {
  const without = loadRuntime();
  await start(without.adapter, 'a');
  without.adapter.receive('1', initialize('1'));
  without.adapter.receive('1', frame('1', 2, 'portal.close'));
  assert.equal(JSON.parse((await without.engine.until(2))[1]).error.code, -32001);

  const { adapter, engine } = loadRuntime();
  await start(adapter, 'a', { closes: true });
  adapter.receive('1', frame('1', 1, 'portal.close'));
  adapter.receive('1', initialize('1', 2));
  adapter.receive('1', frame('1', 3, 'portal.close', { reason: 1 }));
  adapter.receive('1', frame('1', 4, 'portal.close', { other: 'x' }));
  adapter.receive('1', frame('1', 4, 'portal.close'));
  const codes = (await engine.until(5)).map((text) => JSON.parse(text).error?.code);
  await settle();
  // The last request is well formed, but its id has been used.
  assert.deepEqual(codes, [-32005, undefined, -32602, -32602, -32600]);
  assert.deepEqual([...without.engine.closes, ...engine.closes], []);
});

test('N09: a request to close names the document that made it', async () => {
  const { adapter, engine } = loadRuntime();
  await start(adapter, 'a', { closes: true });
  adapter.receive('1', initialize('1'));
  adapter.receive('1', frame('1', 2, 'portal.close'));
  adapter.admitDocument('2');
  adapter.receive('2', initialize('2'));
  adapter.receive('2', frame('2', 2, 'portal.close', { reason: 'second' }));
  await engine.until(4);
  await settle();

  assert.deepEqual(engine.sent, [1, 2, 'close', 1, 2, 'close']);
  assert.deepEqual(engine.closes, [
    { documentGeneration: '1' },
    { documentGeneration: '2', reason: 'second' },
  ]);
});
