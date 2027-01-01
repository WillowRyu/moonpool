// T40 test script. WebView runs it before the guest adapter, at the start of
// every document at the app's origin. It keeps the channel object the adapter
// takes off the page, records every host text and gives the driver a few helpers.
(() => {
  // Otherwise the function that hears of host texts would show the channel to page code that it calls (G03).
  // biome-ignore lint/suspicious/noRedundantUseStrict: WebView runs this file as a script and not as a module.
  'use strict';
  // `document.open` keeps the window and runs the start scripts again.
  if (window.__t40 !== undefined) {
    return;
  }
  const raw = window.__moonpoolAndroidGuest;
  const log = [];
  raw?.addEventListener('message', ({ data }) => {
    // The library's own word to its script in the page is no host text.
    if (data !== 'moonpool:texts-taken') {
      log.push(data);
    }
  });
  const outcomes = {};
  let persisted = null;
  addEventListener('pageshow', (event) => {
    persisted = event.persisted;
  });

  window.__t40 = {
    id: crypto.randomUUID(),
    raw,
    log,
    outcomes,
    /** Runs one async function and keeps its outcome until the driver reads it. */
    start(name, action) {
      action().then(
        (value) => {
          outcomes[name] = { value };
        },
        (error) => {
          outcomes[name] = { error: { name: error.name, code: error.code ?? null } };
        },
      );
    },
    describe: () => ({
      url: location.href,
      origin: self.origin,
      channel: typeof raw,
      api: typeof window.moonpool,
      persisted,
    }),
    /** G05: every UTF-16 code unit in order, each one alone, 4 MiB of text, and 1,000 short messages. */
    samples() {
      const units = Array.from({ length: 0x10000 }, (_, unit) => String.fromCharCode(unit));
      const messages = Array.from({ length: 1000 }, (_, index) => `message ${index}`);
      return [units.join(''), units.join('x'), '0123456789abcdef'.repeat(1 << 18), ...messages];
    },
    /** SHA-256 over the UTF-16LE code units, so nothing is replaced before hashing. */
    async digest(text) {
      const units = Uint16Array.from({ length: text.length }, (_, index) => text.charCodeAt(index));
      const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', units));
      return Array.from(hash, (byte) => byte.toString(16).padStart(2, '0')).join('');
    },
  };
})();
