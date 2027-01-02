import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const read = (relative) => readFile(new URL(relative, import.meta.url), 'utf8');
const resource = (name) =>
  read(`./GuestBridge/Sources/MoonpoolGuestBridge/Resources/moonpool/${name}`);
const adapterSource = await resource('guest-adapter.js');
const relaySource = await resource('guest-relay.js');
const clientSource = await read('../../native-runtime/dist/client/client.js');
const [, template] = (
  await read('./GuestBridge/Sources/MoonpoolGuestBridge/GuestScripts.swift')
).match(/page: ("\(.+"), relay/u);
/** What GuestScripts.swift gives WebKit to run in the page at the start of each main document. */
const startScript = JSON.parse(template.replaceAll('\\(', '$('))
  .replace('$(client)', () => clientSource)
  .replace('$(adapter)', () => adapterSource);

const STARTED = 'moonpool:document-started';

class HTMLElement extends EventTarget {}
/** An event whose detail another script world gets as a copy, like in WebKit. */
class CustomEvent extends Event {
  constructor(type, { detail }) {
    super(type);
    this.detail = structuredClone(detail);
  }
}
class InputEvent extends Event {
  constructor(type, { detail = 0, data = null } = {}) {
    super(type);
    this.detail = Math.trunc(Number(detail)) || 0;
    this.data = data === null ? null : String(data);
  }
}
class MouseEvent extends Event {
  constructor(type, { relatedTarget }) {
    super(type);
    this.relatedTarget = relatedTarget;
  }
}

/**
 * One main document with its two script worlds: the page's, and the library's, which alone has
 * the message handler. They share the events of the window and the elements. WebKit runs the
 * start scripts of the worlds in any order. The test plays the host: `posted` has each message
 * with the two ways to answer it, and `posting` is called with each one before it leaves. Each
 * step of a test stands for a whole turn of page code, so what waits for the end of that runs at
 * once, unless the test replaces `atEnd`.
 */
function openDocument({ protocol = 'moonpool:', relayFirst = false } = {}) {
  const window = vm.createContext({ setTimeout, clearTimeout, queueMicrotask });
  const world = vm.createContext({});
  const listeners = [];
  const posted = [];
  const page = { posting: () => {}, atEnd: (work) => work() };
  const handler = {
    postMessage(body) {
      assert.equal(this, handler, 'WebKit refuses the call on any other object');
      page.posting(body);
      return new Promise((resolve, reject) => {
        posted.push({ body, answer: resolve, refuse: () => reject(new Error('closed')) });
      });
    },
  };
  const shared = {
    CustomEvent,
    Event,
    InputEvent,
    MouseEvent,
    addEventListener(type, listener, options) {
      const capture = options === true || options?.capture === true;
      listeners.push({ type, listener, capture, once: options?.once === true });
    },
    removeEventListener(type, listener) {
      const at = listeners.findIndex((entry) => entry.type === type && entry.listener === listener);
      if (at >= 0) {
        listeners.splice(at, 1);
      }
    },
    dispatchEvent(event) {
      for (const { listener } of listeners.filter(({ type }) => type === event.type)) {
        listener(event);
      }
    },
  };
  const document = { createElement: () => new HTMLElement() };
  Object.assign(window, shared, { window, location: { protocol }, document });
  Object.assign(world, shared, {
    EventTarget,
    HTMLElement,
    queueMicrotask: (work) => page.atEnd(work),
    window: world,
    webkit: { messageHandlers: { moonpool: handler } },
  });
  const run = () => {
    const starts = [
      () => vm.runInContext(startScript, window),
      () => vm.runInContext(relaySource, world),
    ];
    for (const each of relayFirst ? starts.reverse() : starts) {
      each();
    }
  };
  run();
  return Object.assign(page, {
    window,
    handler,
    posted,
    /** The message with this position; negative ones count from the last. */
    message: (index) => posted.at(index),
    bodies: () => posted.map(({ body }) => body),
    /** Like WebKit, runs the capturing listeners of the window first. */
    pageshow(persisted, { isTrusted = true } = {}) {
      const called = listeners.filter(({ type }) => type === 'pageshow');
      for (const capture of [true, false]) {
        for (const entry of called.filter((candidate) => candidate.capture === capture)) {
          entry.listener({ persisted, isTrusted });
          if (entry.once) {
            listeners.splice(listeners.indexOf(entry), 1);
          }
        }
      }
    },
    /** `document.open` keeps the window without its listeners, and WebKit runs the start script in it again. */
    rewrite() {
      listeners.length = 0;
      run();
    },
  });
}

