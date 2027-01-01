import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const read = (relative) => readFile(new URL(relative, import.meta.url), 'utf8');
const adapterSource = await read('./guest-bridge/src/main/assets/moonpool/guest-adapter.js');
const clientSource = await read('../../native-runtime/dist/client/client.js');
/** What GuestScripts.kt gives WebView to run at the start of each document. */
const startScript = `(() => {\n${clientSource}\n${adapterSource}\n})();`;

const CHANNEL = '__moonpoolAndroidGuest';
const TICKET = '3f2a';
const HELLO = `moonpool:document-started:${TICKET}`;
const CLOSED = 'moonpool:portal-closed';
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
