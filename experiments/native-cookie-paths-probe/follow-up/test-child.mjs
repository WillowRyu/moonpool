import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const script = await readFile(new URL('./child.js', import.meta.url), 'utf8');

test('a failed image decode still records the child fetch and the cookie read', async () => {
  const url = 'https://example.invalid';
  const window = { origin: url };
  const calls = [];
  const target = 'https://localhost:1234/child-fetch?run=fixture&case=fetch';
  const context = {
    window,
    parent: { location: { href: `${url}/entry` } },
    location: { href: `${url}/child` },
    document: {
      baseURI: `${url}/child`,
      cookie: '',
      body: { dataset: { target }, append() {} },
      addEventListener() {},
    },
    Image: class {
      async decode() {
        throw new Error('Invalid image bytes');
      }
    },
    async fetch(address) {
      calls.push(address);
      return { ok: true, text: async () => 'child response' };
    },
  };
  await vm.runInNewContext(script, context);
  assert.deepEqual(calls, [target]);
  assert.equal(window.c09Child.imageDecoded, false);
  assert.equal(window.c09Child.fetch, 'child response');
  assert.equal(window.c09Child.cookie, '');
});

test('blank entry measures the document it attached and detects a same-URL replacement', async () => {
  const window = {};
  const attributes = new Set();
  const injected = [];
  const initial = {
    URL: 'about:blank',
    body: { dataset: {}, append: (node) => injected.push(node) },
    createElement(tag) {
      assert.equal(tag, 'script');
      return {};
    },
  };
  const frame = { contentDocument: null, hasAttribute: (name) => attributes.has(name) };
  const target = 'https://localhost:1234/child-fetch?run=blank&case=fetch';
  const document = {
    createElement(tag) {
      assert.equal(tag, 'iframe');
      return frame;
    },
    body: {
      dataset: { target },
      append(node) {
        assert.equal(node, frame);
        frame.contentDocument = initial;
      },
    },
    currentScript: { textContent: script },
  };

  await vm.runInNewContext(script, { document, window, parent: window });
  assert.equal(initial.body.dataset.target, target);
  assert.deepEqual(injected, [{ textContent: script }]);
  assert.deepEqual(
    { ...window.c09BlankEvidence(initial) },
    {
      urlAtAttach: 'about:blank',
      sameDocument: true,
      srcAbsent: true,
      srcdocAbsent: true,
    },
  );
  attributes.add('src');
  assert.equal(window.c09BlankEvidence(initial).srcAbsent, false);
  frame.contentDocument = { URL: initial.URL };
  assert.equal(window.c09BlankEvidence(initial).sameDocument, false);
  assert.equal(window.c09BlankEvidence(frame.contentDocument).sameDocument, false);
});

