// Moonpool Android host adapter (T36). Kotlin evaluates this file first in each
// private Portal isolate, then the shared host bundle. Only these two packaged,
// hash-checked files run here: never guest or remote code.
(() => {
  const root = globalThis;

  // A04: what the isolate provides before this adapter changes anything.
  const primitivesBeforeAdapter = {};
  for (const name of [
    'queueMicrotask',
    'setTimeout',
    'clearTimeout',
    'console',
    'TextEncoder',
    'structuredClone',
    'window',
    'document',
    'android',
  ]) {
    primitivesBeforeAdapter[name] = typeof root[name];
  }

  // Capture the engine's port lookup before any other script can change it.
  const engine = root.android;
  const getNamedPort =
    typeof engine?.getNamedPort === 'function' ? engine.getNamedPort.bind(engine) : null;

  // The host kernel reports provider failures by throwing from queueMicrotask.
  // Count them on the host only. A message could contain private provider data,
  // so it is never kept or sent anywhere.
  let diagnostics = 0;
  const capture = () => {
    diagnostics += 1;
  };
  Object.defineProperty(root, 'queueMicrotask', {
    value(callback) {
      if (typeof callback !== 'function') {
        throw new TypeError('queueMicrotask requires a function');
      }
      // The block body discards the callback's result, as the standard does.
      Promise.resolve()
        .then(() => {
          callback();
        })
        .catch(capture);
    },
  });

  /**
   * Whether [text] has at most [limit] bytes in UTF-8, in which the port carries it.
   * Half of a pair counts two: JSON.stringify leaves whole pairs only, four bytes each.
   */
  function fits(text, limit) {
    if (text.length * 3 <= limit) {
      return true;
    }
    let bytes = text.length;
    for (let index = 0; index < text.length && bytes <= limit; index += 1) {
      const unit = text.charCodeAt(index);
      if (unit >= 0x80) {
        bytes += unit < 0x800 || (unit >= 0xd800 && unit < 0xe000) ? 1 : 2;
      }
    }
    return bytes <= limit;
  }

  let phase = 'loaded';
  /** What the kernel is told about the host. Every endpoint reads this one object. */
  let config = null;
  /** The names of the providers that Kotlin has. */
  let providers = null;
  /** Whether the host closes its Portal when the mini app asks. */
  let closes = false;
  /** An endpoint that is never active, for what the kernel has to check without a document. */
  let idle = null;
  let port = null;
  /** The size of the longest text that the app accepts from the port, in bytes. */
  let longest = 0;
  /** The admitted guest document: its generation, its own kernel endpoint and its unanswered calls. */
  let current = null;
  /** Provider calls made so far. A call's number is its id and is never used again. */
  let calls = 0;
  /**
   * SPEC §4.8.1: what a host text of the kernel answers now, because Kotlin has to keep count of them. That is a
   * guest text for which it needs no provider, `{ own: true }`, or a provider call by its id, or nothing. The
   * engine finishes the microtasks of an evaluation before it begins the next one. So what an evaluation says here
   * holds for every text that it leads to.
   */
  let answering = {};

  /** From so many units on a text goes through the port by itself. */
  const LONG_TEXT = 16_384;
  /** The size of the pieces in which such a text of a provider call comes. */
  const PIECE = 131_072;

  /**
   * P04, N09: host text, provider calls and requests to close take this one port, so
   * Kotlin sees them in the kernel's order: the answer to `portal.close` comes first.
   * [text] is the part of a message that can be long. Written as JSON once more it would
   * need its memory in the app several times, so a long one comes after its message, as
   * it is. Port strings must be valid Unicode. JSON.stringify escapes each half of a pair
   * and leaves other letters as they are.
   * The app has each message in its memory twice, as bytes and as a string. It keeps what
   * a provider call brings elsewhere, so that comes in pieces. A host text goes on to the
   * page as one string, and comes as one.
   * P08: on a longer text the app would throw back into the sandbox, and that ends
   * the runtimes of all Portals. So it is not sent, and the kernel fails the one
   * request it belongs to.
   */
  function post(message, text) {
    const follows = text?.length >= LONG_TEXT && text.isWellFormed();
    const first = JSON.stringify(
      follows ? { ...message, follows: text.length } : { ...message, text },
    );
    if (!fits(first, longest) || (follows && !fits(text, longest))) {
      throw new RangeError('the text is too long for the port');
    }
    port.postMessage(first);
    const size = message.method === undefined ? text?.length : PIECE;
    for (let start = 0; follows && start < text.length; ) {
      let end = start + size;
      // The two halves of a pair stay together.
      const next = text.charCodeAt(end);
      if (next >= 0xdc00 && next < 0xe000) {
        end += 1;
      }
      port.postMessage(text.slice(start, end));
      start = end;
    }
  }

  /**
   * The environment changes while an endpoint lives, so it is read at each handshake.
   * Without `requestClose` the kernel answers `portal.close` with -32001 (SPEC §6.2).
   */
  const createEndpoint = (binding, callNative, requestClose) =>
    root.MoonpoolNativeHost.createNativeHostEndpoint(
      {
        ...config,
        get environment() {
          return config.environment;
        },
        capabilities: root.MoonpoolNativeHost.createNativeProviders(providers, callNative),
      },
      binding,
      requestClose,
    );

  /**
   * SPEC §5.2: the generation ends before its endpoint is cleaned up. Its
   * unanswered calls go with it: what Kotlin has begun goes on, unheard.
   */
  function endDocument() {
    const ending = current;
    current = null;
    ending?.endpoint?.close();
    return 'ended';
  }

  function retire() {
    phase = 'retired';
    port = null;
    config = null;
    idle = null;
    endDocument();
  }

  /**
   * A06: no document, and so no guest authority, exists before one is admitted.
   * Kotlin creates the named channel first; host text leaves only through it.
   * P02: a manifest that breaks SPEC §7 is not an error of the host, so it has a
   * result of its own. It ends the runtime all the same.
   */
  async function configure(text, portName, providersText, longestText, closesText) {
    if (phase === 'retired') {
      throw new Error('runtime is retired');
    }
    if (phase !== 'loaded') {
      throw new Error('runtime is already configured');
    }
    phase = 'configuring';
    try {
      if (getNamedPort === null) {
        throw new Error('the engine has no named message ports');
      }
      config = root.MoonpoolNativeHost.parseNativeHostConfig(text);
      providers = JSON.parse(providersText);
      longest = Number(longestText);
      closes = closesText === 'true';
      // A07: a configuration the kernel cannot use fails here, before the host
      // loads any guest.
      idle = createEndpoint({ documentGeneration: '1', isActive: () => false, sendText() {} });
      const found = await getNamedPort(portName);
      if (phase !== 'configuring') {
        throw new Error('runtime is retired');
      }
      port = found;
      phase = 'configured';
    } catch (error) {
      // A configuration failure is terminal for this runtime.
      retire();
      if (error?.name === 'ManifestError') {
        return 'invalid manifest';
      }
      throw error;
    }
    return 'configured';
  }

  /** Why a call for this generation has no effect, or null if it is the current document's. */
  function refusal(documentGeneration) {
    if (phase !== 'configured') {
      return phase === 'retired' ? 'retired' : 'refused';
    }
    return current?.documentGeneration === documentGeneration ? null : 'stale';
  }

  /** A13: ends the previous document, then starts the next one uninitialized. */
  function admitDocument(documentGeneration) {
    if (phase !== 'configured') {
      return refusal(documentGeneration);
    }
    endDocument();
    const admitted = {
      documentGeneration,
      endpoint: null,
      calls: new Map(),
      texts: 0,
      heard: null,
    };
    const isActive = () => current === admitted;
    current = admitted;
    const callNative = (method, args) => {
      calls += 1;
      const call = String(calls);
      // Only the last argument can be long: a stored value, the body of a request or parameters without one.
      // If this throws, the kernel answers before it returns, and so before `done`.
      post({ documentGeneration, call, method, arguments: args.slice(0, -1) }, args.at(-1));
      return new Promise((resolve, reject) => {
        admitted.calls.set(call, { resolve, reject });
      });
    };
    /**
     * SPEC §6.2: the kernel has answered. Without a reason JSON leaves it out. A request
     * whose reason is too long for the port (P08) is lost.
     */
    const requestClose = async (reason) => post({ documentGeneration, close: true }, reason);
    try {
      admitted.endpoint = createEndpoint(
        {
          documentGeneration,
          isActive,
          sendText(text) {
            if (isActive()) {
              admitted.texts += 1;
              post({ documentGeneration, ...answering }, text);
            }
          },
        },
        callNative,
        closes ? requestClose : undefined,
      );
    } catch (error) {
      retire();
      throw error;
    }
    return 'admitted';
  }

  /**
   * The port tells Kotlin that an evaluation is done, after everything else that it has led to: a provider call, host
   * texts and a request to close. Its result reaches Kotlin another way, which can be faster.
   */
  const done = (documentGeneration) => post({ documentGeneration, done: true });

  function receive(documentGeneration, text) {
    const refused = refusal(documentGeneration);
    if (refused === null) {
      answering = { own: true };
      current.endpoint.receiveVerifiedText(text);
      done(documentGeneration);
    }
    return refused ?? 'delivered';
  }

  /**
   * Kotlin's one answer to a provider call: its text, or none if the provider
   * failed. An HTTP response has its body beside that (SPEC §6.5). The kernel
   * replies to the guest from here on (SPEC §6.3).
   */
  function answerCall(documentGeneration, call, text, bodyText) {
    const refused = refusal(documentGeneration);
    if (refused !== null) {
      return refused;
    }
    const pending = current.calls.get(call);
    if (pending === undefined) {
      return 'unknown';
    }
    current.calls.delete(call);
    answering = { call };
    if (text === undefined) {
      pending.reject(new Error('the native provider failed'));
    } else {
      pending.resolve(bodyText === undefined ? text : { text, bodyText });
    }
    return 'answered';
  }

  /** SPEC §6.4: the kernel sends nothing until the document is initialized, and then it has not heard it. */
  async function tell(document, state) {
    const before = document.texts;
    answering = {};
    await document.endpoint.notifyLifecycle(state);
    if (document.texts > before) {
      document.heard = state;
    }
  }

  async function notifyLifecycle(documentGeneration, state) {
    const refused = refusal(documentGeneration);
    if (refused === null) {
      await tell(current, state);
    }
    return refused ?? 'notified';
  }

  /** SPEC §4.9: a hidden Portal is going to end, so its document has to know that it is hidden. */
  async function tellHidden(documentGeneration) {
    const refused = refusal(documentGeneration);
    if (refused === null) {
      if (current.heard !== 'paused') {
        await tell(current, 'paused');
      }
      done(documentGeneration);
    }
    return refused ?? 'told';
  }

  /**
   * SPEC §6.4: the environment is the Portal's, not a document's. The current
   * document hears of the change, and every later handshake answers it.
   */
  async function notifyEnvironment(changesText) {
    if (phase !== 'configured') {
      return refusal();
    }
    const changes = JSON.parse(changesText);
    answering = {};
    await (current?.endpoint ?? idle).notifyEnvironmentChanged(changes);
    config.environment = { ...config.environment, ...changes };
    return 'notified';
  }

  function state() {
    return JSON.stringify({
      phase,
      document: current?.documentGeneration ?? null,
      port: port !== null,
      diagnostics,
    });
  }

  /** A05: run once after the host bundle, before configuration. */
  async function loadCheck() {
    if (phase !== 'loaded') {
      throw new Error('load check runs before configuration');
    }
    const order = [];
    const before = diagnostics;
    root.queueMicrotask(() => order.push(1));
    root.queueMicrotask(() => {
      throw new Error('load check');
    });
    root.queueMicrotask(() => order.push(2));
    await new Promise((resolve) => root.queueMicrotask(resolve));
    await Promise.resolve();
    order.push(3);
    const host = root.MoonpoolNativeHost;
    return JSON.stringify({
      protocolVersion: host?.NATIVE_PROTOCOL_VERSION ?? null,
      endpointFactory: typeof host?.createNativeHostEndpoint,
      namedPorts: getNamedPort !== null,
      primitivesBeforeAdapter,
      microtask: { order, capturedDiagnostics: diagnostics - before },
    });
  }

  Object.defineProperty(root, '__moonpoolAndroidHost', {
    value: Object.freeze({
      configure,
      admitDocument,
      endDocument,
      receive,
      answerCall,
      notifyLifecycle,
      tellHidden,
      notifyEnvironment,
      retire,
      state,
      loadCheck,
    }),
  });
})();