const pong = (id, generation) =>
  JSON.stringify({ jsonrpc: '2.0', id, result: { pong: true }, documentGeneration: generation });
const ping = (id, generation) =>
  JSON.stringify({ jsonrpc: '2.0', id, method: 'portal.ping', documentGeneration: generation });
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
/** Admits the document that sent the last start text. */
async function admit(page, generation, key = `key ${generation}:`) {
  assert.equal(page.message(-1).body, STARTED);
  page.message(-1).answer([generation, key]);
  const client = await page.window.moonpool.connect();
  assert.equal(page.message(-1).body, key);
  return client;
}
const closedError = (error) => error.name === 'MoonpoolError' && error.code === -32008;

test('IG03: page code finds the API and not the bundle', () => {
  const before = ['CustomEvent', 'Event', 'InputEvent', 'MouseEvent', 'addEventListener'];
  before.push('dispatchEvent', 'document', 'location', 'removeEventListener');
  const known = Object.getOwnPropertyNames(vm.createContext({ setTimeout: 0, window: 0 }));
  const { window, bodies } = openDocument();

  assert.equal('MoonpoolNativeClient' in window, false);
  const added = Object.getOwnPropertyNames(window).filter((name) => !known.includes(name));
  assert.deepEqual(added.sort(), [...before, 'clearTimeout', 'moonpool', 'queueMicrotask'].sort());
  assert.deepEqual(Object.keys(window.moonpool), ['connect']);
  assert.equal(Object.isFrozen(window.moonpool), true);
  // Before the host answers, the document has said only that it started.
  assert.deepEqual(bodies(), [STARTED]);
});

test('IG03: a script of the page may name its own constant after the API', () => {
  const { window } = openDocument();

  vm.runInContext('const moonpool = window.moonpool; globalThis.found = moonpool.connect;', window);
  assert.equal(window.found, window.moonpool.connect);
});

test('IG03: a main document of another scheme gets no API and says nothing', () => {
  for (const protocol of ['about:', 'blob:', 'data:', 'https:']) {
    const { window, bodies } = openDocument({ protocol });

    assert.equal('moonpool' in window, false);
    assert.deepEqual(bodies(), []);
  }
});

test('IG04: it makes no difference which world WebKit runs first', async () => {
  for (const relayFirst of [false, true]) {
    const page = openDocument({ relayFirst });
    const client = await admit(page, '1');
    const call = client.call('portal.ping');

    page.posted[1].answer([pong(1, '1')]);
    assert.equal((await call).pong, true);
    assert.deepEqual(page.bodies().slice(0, 2), [STARTED, 'key 1:']);
  }
});

test('S03: whatever a page brings to the relay, only its texts get to the host', async () => {
  const page = openDocument();
  const { window } = page;
  const line = window.document.createElement('i');
  window.dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
  const answers = [];
  line.addEventListener('moonpool:answer', ({ detail }) => answers.push(detail));
  const post = (event) => line.dispatchEvent(event);

  for (const body of ['text', 1, null, ['text'], { text: 'text' }, new Uint8Array(4)]) {
    post(new CustomEvent('moonpool:post', { detail: [1, body] }));
    post(new CustomEvent('moonpool:post', { detail: body }));
  }
  post(new Event('moonpool:post'));
  post(new InputEvent('moonpool:post', { detail: 1 }));
  assert.deepEqual(page.bodies(), [STARTED]);

  post(new InputEvent('moonpool:post', { detail: 1, data: 'taken' }));
  post(new InputEvent('moonpool:post', { detail: 2, data: 'refused' }));
  assert.deepEqual(page.bodies(), [STARTED, 'taken', 'refused']);
  page.posted[1].answer('value');
  page.posted[2].refuse();
  await settle();
  assert.deepEqual(answers, [
    [1, 'value'],
    [2, null, 'Error: closed'],
  ]);
});

