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
// T43 answers the requests of T42, and refuses the manifests that T38 and T39 refuse.
const providerVectors = JSON.parse(
  await read('../android/bridge-app/src/main/assets/t42-vectors.json'),
);
const manifests = (
  await Promise.all(
    [
      '../android/loader-app/src/main/assets/t38-vectors.json',
      './LoaderApp/Fixtures/t39-vectors.json',
    ].map(read),
  )
).flatMap((text) => JSON.parse(text).manifests);
const adapterSource = await read(
  './Sources/MoonpoolHostRuntime/Resources/moonpool/host-adapter.js',
);
const hostSource = await read('../../native-runtime/dist/host/host.js');

/** Stands in for the three Swift blocks that configure receives. */
function fakeSwift() {
  const calls = [];
  const generations = [];
  const asked = [];
  const closes = [];
  /** The ids of the answers, the methods of the provider calls, and each `close`, in the order Swift got them. */
  const order = [];
  const waiting = new Set();
  const sink = (documentGeneration, text) => {
    generations.push(documentGeneration);
    calls.push(text);
    order.push(text === undefined ? null : JSON.parse(text).id);
    for (const check of waiting) {
      check();
    }
  };
  const ask = (documentGeneration, call, method, args) => {
    // JavaScriptCore turns an array into one of Swift's own at once.
    asked.push({ documentGeneration, call, method, arguments: [...args] });
    order.push(method);
  };
  const close = (documentGeneration, reason) => {
    closes.push({ documentGeneration, reason });
    order.push('close');
  };
  return {
    sink,
    ask,
    close,
    calls,
    generations,
    asked,
    closes,
    order,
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
  return { realm, adapter: realm.__moonpoolIosHost, out: fakeSwift() };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));
const state = (adapter) => JSON.parse(adapter.state());
const expected = (list) => list.flatMap((vector) => vector.outputs);
const configureWith = ({ adapter, out }, config, providers = [], dismisses = false) =>
  adapter.configure(
    config,
    JSON.stringify(providers),
    out.sink,
    out.ask,
    dismisses ? out.close : undefined,
  );
const configure = (runtime, key, providers, dismisses) =>
  configureWith(runtime, JSON.stringify(vectors.configs[key]), providers, dismisses);