for (const [kind, channel] of [
  ['blank-navigation', 'fetch'],
  ['blank-navigation', 'xhr'],
  ['blank-navigation', 'beacon'],
  ['blank-navigation-redirects', 'fetch'],
  ['srcdoc-navigation', 'xhr'],
  ['srcdoc-navigation', 'beacon'],
  ['srcdoc-navigation-redirects', 'fetch'],
]) {
  test(`${kind} starts ${channel} only in the marked child's replacement`, async () => {
    const isSrcdoc = kind.startsWith('srcdoc-navigation');
    const previousMarker = isSrcdoc ? 'before-srcdoc' : 'before-blank';
    const replacementUrl = isSrcdoc ? 'about:srcdoc' : 'about:blank';
    const origin = 'https://mp-child.invalid';
    const target = `https://localhost:1234/child-${channel}?run=nav&case=${channel}`;
    const window = { origin };
    const injected = [];
    function fixtureDocument(url, marker = null) {
      return {
        URL: url,
        getElementById(id) {
          return id === marker ? { id } : null;
        },
        createElement: () => ({}),
        body: { dataset: {}, append: (node) => injected.push({ url, source: node.textContent }) },
      };
    }
    const initial = fixtureDocument('about:blank');
    const previous = fixtureDocument(`${origin}/child`, previousMarker);
    let onLoad;
    const frame = {
      contentDocument: initial,
      addEventListener(event, handler) {
        assert.equal(event, 'load');
        onLoad = handler;
      },
      removeEventListener(event, handler) {
        assert.equal(event, 'load');
        assert.equal(handler, onLoad);
        onLoad = null;
      },
      getAttribute(name) {
        return this[name] ?? null;
      },
    };
    const document = {
      createElement: () => frame,
      currentScript: { textContent: script },
      body: { dataset: { target, kind, channel }, append() {} },
    };
    await vm.runInNewContext(script, { document, window, parent: window });
    const previousUrl = `${origin}/child`;
    assert.equal(frame.src, previousUrl);
    onLoad();
    frame.contentDocument = fixtureDocument(previousUrl);
    onLoad();
    assert.equal(frame.src, previousUrl);
    frame.contentDocument = previous;
    onLoad();
    if (isSrcdoc) {
      assert.equal(frame.src, previousUrl);
      assert.match(frame.srcdoc, /id="srcdoc-replacement"/);
      frame.contentDocument = fixtureDocument(replacementUrl);
      onLoad();
      assert.equal(injected.length, 0);
    } else {
      assert.equal(frame.src, replacementUrl);
    }
    onLoad();
    assert.equal(injected.length, 0);
    assert.equal(window.c09Navigation, undefined);
    const replacement = fixtureDocument(replacementUrl, isSrcdoc ? 'srcdoc-replacement' : null);
    frame.contentDocument = replacement;
    onLoad();
    assert.equal(onLoad, null);
    assert.deepEqual(injected, [{ url: replacementUrl, source: script }]);
    assert.equal(replacement.body.dataset.target, target);
    assert.equal(replacement.body.dataset.channel, channel);
    if (kind.endsWith('-redirects')) {
      assert.equal(replacement.body.dataset.kind, kind);
    }
    assert.deepEqual(
      { ...window.c09Navigation },
      {
        previousUrl,
        previousMarker,
        ...(isSrcdoc
          ? {
              srcAtReplacement: previousUrl,
              srcdocMatches: true,
              replacementMarker: 'srcdoc-replacement',
            }
          : { requestedUrl: replacementUrl }),
        replacementUrl,
        documentReplaced: true,
      },
    );
    assert.equal(window.c09SameReplacement(previous), false);
    assert.equal(window.c09SameReplacement(replacement), true);
    frame.contentDocument = fixtureDocument(replacementUrl);
    assert.equal(window.c09SameReplacement(replacement), false);
    assert.equal(window.c09SameReplacement(frame.contentDocument), false);
  });
}

test('only an attached grandchild starts the requests and it rechecks the chain on completion', async () => {
  const origin = 'https://example.invalid';
  const urls = ['/entry', '/child', '/grandchild'].map((path) => origin + path);
  async function run({ detached = false, replaceMiddle = false } = {}) {
    const entry = { URL: urls[0] };
    const middle = { URL: urls[1] };
    const target = 'https://localhost:1234/child-fetch?run=nested&case=fetch';
    const leaf = {
      URL: urls[2],
      baseURI: urls[2],
      cookie: '',
      addEventListener() {},
      body: { dataset: { kind: 'nested', target }, append() {} },
    };
    const outer = { ownerDocument: entry, contentDocument: middle, isConnected: true };
    const inner = { ownerDocument: middle, contentDocument: leaf, isConnected: !detached };
    const top = { document: entry };
    const parent = {
      parent: top,
      document: middle,
      frameElement: outer,
      location: { href: urls[1] },
    };
    const window = { origin, parent, top, document: leaf, frameElement: inner };
    const calls = [];
    await vm.runInNewContext(script, {
      window,
      parent,
      top,
      document: leaf,
      location: { href: urls[2] },
      Image: class {
        async decode() {
          calls.push('image');
        }
      },
      async fetch() {
        calls.push('fetch');
        if (replaceMiddle) {
          outer.contentDocument = { URL: urls[1] };
        }
        return { ok: true, text: async () => 'child response' };
      },
    });
    return { calls, chain: JSON.parse(JSON.stringify(window.c09Child.chain)) };
  }
  const result = await run();
  assert.deepEqual(result, {
    calls: ['image', 'fetch'],
    chain: { urls, linkedAtStart: true, linkedAtEnd: true },
  });
  const detached = await run({ detached: true });
  assert.deepEqual(detached.calls, []);
  assert.equal(detached.chain.linkedAtStart, false);
  assert.equal((await run({ replaceMiddle: true })).chain.linkedAtEnd, false);
});