test('S03: the relay reads nothing that could run code of the page', () => {
  const { window } = openDocument();
  const line = window.document.createElement('i');
  const read = [];
  // WebKit copies these for another script world at the moment when they are read, and asks the getters in them.
  const trap = (type) => {
    const event = new Event(type);
    for (const name of ['data', 'detail', 'state', 'error', 'reason']) {
      Object.defineProperty(event, name, { get: () => read.push(name) });
    }
    return event;
  };
  window.dispatchEvent(trap('moonpool:line'));
  window.dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
  line.dispatchEvent(trap('moonpool:post'));

  assert.deepEqual(read, []);
});

test('S03: the relay is strict, so no function can say that the relay called it', () => {
  const page = openDocument();
  const callers = [];
  const ask = 'return function ask() { callers.push(ask.caller); return Promise.resolve(); }';
  page.handler.postMessage = new Function('callers', ask)(callers);
  const line = page.window.document.createElement('i');
  page.window.dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
  line.dispatchEvent(new InputEvent('moonpool:post', { detail: 1, data: 'text' }));

  assert.deepEqual(callers, [null]);
});

test('S03: the scripts in the page are strict too', async () => {
  const page = openDocument();
  const callers = vm.runInContext(
    `(() => {
      const { parse } = JSON;
      const callers = [];
      JSON.parse = function changed(text) {
        callers.push(changed.caller);
        return parse(text);
      };
      return callers;
    })()`,
    page.window,
  );
  const client = await admit(page, '1');
  const call = client.call('portal.ping');
  page.posted[1].answer([pong(1, '1')]);
  await call;
  assert.ok(callers.length > 0);
  assert.ok(callers.every((caller) => caller === null));
});

test('S03: nothing that a page brings makes the relay fail', async () => {
  const page = openDocument();
  const { window } = page;
  const failures = [];
  const failed = (error) => failures.push(error);
  process.on('unhandledRejection', failed);
  process.on('uncaughtException', failed);
  const bring = (line) =>
    window.dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
  const send = (line, event) => EventTarget.prototype.dispatchEvent.call(line, event);

  // An element of the page can have a child whose name hides its own methods.
  const form = window.document.createElement('form');
  Object.assign(form, { addEventListener: {}, dispatchEvent: {} });
  bring(form);
  for (const detail of [null, 1, 'text', {}, [], [1], [1, 'text']]) {
    send(form, new CustomEvent('moonpool:post', { detail }));
  }
  send(form, new InputEvent('moonpool:post', { detail: 1, data: 'taken' }));
  send(form, new InputEvent('moonpool:post', { detail: 2, data: 'refused' }));
  assert.deepEqual(page.bodies(), [STARTED, 'taken', 'refused']);
  page.posted[1].answer('value');
  page.posted[2].refuse();
  // Only an element can be a line.
  for (const line of [null, window, new EventTarget()]) {
    bring(line);
  }
  await settle();
  await settle();
  process.off('unhandledRejection', failed);
  process.off('uncaughtException', failed);
  assert.deepEqual(failures, []);
});

test('S03: a text leaves when the code of the page has ended, with the whole stack', () => {
  const page = openDocument();
  const line = page.window.document.createElement('i');
  page.window.dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
  const waiting = [];
  page.atEnd = (work) => waiting.push(work);

  line.dispatchEvent(new InputEvent('moonpool:post', { detail: 1, data: 'text' }));
  assert.deepEqual(page.bodies(), [STARTED]);
  for (const work of waiting) {
    work();
  }
  assert.deepEqual(page.bodies(), [STARTED, 'text']);
});

test('IG03: a page may have things of its own under the names of what the adapter uses', async () => {
  const page = openDocument();
  const client = await admit(page, '1');
  vm.runInContext('InputEvent = class {}; MouseEvent = null; Event = null;', page.window);
  const call = client.call('portal.ping');

  assert.deepEqual(page.bodies(), [STARTED, 'key 1:', `key 1:${ping(1, '1')}`]);
  page.posted[1].answer([pong(1, '1')]);
  assert.equal((await call).pong, true);
});

test('IG04: an adapter brings its element once, whatever the page says', async () => {
  const page = openDocument();
  await admit(page, '1');
  page.window.dispatchEvent(new Event('moonpool:relay'));
  const client = await page.window.moonpool.connect();
  const call = client.call('portal.ping');

  assert.deepEqual(page.bodies(), [STARTED, 'key 1:', `key 1:${ping(1, '1')}`]);
  page.posted[1].answer([pong(1, '1')]);
  assert.equal((await call).pong, true);
});

