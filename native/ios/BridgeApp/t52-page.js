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
    connections,
    ask,
    ways: Object.keys(CONNECTIONS),
    features: Object.keys(DEVICE),
  };
})();