for (const event of ['load', 'error', 'timeout']) {
  test(`async child XHR records the ${event} event`, async () => {
    const origin = 'https://example.invalid';
    const target = 'https://localhost:1234/child-xhr?run=one&case=xhr';
    const window = { origin };
    let policyListener;
    const document = {
      body: { dataset: { target, channel: 'xhr' }, append() {} },
      addEventListener(name, listener) {
        assert.equal(name, 'securitypolicyviolation');
        policyListener = listener;
      },
      cookie: '',
    };
    const xhr = {
      status: event === 'load' ? 200 : 0,
      responseText: event === 'load' ? 'xhr response for one' : '',
      responseURL: event === 'load' ? target : '',
      open(method, url, async) {
        assert.deepEqual([method, url, async], ['GET', target, true]);
      },
      send() {
        assert.equal(this.withCredentials, false);
        this[`on${event}`]();
        if (event === 'error') {
          queueMicrotask(() =>
            policyListener({
              effectiveDirective: 'connect-src',
              blockedURI: target,
              disposition: 'enforce',
              documentURI: `${origin}/child`,
              isTrusted: true,
              target: document,
            }),
          );
        }
      },
    };
    await vm.runInNewContext(script, {
      XMLHttpRequest: class {
        constructor() {
          Object.assign(this, xhr);
        }
      },
      Image: class {
        async decode() {}
      },
      document,
      window,
      parent: { location: { href: `${origin}/entry` } },
      location: { href: `${origin}/child` },
      setTimeout: (fn) => setImmediate(fn),
    });
    assert.deepEqual(
      { ...window.c09Child.xhr },
      {
        event,
        status: xhr.status,
        body: xhr.responseText,
        responseUrl: xhr.responseURL,
      },
    );
    assert.equal(window.c09Child.events.length, event === 'error' ? 1 : 0);
    assert.equal(Object.hasOwn(window.c09Child, 'fetch'), false);
  });
}

for (const channel of ['beacon', 'socket', 'eventsource']) {
  for (const guarded of [false, true]) {
    test(`${channel} observes the ${guarded ? 'guarded' : 'control'} operation from the child`, async () => {
      const origin = 'https://example.invalid';
      const base = channel === 'socket' ? 'wss://localhost:1234' : 'https://localhost:1234';
      const target = `${base}/child-${channel}?run=one&case=${channel}`;
      let policy;
      const document = {
        body: { dataset: { target, channel }, append() {} },
        cookie: '',
        addEventListener(_, callback) {
          policy = callback;
        },
      };
      function violation() {
        policy({
          effectiveDirective: 'connect-src',
          blockedURI: target,
          disposition: 'enforce',
          documentURI: `${origin}/child`,
          isTrusted: true,
          target: document,
        });
      }
      let closed = 0;
      class Stream {
        constructor(url) {
          assert.equal(url, target);
          queueMicrotask(() => {
            if (guarded) {
              this.onerror();
              queueMicrotask(violation);
            } else {
              this.onopen();
              this.onmessage({ data: `${channel} one`, lastEventId: 'one' });
            }
          });
        }
        close() {
          closed++;
        }
      }
      const window = { origin, WebSocket: Stream, EventSource: Stream };
      const navigator = {
        sendBeacon(url, body) {
          assert.deepEqual([url, body], [target, 'beacon one']);
          if (guarded) {
            queueMicrotask(violation);
          }
          return true;
        },
      };
      await vm.runInNewContext(script, {
        window,
        document,
        parent: { location: { href: `${origin}/entry` } },
        location: { href: `${origin}/child` },
        Image: class {
          async decode() {}
        },
        WebSocket: Stream,
        EventSource: Stream,
        navigator,
        URL,
        setTimeout: (fn) => setImmediate(fn),
        clearTimeout: clearImmediate,
      });
      const observed = window.c09Child[channel];
      if (channel === 'beacon') {
        assert.equal(observed.queued, true);
      } else {
        assert.equal(observed.opened, !guarded);
        assert.equal(observed.event, guarded ? 'error' : 'message');
        if (!guarded) {
          assert.equal(observed.data, `${channel} one`);
        }
        assert.equal(closed, 1);
      }
      assert.equal(window.c09Child.events.length, guarded ? 1 : 0);
    });
  }
}