test('IG04: connect waits for the generation, then always gives the same client', async () => {
  const page = openDocument();

  const early = page.window.moonpool.connect();
  assert.equal(await isPending(early), true);
  const client = await admit(page, '4');

  assert.equal(await early, client);
  assert.equal(await page.window.moonpool.connect(), client);
  assert.deepEqual(Object.keys(client).sort(), ['call', 'close', 'initialize', 'onNotification']);
});

test('IG04: each text leaves after the key, and the answers come with the open request', async () => {
  const page = openDocument();
  const client = await admit(page, '4', 'secret:');
  const request = page.message(-1);

  const calls = [client.call('portal.ping'), client.call('portal.ping')];
  assert.deepEqual(page.bodies().slice(2), [`secret:${ping(1, '4')}`, `secret:${ping(2, '4')}`]);
  // A text the host has taken is answered with nothing.
  page.message(-1).answer(undefined);
  await settle();
  assert.equal(page.posted.length, 4);

  request.answer([pong(1, '4'), pong(2, '4')]);
  assert.deepEqual(
    (await Promise.all(calls)).map((result) => result.pong),
    [true, true],
  );
  // One new request follows.
  await settle();
  assert.deepEqual(page.bodies().slice(4), ['secret:']);
});

test('IG05: the texts of one answer are taken in their order', async () => {
  const page = openDocument();
  const client = await admit(page, '1');
  const heard = [];
  client.onNotification(({ params }) => heard.push(params.state));
  const note = (state) =>
    JSON.stringify({
      jsonrpc: '2.0',
      method: 'portal.lifecycle',
      params: { state },
      documentGeneration: '1',
    });

  page.message(-1).answer([note('paused'), note('resumed'), note('resumed')]);
  await settle();
  page.message(-1).answer([note('paused')]);
  await settle();
  assert.deepEqual(heard, ['paused', 'resumed', 'resumed', 'paused']);
});

test('IG05: text that is not one well-formed frame of this document settles nothing', async () => {
  const page = openDocument();
  const client = await admit(page, '2');
  const request = page.message(-1);
  const call = client.call('portal.ping');

  request.answer([
    '{bad',
    pong(1, '1'),
    STARTED,
    '{"jsonrpc":"2.0","id":1,"id":1,"result":{},"documentGeneration":"2"}',
    { jsonrpc: '2.0', id: 1, result: {}, documentGeneration: '2' },
    undefined,
  ]);
  assert.equal(await isPending(call), true);
  page.message(-1).answer([pong(1, '2')]);
  assert.equal((await call).pong, true);
});

test('IG08: rewriting the document keeps its client and its pending call', async () => {
  const page = openDocument();
  const client = await admit(page, '1');
  const request = page.message(-1);
  const call = client.call('portal.ping');
  page.rewrite();

  assert.equal(page.bodies().filter((body) => body === STARTED).length, 1);
  assert.equal(await page.window.moonpool.connect(), client);
  request.answer([pong(1, '1')]);
  assert.equal((await call).pong, true);
});

test('IG09: a document that is not admitted never gets a client', async () => {
  // WebKit itself answers with nothing if the host has just removed the handler.
  for (const end of [({ refuse }) => refuse(), ({ answer }) => answer(undefined)]) {
    const page = openDocument();
    const waiting = page.window.moonpool.connect();

    // Node ends the process for a rejection that nobody handles.
    end(page.message(-1));
    assert.equal(await isPending(waiting), true);
    assert.deepEqual(page.bodies(), [STARTED]);
  }
});

test('IG12: a refused request ends this client only, for good, after every earlier text', async () => {
  const ending = openDocument();
  const other = openDocument();
  const client = await admit(ending, '1');
  const otherClient = await admit(other, '1');
  const otherRequest = other.message(-1);
  const request = ending.message(-1);
  const calls = [client.call('portal.ping'), client.call('portal.ping')];
  const otherCall = otherClient.call('portal.ping');

  request.answer([pong(1, '1')]);
  await settle();
  ending.message(-1).refuse();

  assert.equal((await calls[0]).pong, true);
  await assert.rejects(calls[1], closedError);
  await assert.rejects(client.call('portal.ping'), closedError);
  // Nothing more leaves, and nothing opens the client again.
  const sent = ending.posted.length;
  ending.pageshow(false);
  await settle();
  assert.equal(ending.posted.length, sent);
  assert.equal(await ending.window.moonpool.connect(), client);

  assert.equal(await isPending(otherCall), true);
  otherRequest.answer([pong(1, '1')]);
  assert.equal((await otherCall).pong, true);
});