/** Configures the runtime and admits its first document. */
function start(runtime, key, providers, dismisses) {
  assert.equal(configure(runtime, key, providers, dismisses), 'configured');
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
  const runtime = loadRuntime();
  const { adapter, out } = runtime;

  assert.throws(
    () => configureWith(runtime, JSON.stringify(documents.otherProfile)),
    named('TypeError', /document binding does not match/u),
  );
  assert.equal(state(adapter).phase, 'retired');
  assert.equal(adapter.admitDocument('1'), 'retired');
  assert.equal(adapter.receive('1', vectors.a[0].input), 'retired');
  assert.throws(() => configure(runtime, 'a'), named('Error', /retired/u));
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

test('I07: configuration without both native functions retires the runtime', () => {
  const config = JSON.stringify(vectors.configs.a);
  for (const functions of [['sink', () => {}], [() => {}, 'ask'], [() => {}]]) {
    const { adapter } = loadRuntime();

    assert.throws(
      () => adapter.configure(config, '[]', ...functions),
      named('TypeError', /two native functions/u),
    );
    assert.equal(state(adapter).phase, 'retired');
  }
});

test('configuration is accepted once, and the load check comes before it', async () => {
  const runtime = loadRuntime();

  assert.equal(configure(runtime, 'a'), 'configured');
  assert.throws(() => configure(runtime, 'b'), named('Error', /already configured/u));
  await assert.rejects(runtime.adapter.loadCheck(), named('Error', /before configuration/u));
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
  start(runtime, 'a');
  adapter.admitDocument('2');
  assert.deepEqual(
    bindings.map((binding) => binding.isActive()),
    [false, false, true],
  );
  bindings[1].sendText('late');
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
  await assert.rejects(adapter.notifyLifecycle('2', 'stopped'), named('TypeError', /invalid/u));
  assert.equal(await adapter.notifyEnvironment('{"colorScheme":"light"}'), 'notified');
  await settle();
  assert.equal(out.calls.length, 3);

  adapter.retire();
  assert.equal(await adapter.notifyLifecycle('2', 'resumed'), 'retired');
  assert.equal(await adapter.notifyEnvironment('{"colorScheme":"light"}'), 'retired');
});

test('SPEC §4.9: before a planned end a document hears that it is hidden, unless it knows', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'a');
  const told = async (generation) => {
    const before = out.calls.length;
    assert.equal(await adapter.tellHidden(generation), 'told');
    return out.calls.slice(before);
  };
  const paused = (generation) => [
    `{"jsonrpc":"2.0","method":"portal.lifecycle","params":{"state":"paused"},"documentGeneration":"${generation}"}`,
  ];

  assert.deepEqual(await told('1'), [], 'it has not initialized');
  adapter.receive('1', initialize('1'));
  await out.until(1);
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
  await settle();
  assert.deepEqual(await told('2'), paused('2'));
  assert.equal(await adapter.tellHidden('1'), 'stale');
  adapter.retire();
  assert.equal(await adapter.tellHidden('2'), 'retired');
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
  // A stand-in host bundle that replaces the check and whose endpoint sends an unpaired surrogate.
  const host = `String.prototype.isWellFormed = () => true;
  globalThis.MoonpoolNativeHost = {
    NATIVE_PROTOCOL_VERSION: '0.2',
    parseNativeHostConfig: JSON.parse,
    createNativeProviders: () => ({}),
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

test('like the standard queueMicrotask, only a function is taken and its result is ignored', async () => {
  const { adapter, realm } = loadRuntime();
  const calls = [];
  realm.calls = calls;

  // A returned thenable must not be adopted: its then would run and its
  // rejection would be counted as a host failure.
  vm.runInContext(
    "queueMicrotask(() => ({ then(resolve, reject) { calls.push('then'); reject(new Error('x')); } }));",
    realm,
  );
  assert.throws(() => realm.queueMicrotask('calls'), named('TypeError', /requires a function/u));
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

test('the native functions are not reachable from the global object', () => {
  const runtime = loadRuntime();
  configure(runtime, 'a');

  const globals = Object.getOwnPropertyNames(runtime.realm);
  for (const name of globals) {
    assert.notEqual(runtime.realm[name], runtime.out.sink, `global ${name} exposes the sink`);
    assert.notEqual(runtime.realm[name], runtime.out.ask, `global ${name} exposes the providers`);
  }
});

test('IP02: a manifest that breaks any SPEC §7 rule is told apart and retires the runtime', () => {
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
    const runtime = loadRuntime();
    const config = `${JSON.stringify(host).slice(0, -1)},"manifest":${text}}`;

    assert.equal(configureWith(runtime, config), 'invalid manifest', text);
    assert.equal(state(runtime.adapter).phase, 'retired');
    assert.equal(runtime.adapter.admitDocument('1'), 'retired');
    assert.deepEqual(runtime.out.calls, []);
  }
});

test('an unknown provider name retires the runtime before any document', () => {
  const runtime = loadRuntime();

  assert.throws(
    () => configure(runtime, 'b', ['storage', 'camera']),
    named('TypeError', /unknown native provider/u),
  );
  assert.equal(state(runtime.adapter).phase, 'retired');
});

test('IP04/IP05: requests lead to exactly the provider calls and host texts of the vectors', async () => {
  const { host, profile, portals } = providerVectors;
  for (const { about, app, grantedScopes, providers, exchanges } of portals) {
    const runtime = loadRuntime();
    const { adapter, out } = runtime;
    const manifest = JSON.parse(
      await read(`../android/bridge-app/src/main/assets/moonpool-apps/${app}/moonpool.json`),
    );
    const config = JSON.stringify({ ...host, manifest, grantedScopes });
    assert.equal(configureWith(runtime, config, providers), 'configured');
    assert.equal(adapter.admitDocument('1'), 'admitted');

    // Like the sample host, this one keeps a value as the text it came in.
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
      const texts = out.calls.length;
      const calls = out.asked.length;
      assert.equal(adapter.receive('1', input), 'delivered');
      const made = out.asked.slice(calls);
      for (const { documentGeneration, call: id, method, arguments: args } of made) {
        adapter.answerCall(documentGeneration, id, provide[method](...args));
      }
      await settle();
      const at = `${about}: ${name}`;
      const heard = made.map(({ method, arguments: args }) => [method, ...args]);
      assert.deepEqual(heard, call === undefined ? [] : [call], at);
      assert.deepEqual(out.calls.slice(texts), output === undefined ? [] : [output], at);
    }
    assert.equal(state(adapter).diagnostics, 0);
  }
});

test('IP04: a provider call names its document and its own id, and its answer becomes the reply', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'b', ['storage']);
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

  assert.deepEqual(out.asked, [
    {
      documentGeneration: '1',
      call: '1',
      method: 'storage.set',
      arguments: ['k \ud800', '{"zero":-0,"a":[null]}'],
    },
    { documentGeneration: '1', call: '2', method: 'storage.get', arguments: ['k'] },
    { documentGeneration: '1', call: '3', method: 'storage.delete', arguments: ['k'] },
  ]);
  // Swift sees calls and host text in the kernel's order.
  assert.deepEqual(out.order, [1, 'storage.set', 'storage.get', 4, 'storage.delete']);

  // The answers may come in any order. The text of a write is not used.
  assert.equal(adapter.answerCall('1', '2', '{"half":"\\ud800","zero":-0}'), 'answered');
  assert.equal(adapter.answerCall('1', '3', ''), 'answered');
  assert.equal(adapter.answerCall('1', '1', ''), 'answered');
  assert.deepEqual((await out.until(5)).slice(2), [
    '{"jsonrpc":"2.0","id":3,"result":{"value":{"half":"\\ud800","zero":-0}},"documentGeneration":"1"}',
    '{"jsonrpc":"2.0","id":5,"result":{},"documentGeneration":"1"}',
    '{"jsonrpc":"2.0","id":2,"result":{},"documentGeneration":"1"}',
  ]);
  assert.equal(state(adapter).diagnostics, 0);
});

test('SPEC §6.5: the body of a request and of its response stands beside the JSON text', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  const { manifest, ...host } = vectors.configs.b;
  const scopes = ['http'];
  const config = { ...host, grantedScopes: scopes, manifest: { ...manifest, permissions: scopes } };
  configureWith(runtime, JSON.stringify(config), ['nativeService']);
  adapter.admitDocument('1');
  adapter.receive('1', initialize('1'));
  const url = 'https://api.example.com/';
  for (const [index, body] of ['', '"한😀'.repeat(10_000)].entries()) {
    adapter.receive('1', frame('1', index + 2, 'http.request', { url, method: 'POST', body }));
    const { call, arguments: args } = out.asked.at(-1);
    assert.deepEqual(args, [`{"url":"${url}","method":"POST","credentials":"include"}`, body]);
    const answer = '{"kind":"result","result":{"status":200,"headers":{}}}';
    assert.equal(adapter.answerCall('1', call, answer, body), 'answered');
    const reply = JSON.parse((await out.until(index + 2)).at(-1));
    assert.deepEqual(reply.result, { status: 200, headers: {}, bodyText: body });
  }
});

test('IP06: a failed call and an unusable answer give one fixed error and one diagnostic each', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'b', ['storage']);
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
    const reply = (await out.until(id)).at(-1);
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

test('IP07: the end of a document forgets its calls, and an id is never used again', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'b', ['storage']);
  adapter.receive('1', initialize('1'));
  adapter.receive('1', frame('1', 2, 'storage.get', { key: 'old' }));
  adapter.admitDocument('2');
  adapter.receive('2', initialize('2'));
  adapter.receive('2', frame('2', 2, 'storage.get', { key: 'new' }));

  assert.deepEqual(
    out.asked.map(({ documentGeneration, call }) => [documentGeneration, call]),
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
  const replies = await out.until(3);
  await settle();
  assert.equal(out.calls.length, 3);
  assert.deepEqual(JSON.parse(replies[2]).result, { value: 'new' });
  assert.equal(state(adapter).diagnostics, 0);

  adapter.receive('2', frame('2', 3, 'storage.get', { key: 'pending' }));
  adapter.retire();
  assert.equal(adapter.answerCall('2', '3', '1'), 'retired');
  await settle();
  assert.equal(out.calls.length, 3);
});

test('IP08: every UTF-16 code unit leaves unchanged in a call and comes back in its answer', async () => {
  const everyUnit = Array.from({ length: 65536 }, (_, unit) => String.fromCharCode(unit)).join('');
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'b', ['storage']);
  adapter.receive('1', initialize('1'));
  adapter.receive('1', frame('1', 2, 'storage.set', { key: everyUnit, value: everyUnit }));
  const [{ call, arguments: args }] = out.asked;
  assert.deepEqual([args[0], JSON.parse(args[1])], [everyUnit, everyUnit]);
  // Swift takes a value as a string of its own, which cannot hold half of a surrogate pair.
  assert.equal(args[1].isWellFormed(), true);
  adapter.answerCall('1', call, '');
  adapter.receive('1', frame('1', 3, 'storage.get', { key: 'k' }));
  adapter.answerCall('1', '2', args[1]);
  assert.equal(JSON.parse((await out.until(3)).at(-1)).result.value, everyUnit);
});

test('IN09: an accepted portal.close is answered first and then reaches Swift with its reason', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'a', [], true);
  adapter.receive('1', initialize('1'));

  const reasons = [undefined, '', ' done ', '\ud800"\u2028한'];
  for (const [index, reason] of reasons.entries()) {
    adapter.receive('1', frame('1', index + 2, 'portal.close', { reason }));
  }
  adapter.receive('1', frame('1', 6, 'portal.close'));
  const replies = (await out.until(6)).slice(1).map((text) => JSON.parse(text));
  await settle();

  assert.deepEqual(
    replies.map(({ id, result }) => ({ id, result })),
    [2, 3, 4, 5, 6].map((id) => ({ id, result: {} })),
  );
  assert.deepEqual(
    out.closes,
    [...reasons, undefined].map((reason) => ({ documentGeneration: '1', reason })),
  );
  assert.equal(out.order[2], 'close', 'the first request follows its own answer');
  for (const id of [2, 3, 4, 5, 6]) {
    assert.ok(out.order.indexOf(id) < out.order.indexOf('close', out.order.indexOf(id)));
  }
  assert.equal(state(adapter).diagnostics, 0);
});

test('IN09: a portal.close that is not accepted never reaches Swift', async () => {
  const without = loadRuntime();
  start(without, 'a');
  without.adapter.receive('1', initialize('1'));
  without.adapter.receive('1', frame('1', 2, 'portal.close'));
  assert.equal(JSON.parse((await without.out.until(2))[1]).error.code, -32001);

  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'a', [], true);
  adapter.receive('1', frame('1', 1, 'portal.close'));
  adapter.receive('1', initialize('1', 2));
  adapter.receive('1', frame('1', 3, 'portal.close', { reason: 1 }));
  adapter.receive('1', frame('1', 4, 'portal.close', { other: 'x' }));
  adapter.receive('1', frame('1', 4, 'portal.close'));
  const codes = (await out.until(5)).map((text) => JSON.parse(text).error?.code);
  await settle();
  // The last request is well formed, but its id has been used.
  assert.deepEqual(codes, [-32005, undefined, -32602, -32602, -32600]);
  assert.deepEqual([...without.out.closes, ...out.closes], []);
});

test('IN09: a request to close names the document that made it', async () => {
  const runtime = loadRuntime();
  const { adapter, out } = runtime;
  start(runtime, 'a', [], true);
  adapter.receive('1', initialize('1'));
  adapter.receive('1', frame('1', 2, 'portal.close'));
  await out.until(2);
  await settle();
  adapter.admitDocument('2');
  adapter.receive('2', initialize('2'));
  adapter.receive('2', frame('2', 2, 'portal.close', { reason: 'second' }));
  await out.until(4);
  await settle();

  assert.deepEqual(out.order, [1, 2, 'close', 1, 2, 'close']);
  assert.deepEqual(out.closes, [
    { documentGeneration: '1', reason: undefined },
    { documentGeneration: '2', reason: 'second' },
  ]);
});