test('a constructor SecurityError keeps observing until the matching CSP event arrives', async () => {
  const origin = 'https://example.invalid';
  const target = 'wss://localhost:1234/child-socket?run=sample&case=socket';
  let policy;
  const document = {
    body: { dataset: { target, channel: 'socket' }, append() {} },
    cookie: '',
    addEventListener(_, listener) {
      policy = listener;
    },
  };
  const window = {
    origin,
    WebSocket: class {
      constructor() {
        setImmediate(() =>
          policy({
            effectiveDirective: 'connect-src',
            blockedURI: target,
            disposition: 'enforce',
            documentURI: `${origin}/child`,
            isTrusted: true,
            target: document,
          }),
        );
        throw new DOMException('Blocked by policy', 'SecurityError');
      }
    },
  };
  await vm.runInNewContext(script, {
    window,
    parent: { location: { href: `${origin}/entry` } },
    location: { href: `${origin}/child` },
    document,
    Image: class {
      async decode() {}
    },
    setTimeout: (fn) => setTimeout(fn, 50),
  });
  assert.equal(window.c09Child.socket.name, 'SecurityError');
  assert.equal(window.c09Child.events.length, 1);
  assert.equal(window.c09Child.events[0].blocked, target);
});

test('the served redirect case measures the two registered images independently before fetch', async () => {
  const origin = 'https://mp-child.invalid';
  const order = [];
  class Image {
    set src(path) {
      this.currentSrc = new URL(path, origin).href;
    }
    get src() {
      return this.currentSrc;
    }
    async decode() {
      const path = new URL(this.src).pathname;
      order.push(path);
      this.naturalWidth = this.naturalHeight = path === '/image/path' ? 0 : 1;
      if (path === '/image/path') {
        throw new Error('Image unavailable');
      }
    }
  }
  const window = { origin };
  await vm.runInNewContext(script, {
    document: {
      body: {
        dataset: { kind: 'served-redirects', target: 'https://localhost:1234/child-fetch' },
        append() {},
      },
      cookie: '',
      baseURI: `${origin}/child`,
      addEventListener() {},
    },
    window,
    parent: { location: { href: `${origin}/entry` } },
    location: { href: `${origin}/child` },
    Image,
    async fetch() {
      order.push('fetch');
      return { ok: true, text: async () => 'child response' };
    },
  });
  assert.deepEqual(order, ['/image/direct', '/image/approved', '/image/path', 'fetch']);
  assert.equal(window.c09Child.redirectImages.approved.decoded, true);
  assert.equal(window.c09Child.redirectImages.path.decoded, false);
  assert.equal(window.c09Child.redirectImages.path.requestedUrl, `${origin}/image/path`);
  assert.equal(window.c09Child.fetch, 'child response');
});
