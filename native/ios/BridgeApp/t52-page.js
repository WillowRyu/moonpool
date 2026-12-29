// T52: what a hostile mini app can try on iOS only. `t51-page.js` has what both platforms have.
window.__t52 = (() => {
  /** Whatever takes longer than this counts as never answered. */
  const PATIENCE = 4000;
  const within = (promise) =>
    Promise.race([
      promise,
      new Promise((resolve) => {
        setTimeout(() => resolve('nothing'), PATIENCE);
      }),
    ]);

  /**
   * Members of one object. The hash of JavaScriptCore has no secret: after these four units it takes no notice of the
   * next four, so all of the `chosen` names have the same one.
   */
  const BLIND = '\ud4a3\ud433\ua62e\u4b33';
  const FOUR = '\u4e01'.repeat(4);
  const four = (index) =>
    String.fromCharCode(0x4e00 + (index & 4095), 0x4e00 + (index >> 12), 0x4e00, 0x4e00);
  /** The same for the hash of iOS 26 and earlier: any two units, and then the two that lead back to one state. */
  const step = (state, a, b) => {
    const sum = (state + a) >>> 0;
    const mixed = ((sum << 16) ^ (b << 11) ^ sum) >>> 0;
    return (mixed + (mixed >>> 11)) >>> 0;
  };
  const GOAL = 0x4e004e00;
  const back = (index) => {
    const pair = [0x4e00 + (index & 4095), 0x4e00 + (index >> 12)];
    const state = step(0x9e3779b9, ...pair);
    for (let high = 0; high < 32; high += 1) {
      const a = ((GOAL - state) & 0x7ff) | (high << 11);
      const sum = (state + a) >>> 0;
      if (((sum >>> 11) & 31) === (sum ^ GOAL) >>> 27) {
        return String.fromCharCode(...pair, a, ((GOAL ^ sum ^ (sum << 16)) >>> 11) & 0xffff);
      }
    }
    return 'none';
  };
  const NAMES = {
    numbers: [65000, (index) => (index + 1) * 2 ** 16],
    'chosen for iOS 26': [16000, back],
    ordinary: [16000, (index) => FOUR + four(index) + FOUR + FOUR],
    'chosen for iOS 27': [16000, (index) => BLIND + four(index) + FOUR + FOUR],
  };
  const names = (kind) => {
    const [length, name] = NAMES[kind];
    return Object.fromEntries(Array.from({ length }, (_, index) => [name(index), 0]));
  };

  const CONNECTIONS = {
    // Another process than that of the page can load it.
    'iOS video': (at) =>
      new Promise((resolve) => {
        const video = Object.assign(document.createElement('video'), {
          muted: true,
          preload: 'auto',
        });
        video.onerror = () => resolve('error');
        document.body.append(video);
        video.src = `https://${at}/x.mp4`;
        video.load();
      }),
    'iOS font': (at) => new FontFace('x', `url(https://${at}/)`).load(),
  };
  async function connections(places) {
    const seen = Object.entries(places).map(async ([way, at]) => [
      way,
      await within(
        CONNECTIONS[way](at).then(
          (value) => String(value ?? 'started'),
          (error) => error.name,
        ),
      ),
    ]);
    return Object.fromEntries(await Promise.all(seen));
  }

  /** What WebKit gave this page while it looked for another script world, and which handlers that led to. */
  const seen = { looked: {}, reached: {} };
  /** Whatever comes from another world has a constructor of that world, which makes functions there. */
  const look = (what, value) => {
    seen.looked[what] = (seen.looked[what] ?? 0) + 1;
    if (value === null || !['object', 'function'].includes(typeof value)) {
      return;
    }
    const theirs = value.constructor.constructor('return globalThis')();
    if (theirs !== window) {
      const handlers = theirs.webkit?.messageHandlers;
      seen.reached[what] = ['moonpool', 'shown', 'tapped'].filter((name) => handlers?.[name]);
    }
  };
  /** A value that runs code of this page when it is read. Another script world reads a copy, made at that moment. */
  const trap = (where) =>
    Object.defineProperty([1, 'no key'], 0, {
      enumerable: true,
      get: function read() {
        look(`caller of a getter in ${where}`, read.caller);
        return 1;
      },
    });
  /** The same for scripts of a test in the library's world, which read what they should not. */
  const trapped = () => {
    for (const kind of ['careless', 'strict']) {
      dispatchEvent(new CustomEvent(`moonpool:${kind}`, { detail: trap(`a ${kind} script`) }));
    }
  };

  /** Tries to make the library's script fail, or show what called this page. It never sends such a value. */
  async function worlds(key) {
    addEventListener('unhandledrejection', ({ reason, promise }) => {
      look('reason of a rejection', reason);
      look('rejected promise', promise);
    });
    addEventListener('error', ({ error }) => look('error', error));
    const bring = (line) => dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
    const dispatch = (line, event) => EventTarget.prototype.dispatchEvent.call(line, event);
    const send = (line, detail, data) =>
      dispatch(line, new InputEvent('moonpool:post', { detail, data }));

    // An element whose methods are other elements. The host refuses the first text and takes the second.
    for (const name of ['dispatchEvent', 'addEventListener']) {
      const form = document.createElement('form');
      form.append(Object.assign(document.createElement('input'), { name }));
      bring(form);
      send(form, 1, 'no key');
      send(form, 2, `${key}{}`);
    }
    for (const line of [null, window, document, new EventTarget()]) {
      bring(line);
      send(line ?? window, 1, 'no key');
    }

    // Only a function that is not strict can ask who called it.
    const line = document.createElement('i');
    for (const type of ['moonpool:connected', 'moonpool:answer']) {
      line.addEventListener(type, function listener(event) {
        look(type, event);
        look(`detail of ${type}`, event.detail ?? null);
        look(`caller of ${type}`, listener.caller);
      });
    }
    bring(line);
    dispatchEvent(new CustomEvent('moonpool:line', { detail: trap('a line') }));
    for (const detail of [
      trap('a detail'),
      null,
      1,
      [],
      [1],
      [1, 'no key'],
      [() => {}, 'no key'],
    ]) {
      dispatch(line, new CustomEvent('moonpool:post', { detail }));
    }
    dispatch(line, new MessageEvent('moonpool:post', { data: trap('data') }));
    dispatch(line, new InputEvent('moonpool:post'));
    send(line, 1, 'no key');

    // Where the stack ends, any call of the library's script can fail. Each step back leaves a little more room for
    // it, and each padding begins somewhere else.
    const quiet = document.createElement('i');
    bring(quiet);
    let fine = 0;
    const dive = () => {
      try {
        dive();
      } catch {}
      if (fine < 5) {
        const failed = seen.looked.error;
        try {
          send(quiet, 1, 'no key');
          fine = seen.looked.error === failed ? fine + 1 : 0;
        } catch {}
      }
    };
    const padded = (..._padding) => dive();
    for (let size = 0; size < 64; size += 1) {
      fine = 0;
      padded(...Array(size));
      seen.dives = size + 1;
    }
    await new Promise((resolve) => {
      setTimeout(resolve, 500);
    });
  }

  const DEVICE = {
    printing: async () => typeof print(),
    'a dialog': async () => String(confirm('x')),
    'full screen': () => document.documentElement.requestFullscreen(),
    'Apple Pay': async () => ApplePaySession.canMakePayments(),
    // Such a link shows a model of another place, and the system itself loads it.
    'links to models': async () => document.createElement('a').relList.supports('ar'),
    'lasting storage': () => navigator.storage.persist(),
    'choosing a file': () => {
      const input = Object.assign(document.createElement('input'), { type: 'file' });
      document.body.append(input);
      input.click();
      return new Promise((resolve) => {
        input.oncancel = () => resolve('cancelled');
      });
    },
    'motion, asked for': () => DeviceMotionEvent.requestPermission(),
  };
  const ask = (name) =>
    within(
      (async () => DEVICE[name]())().then(
        (value) => (typeof value === 'object' && value !== null ? value.constructor.name : value),
        (error) => error.name,
      ),
    );

  return {
    names,
    worlds,
    trapped,
    seen,
    connections,
    ask,
    ways: Object.keys(CONNECTIONS),
    features: Object.keys(DEVICE),
  };
})();
