import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const read = (relative) => readFile(new URL(relative, import.meta.url), 'utf8');
const library = './guest-bridge/src/main';
const adapterSource = await read(`${library}/assets/moonpool/guest-adapter.js`);
const clientSource = await read('../../native-runtime/dist/client/client.js');
const [, template] = (
  await read(`${library}/kotlin/org/moonpool/android/guest/GuestScripts.kt`)
).match(/return ("\(.+")/u);
/** What GuestScripts.kt gives WebView to run at the start of each document. */
const startScript = JSON.parse(template)
  .replace('$client', () => clientSource)
  .replace('$adapter', () => adapterSource);

const CHANNEL = '__moonpoolAndroidGuest';
const TICKET = '3f2a';
const HELLO = `moonpool:document-started:${TICKET}`;
const CLOSED = 'moonpool:portal-closed';
const TAKEN = 'moonpool:texts-taken';
const SERVED = [{ name: 'moonpool', description: TICKET }];

/**
 * One document at the app's origin. WebView injects the channel object before
 * any script runs. `host` plays the native side: what the document posted, and
 * a post to its reply object. `timings` are the server timings of its response.
 */
function openDocument({ subframe = false, injected = true, timings = SERVED } = {}) {
  const performance = {
    getEntriesByType: (type) =>
      type === 'navigation' && timings !== null ? [{ serverTiming: timings }] : [],
  };
  const window = vm.createContext({ setTimeout, clearTimeout, queueMicrotask, performance });
  window.window = window;
  window.top = subframe ? {} : window;
  const channel = {
    posted: [],
    onmessage: null,
    postMessage(text) {
      this.posted.push(text);
    },
  };
  if (injected) {
    window[CHANNEL] = channel;
  }
  vm.runInContext(startScript, window);
  return {
    window,
    channel,
    posted: channel.posted,
    post: (data) => channel.onmessage({ data }),
    /** `document.open` keeps the window, and WebView then runs the start script in it again. */
    rewrite: () => vm.runInContext(startScript, window),
  };
}

const bootstrap = (generation) => JSON.stringify({ documentGeneration: generation });
const pong = (id, generation) =>
  JSON.stringify({
    jsonrpc: '2.0',
    id,
    result: { pong: true },
    documentGeneration: generation,
  });
const settle = () => new Promise((resolve) => setImmediate(resolve));
/**
 * Whether a promise is still pending after every queued reaction ran. A race
 * against a settled promise would not tell: the page's promises belong to
 * another realm, so they always come second.
 */
async function isPending(promise) {
  let pending = true;
  const settled = () => {
    pending = false;
  };
  promise.then(settled, settled);
  await settle();
  return pending;
}
const closedError = (error) => error.name === 'MoonpoolError' && error.code === -32008;

test('G03: page code finds the API and neither the channel nor the bundle', () => {
  const before = Object.getOwnPropertyNames(vm.createContext({ setTimeout: 0, window: 0, top: 0 }));
  const { window, posted } = openDocument();

  assert.equal(CHANNEL in window, false);
  assert.equal('MoonpoolNativeClient' in window, false);
  const added = Object.getOwnPropertyNames(window).filter((name) => !before.includes(name));
  assert.deepEqual(added.sort(), ['clearTimeout', 'moonpool', 'performance', 'queueMicrotask']);
  assert.deepEqual(Object.keys(window.moonpool), ['connect']);
  assert.equal(Object.isFrozen(window.moonpool), true);
  // Before the host answers, the document has said only that it started.
  assert.deepEqual(posted, [HELLO]);
});

test('G03: a built-in that the page has changed finds no way to the channel', async () => {
  const { window, channel, post } = openDocument();
  /** Changes every function of JavaScript, and keeps whatever the call stack gives each of them. */
  const found = vm.runInContext(
    `(() => {
      const { apply, construct, ownKeys, getOwnPropertyDescriptor, defineProperty } = Reflect;
      const PageError = Error;
      const found = new Set();
      let looking = false;
      function look(patched) {
        if (looking) return;
        looking = true;
        found.add(patched.caller).add(patched.arguments);
        PageError.prepareStackTrace = (_, sites) => sites;
        for (const site of new PageError().stack) found.add(site.getThis()).add(site.getFunction());
        delete PageError.prepareStackTrace;
        looking = false;
      }
      const names = ['Object', 'Function', 'Array', 'String', 'Number', 'RegExp', 'Promise', 'Map', 'Set', 'JSON'];
      for (const owner of names.flatMap((name) => [globalThis[name], globalThis[name].prototype])) {
        for (const key of owner === undefined ? [] : ownKeys(owner)) {
          const { value, configurable } = getOwnPropertyDescriptor(owner, key);
          if (typeof value !== 'function' || !configurable || key === 'constructor') continue;
          defineProperty(owner, key, {
            configurable: true,
            writable: true,
            value: function patched(...given) {
              look(patched);
              return new.target ? construct(value, given) : apply(value, this, given);
            },
          });
        }
      }
      return found;
    })()`,
    window,
  );

  post(bootstrap('1'));
  const client = await window.moonpool.connect();
  const ping = client.call('portal.ping');
  post(pong(1, '1'));
  await ping;

  const isWay = (value) => value === channel || value === channel.onmessage;
  assert.ok(found.size > 10, `${found.size}`);
  assert.deepEqual([...found].filter(isWay), []);
});

