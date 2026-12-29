// T41 test script. WebKit runs it before the guest adapter, at the start of
// every main document. The adapter keeps its messages and their answers to
// itself, so this script records both. It also gives the driver a few helpers,
// and brings an element of its own to the relay, as any page can.
(() => {
  // `document.open` keeps the window, and WebKit then runs the start scripts in it again.
  if (window.__t41 !== undefined) {
    return;
  }
  const STARTED = 'moonpool:document-started';
  /** One entry for each time the host admitted this document: its answer, and every host text since. */
  const sessions = [];
  /** What the adapter was refused: a start, a request for host text, or a text. WebKit itself
   * gives a request no value if the host has removed the handler meanwhile. */
  const refused = [];
  const outcomes = {};
  // `about:blank` is no secure context, so it has no `randomUUID`.
  const id = Math.random();
  let shows = 0;
  let persisted = null;
  /** The adapter's start texts that have no answer yet. */
  let starting = 0;
  addEventListener('pageshow', (event) => {
    shows += 1;
    persisted = event.persisted;
  });

  const ofBody = (body) => sessions.find(({ key }) => body.startsWith(key));

  /** Follows one message of the adapter. `settle` takes the answer before the adapter itself does. */
  function follow(body) {
    const session = ofBody(body);
    const kind = body === STARTED ? 'start' : session?.key === body ? 'request' : 'text';
    starting += kind === 'start' ? 1 : 0;
    return function settle(value, refusal) {
      starting -= kind === 'start' ? 1 : 0;
      if (refusal !== undefined) {
        // The host has one word for every refusal. WebKit refuses with words of its own.
        refused.push(refusal === 'Error: closed' ? kind : `${kind}: ${refusal}`);
      } else if (kind === 'start') {
        sessions.push({ answer: value, generation: value[0], key: value[1], log: [] });
      } else if (kind === 'request' && value === undefined) {
        refused.push('request without a handler');
      } else if (kind === 'request') {
        session.log.push(...value);
      }
    };
  }

  /** The element that the adapter has brought to the library's relay, and this script's own. */
  let watched = null;
  let own = null;
  addEventListener(
    'moonpool:line',
    ({ relatedTarget: line }) => {
      if (line === own || line === watched) {
        return;
      }
      watched = line;
      const settles = new Map();
      const watch = (type, take) => line.addEventListener(type, take, { capture: true });
      watch('moonpool:post', ({ detail, data }) => settles.set(detail, follow(data)));
      watch('moonpool:answer', ({ detail: [number, ...outcome] }) => {
        settles.get(number)(...outcome);
        settles.delete(number);
      });
    },
    { capture: true },
  );

  const asked = new Map();
  let messages = 0;
  /** Posts one message past the recording. */
  function raw(body) {
    if (own === null) {
      own = document.createElement('i');
      own.addEventListener('moonpool:answer', ({ detail: [number, value, refusal] }) => {
        const { resolve, reject } = asked.get(number);
        asked.delete(number);
        if (refusal === undefined) {
          resolve(value);
        } else {
          reject(refusal);
        }
      });
      dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: own }));
    }
    messages += 1;
    return new Promise((resolve, reject) => {
      asked.set(messages, { resolve, reject });
      own.dispatchEvent(
        typeof body === 'string'
          ? new InputEvent('moonpool:post', { detail: messages, data: body })
          : new CustomEvent('moonpool:post', { detail: [messages, body] }),
      );
    });
  }

  window.__t41 = {
    sessions,
    refused,
    outcomes,
    raw,
    /** Another value for each document, and for each time that the page cache gives one back.
     * None before the adapter knows whether the host has admitted it. */
    get shown() {
      return shows > 0 && starting === 0 ? `${id} ${shows}` : null;
    },
    /** How one message ends: with the host's value, or with the text of its refusal. */
    attempt: (body) =>
      raw(body).then(
        (value) => ({ value: value === undefined ? 'undefined' : value }),
        (error) => ({ refused: String(error) }),
      ),
    /** Sends a text as the admitted document would. */
    send: (text) => raw(sessions.at(-1).key + text),
    /** Posts `bodies` again and again until the end, where a page often saves its state for a while. */
    insist(bodies) {
      const say = () => {
        for (const body of bodies) {
          raw(body).catch(() => {});
        }
      };
      const busy = () => {
        const begin = performance.now();
        // 40 times, one every 2 ms.
        for (let turn = 0; turn < 40; ) {
          if (performance.now() - begin >= turn * 2) {
            say();
            turn += 1;
          }
        }
      };
      addEventListener('pagehide', busy);
      document.addEventListener('visibilitychange', busy);
      setInterval(say);
    },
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
      handler: typeof window.webkit?.messageHandlers?.moonpool,
      api: typeof window.moonpool,
      persisted,
    }),
    /** IG05: every UTF-16 code unit in order, each one alone, 4 MiB of text, and 1,000 short messages. */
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