test('IG12: an answer without texts ends the client too', async () => {
  for (const answer of [undefined, null, 5]) {
    const page = openDocument();
    const client = await admit(page, '1');
    const call = client.call('portal.ping');

    page.posted[1].answer(answer);
    await assert.rejects(call, closedError);
    await settle();
    assert.equal(page.posted.length, 3);
  }
});

test('IG12: a text the host refuses is only lost', async () => {
  const page = openDocument();
  const client = await admit(page, '1');
  const request = page.message(-1);
  const call = client.call('portal.ping');

  // Node ends the process for a rejection that nobody handles.
  page.message(-1).refuse();
  assert.equal(await isPending(call), true);
  request.answer([pong(1, '1')]);
  assert.equal((await call).pong, true);
});

test('IG16: a document from the page cache closes its client before it starts again', async () => {
  const page = openDocument();
  const old = await admit(page, '1');
  const oldRequest = page.message(-1);
  const pending = old.call('portal.ping');
  const seen = [];
  page.window.addEventListener(
    'pageshow',
    () => seen.push(old.call('portal.ping'), page.window.moonpool.connect()),
    { capture: true },
  );
  // An open client would send this call ahead of the new start.
  let before;
  page.posting = (body) => {
    if (body === STARTED) {
      before = old.call('portal.ping');
    }
  };

  page.pageshow(true);
  await assert.rejects(before, closedError);
  assert.deepEqual(page.bodies().slice(3), [STARTED]);
  // What was answered while the document was away is settled only now.
  oldRequest.refuse();
  const [late, connecting] = seen;
  await assert.rejects(pending, closedError);
  await assert.rejects(late, closedError);
  assert.equal(await isPending(connecting), true);
  assert.deepEqual(page.bodies().slice(3), [STARTED]);

  const client = await admit(page, '3', 'another key:');
  assert.notEqual(client, old);
  assert.equal(await connecting, client);
  const call = client.call('portal.ping');
  assert.equal(page.message(-1).body, `another key:${ping(1, '3')}`);
  page.message(-2).answer([pong(1, '3')]);
  assert.equal((await call).pong, true);
  await assert.rejects(old.call('portal.ping'), closedError);
});

test('IG16: every return from the page cache starts again', async () => {
  const page = openDocument();
  let client = await admit(page, '1');
  for (const generation of ['3', '5']) {
    page.pageshow(true);
    await assert.rejects(client.call('portal.ping'), closedError);

    client = await admit(page, generation);
    const call = client.call('portal.ping');
    page.message(-2).answer([pong(1, generation)]);
    assert.equal((await call).pong, true);
  }
});

test('IG16: a first load is no return from the page cache, nor is an event that the page made', async () => {
  const page = openDocument();
  page.pageshow(false);
  assert.deepEqual(page.bodies(), [STARTED]);

  const client = await admit(page, '1');
  const sent = page.posted.length;
  page.pageshow(true, { isTrusted: false });
  assert.equal(page.posted.length, sent);
  assert.equal(await page.window.moonpool.connect(), client);
});

test('IG16: a rewritten document has lost the listener, so it keeps its ended client', async () => {
  const page = openDocument();
  const client = await admit(page, '1');
  const request = page.message(-1);
  page.rewrite();
  const sent = page.posted.length;

  page.pageshow(true);
  request.refuse();
  await settle();
  assert.equal(await page.window.moonpool.connect(), client);
  await assert.rejects(client.call('portal.ping'), closedError);
  assert.equal(page.posted.length, sent);
});

test('IG16: a document that left before its answer came does not use it', async () => {
  const page = openDocument();
  const early = page.window.moonpool.connect();
  const [first] = page.posted;

  page.pageshow(true);
  first.answer(['1', 'old key']);
  const closed = await early;
  await assert.rejects(closed.call('portal.ping'), closedError);
  assert.deepEqual(page.bodies(), [STARTED, STARTED]);

  const client = await admit(page, '2');
  assert.notEqual(client, closed);
});