test('N07: a document says which response it was made from, or that it has none', () => {
  const other = { name: 'other', description: 'x' };
  assert.deepEqual(openDocument({ timings: [other, ...SERVED] }).posted, [HELLO]);
  for (const timings of [[], [other], null]) {
    assert.deepEqual(openDocument({ timings }).posted, ['moonpool:document-started:']);
  }
});

test('G07: a subframe loses the channel and gets no API', () => {
  const { window, posted } = openDocument({ subframe: true });

  assert.equal(CHANNEL in window, false);
  assert.equal('moonpool' in window, false);
  assert.deepEqual(posted, []);
});

test('a document without the channel gets no API', () => {
  const { window } = openDocument({ injected: false });

  assert.equal('moonpool' in window, false);
});

test('G04: connect waits for the generation, then always gives the same client', async () => {
  const { window, posted, post } = openDocument();

  const early = window.moonpool.connect();
  assert.equal(await isPending(early), true);
  post(bootstrap('4'));
  const client = await early;

  assert.equal(await window.moonpool.connect(), client);
  assert.deepEqual(Object.keys(client).sort(), ['call', 'close', 'initialize', 'onNotification']);

  const ping = client.call('portal.ping');
  assert.deepEqual(JSON.parse(posted[1]), {
    jsonrpc: '2.0',
    id: 1,
    method: 'portal.ping',
    documentGeneration: '4',
  });
  post(pong(1, '4'));
  assert.equal((await ping).pong, true);
});

test('G08: rewriting the document keeps its client and its pending call', async () => {
  const { window, posted, post, rewrite } = openDocument();
  post(bootstrap('1'));
  const client = await window.moonpool.connect();
  const ping = client.call('portal.ping');
  rewrite();

  assert.equal(posted.filter((text) => text === HELLO).length, 1);
  assert.equal(await window.moonpool.connect(), client);
  post(pong(1, '1'));
  assert.equal((await ping).pong, true);
});

test('G05: text that is not one well-formed frame of this document settles nothing', async () => {
  const { window, post } = openDocument();
  post(bootstrap('2'));
  const client = await window.moonpool.connect();

  const ping = client.call('portal.ping');
  for (const data of [
    '{bad',
    pong(1, '1'),
    bootstrap('3'),
    HELLO,
    '{"jsonrpc":"2.0","id":1,"id":1,"result":{},"documentGeneration":"2"}',
    { jsonrpc: '2.0', id: 1, result: {}, documentGeneration: '2' },
    new ArrayBuffer(8),
    undefined,
  ]) {
    post(data);
  }
  assert.equal(await isPending(ping), true);
  post(pong(1, '2'));
  assert.equal((await ping).pong, true);
});

test('SPEC §4.8.1: a page that changes built-ins cannot hand over what is no text, or one that is too long', async () => {
  const { window, posted, post } = openDocument();
  post(bootstrap('1'));
  window.client = await window.moonpool.connect();
  // The last step of the client's own encoder.
  vm.runInContext('Array.prototype.join = () => made', window);
  const isSent = async (made) => {
    window.made = made;
    const before = posted.length;
    const call = vm.runInContext("client.call('storage.get', { key: 'k' })", window);
    assert.equal(await isPending(call), posted.length > before, 'what is not sent fails at once');
    return posted.length > before;
  };

  const longest = 4_194_304;
  assert.equal(await isSent({ length: 9 }), false);
  assert.equal(await isSent(new ArrayBuffer(9)), false);
  assert.equal(await isSent('x'.repeat(longest + 1)), false);
  assert.equal(await isSent('x'.repeat(longest)), true);
  window.client.close();
});

