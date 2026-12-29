// Names for the members of one object. JavaScriptCore has no secret in its hashes, so the `chosen` names of T52
// (native/ios/BridgeApp/t52-page.js) all have the same one there. V8 has a secret, except for numbers.

window.names = (() => {
  const BLIND = '\ud4a3\ud433\ua62e\u4b33';
  const FOUR = '\u4e01'.repeat(4);
  const four = (index) =>
    String.fromCharCode(0x4e00 + (index & 4095), 0x4e00 + (index >> 12), 0x4e00, 0x4e00);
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
    throw new Error('no such name');
  };
  const NAMES = {
    ordinary: (index) => FOUR + four(index) + FOUR + FOUR,
    numbers: (index) => String((index + 1) * 2 ** 16),
    'chosen for iOS 26': back,
    'chosen for iOS 27': (index) => BLIND + four(index) + FOUR + FOUR,
  };
  return (kind, count) => Array.from({ length: count }, (_, index) => NAMES[kind](index));
})();