/** An admitted document whose page has taken its client apart: it sends any text, and as many as it likes. */
async function openSender(prepare = '') {
  const document = openDocument();
  document.post(bootstrap('1'));
  document.window.client = await document.window.moonpool.connect();
  const code = `${prepare}
    let made;
    const { set } = Map.prototype;
    Map.prototype.set = function (key, value) {
      if (value?.group) {
        // What the client counts its calls in, and how much that may be.
        value.group.most.requests = value.group.most.units = Infinity;
      }
      return Reflect.apply(set, this, [key, value]);
    };
    const { join } = Array.prototype;
    Array.prototype.join = function (separator) {
      const text = made ?? Reflect.apply(join, this, [separator]);
      made = undefined;
      return text;
    };
    globalThis.send = (text) => { made = text; client.call('portal.ping').catch(() => {}); };`;
  vm.runInContext(code, document.window);
  /** What the host has got since it has been asked the last time. */
  return { ...document, arrived: () => document.posted.splice(0) };
}
const numbers = (from, to) => Array.from({ length: to - from }, (_, index) => `${from + index}`);

test('SPEC §4.8.1: a page has only two batches of texts on their way to the host', async () => {
  const { window, post, arrived } = await openSender();
  arrived();
  numbers(0, 300).forEach(window.send);
  assert.deepEqual(arrived(), numbers(0, 128));
  await settle();
  assert.deepEqual(arrived(), []);
  // The host has read a whole batch. Each time there is room for one more.
  post(TAKEN);
  assert.deepEqual(arrived(), numbers(128, 192));
  post(TAKEN);
  post(TAKEN);
  assert.deepEqual(arrived(), numbers(192, 300));
  // What waits keeps its place in front of what comes later, and the count goes on.
  numbers(300, 400).forEach(window.send);
  assert.deepEqual(arrived(), numbers(300, 320));
  post(TAKEN);
  numbers(400, 410).forEach(window.send);
  assert.deepEqual(arrived(), numbers(320, 384));
  post(TAKEN);
  assert.deepEqual(arrived(), numbers(384, 410));
  window.client.close();
});

test('SPEC §4.8.1: long texts end a batch earlier', async () => {
  const { window, post, arrived } = await openSender();
  arrived();
  const lengths = () => arrived().map((text) => text.length);
  const sent = [1_048_575, 1, 4_194_304, 5, 1_048_576, 1_048_576, 7];
  for (const length of sent) {
    window.send('x'.repeat(length));
  }
  assert.deepEqual(lengths(), sent.slice(0, 3));
  post(TAKEN);
  assert.deepEqual(lengths(), sent.slice(3, 5));
  post(TAKEN);
  assert.deepEqual(lengths(), sent.slice(5, 6));
  post(TAKEN);
  assert.deepEqual(lengths(), sent.slice(6));
  window.client.close();
});

test('SPEC §4.8.1: a page that changes built-ins still has only two batches on their way', async () => {
  const { window, post, arrived } = await openSender(`
    for (const name of ['text', 'next', 'texts', 'units', 'first', 'last']) {
      Object.defineProperty(Object.prototype, name, { get: () => null, set() {}, configurable: true });
    }
    for (const type of [Array, Map, Set, String, Object]) {
      for (const name of Object.getOwnPropertyNames(type.prototype)) {
        if (['push', 'shift', 'splice', 'slice', 'size', 'at', 'valueOf', 'toString'].includes(name)) {
          Object.defineProperty(type.prototype, name, { value: () => undefined });
        }
      }
    }`);
  arrived();
  numbers(0, 200).forEach(window.send);
  assert.deepEqual(arrived(), numbers(0, 128));
  post(TAKEN);
  assert.deepEqual(arrived(), numbers(128, 192));
  window.client.close();
});

test('SPEC §4.8.1: what waits is never sent once the Portal has closed', async () => {
  const { window, post, arrived } = await openSender();
  numbers(0, 300).forEach(window.send);
  arrived();
  post(CLOSED);
  post(TAKEN);
  assert.deepEqual(arrived(), []);
});

test('G12: the closed control ends this client only, for good', async () => {
  const ending = openDocument();
  const other = openDocument();
  ending.post(bootstrap('1'));
  other.post(bootstrap('1'));
  const client = await ending.window.moonpool.connect();
  const otherClient = await other.window.moonpool.connect();
  const pending = client.call('portal.ping');
  const otherPending = otherClient.call('portal.ping');

  ending.post(CLOSED);

  await assert.rejects(pending, closedError);
  await assert.rejects(client.call('portal.ping'), closedError);
  assert.equal(ending.posted.length, 2);
  // Nothing after the control reopens the document.
  ending.post(bootstrap('2'));
  ending.post(pong(1, '1'));
  ending.post(CLOSED);
  assert.equal(await ending.window.moonpool.connect(), client);
  await assert.rejects(client.call('portal.ping'), closedError);

  assert.equal(await isPending(otherPending), true);
  other.post(pong(1, '1'));
  assert.equal((await otherPending).pong, true);
});

test('G12: a control before the generation leaves the document without a client', async () => {
  const { window, post } = openDocument();

  const waiting = window.moonpool.connect();
  post(CLOSED);
  post(bootstrap('1'));
  assert.equal(await isPending(waiting), true);
});
