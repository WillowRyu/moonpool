// Moonpool iOS host adapter (T37). Swift evaluates this file first in each
// private Portal JSContext, then the shared host bundle. Only these two
// packaged, hash-checked files run here: never guest or remote code.
(() => {
  const root = globalThis;

  // I04: what the context provides before this adapter changes anything. The
  // names match T36 A04 so the two platform records line up.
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

  // Capture the check before any other script can replace it.
  const isWellFormed = String.prototype.isWellFormed;
  const wellFormedText = typeof isWellFormed === 'function';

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

  let phase = 'loaded';
  /** What the kernel is told about the host. Every endpoint reads this one object. */
  let config = null;
  /** The names of the providers that Swift has. */
  let providers = null;
  /** An endpoint that is never active, for what the kernel has to check without a document. */
  let idle = null;
  // The Swift blocks that receive host text, provider calls and requests to close, the
  // last only if the host closes its Portal when the mini app asks. Only this closure holds them.
  let sink = null;
  let ask = null;
  let dismiss = null;
  /** The admitted guest document: its generation, its own kernel endpoint and its unanswered calls. */
  let current = null;
  /** Provider calls made so far. A call's number is its id and is never used again. */
  let calls = 0;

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
   * unanswered calls go with it: what Swift has begun goes on, unheard.
   */
  function endDocument() {
    const ending = current;
    current = null;
    ending?.endpoint?.close();
    return 'ended';
  }

  function retire() {
    phase = 'retired';
    sink = null;
    ask = null;
    dismiss = null;
    config = null;
    idle = null;
    endDocument();
  }

  /**
   * Swift strings cannot hold an unpaired surrogate, so a text that is not
   * well-formed would change on its way out. Send no text, tell Swift with an
   * empty one, and retire. JSON host text escapes such units, so the shared
   * kernel never takes this path.
   */
  function send(documentGeneration, text) {
    const target = sink;
    if (typeof text === 'string' && isWellFormed.call(text)) {
      target(documentGeneration, text);
      return;
    }
    retire();
    target(documentGeneration, undefined);
  }

  /**
   * I06: no document, and so no guest authority, exists before one is admitted.
   * Swift passes its blocks here; host text, provider calls and requests to close
   * leave only through them.
   * IP02: a manifest that breaks SPEC §7 is not an error of the host, so it has a
   * result of its own. It ends the runtime all the same.
   */
  function configure(text, providersText, nativeSink, nativeAsk, nativeDismiss) {
    if (phase === 'retired') {
      throw new Error('runtime is retired');
    }
    if (phase !== 'loaded') {
      throw new Error('runtime is already configured');
    }
    try {
      if (typeof nativeSink !== 'function' || typeof nativeAsk !== 'function') {
        throw new TypeError('configure requires two native functions');
      }
      config = root.MoonpoolNativeHost.parseNativeHostConfig(text);
      providers = JSON.parse(providersText);
      // I07: a configuration that the kernel cannot use fails here, before the
      // host loads any guest.
      idle = createEndpoint({ documentGeneration: '1', isActive: () => false, sendText() {} });
      sink = nativeSink;
      ask = nativeAsk;
      dismiss = nativeDismiss ?? null;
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

  /** I13: ends the previous document, then starts the next one uninitialized. */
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
    const callNative = (method, args) =>
      new Promise((resolve, reject) => {
        calls += 1;
        const call = String(calls);
        ask(documentGeneration, call, method, args);
        admitted.calls.set(call, { resolve, reject });
      });
    /** SPEC §6.2: the kernel has sent its answer, and Swift takes both in this order. */
    const requestClose = async (reason) => dismiss(documentGeneration, reason);
    try {
      admitted.endpoint = createEndpoint(
        {
          documentGeneration,
          isActive,
          sendText(text) {
            if (isActive()) {
              admitted.texts += 1;
              send(documentGeneration, text);
            }
          },
        },
        callNative,
        dismiss === null ? undefined : requestClose,
      );
    } catch (error) {
      retire();
      throw error;
    }
    return 'admitted';
  }

  function receive(documentGeneration, text) {
    const refused = refusal(documentGeneration);
    if (refused === null) {
      current.endpoint.receiveVerifiedText(text);
    }
    return refused ?? 'delivered';
  }

  /**
   * Swift's one answer to a provider call: its text, or none if the provider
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
    if (refused === null && current.heard !== 'paused') {
      await tell(current, 'paused');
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
    await (current?.endpoint ?? idle).notifyEnvironmentChanged(changes);
    config.environment = { ...config.environment, ...changes };
    return 'notified';
  }

  function state() {
    return JSON.stringify({
      phase,
      document: current?.documentGeneration ?? null,
      sink: sink !== null,
      diagnostics,
    });
  }

  /** I05: run once after the host bundle, before configuration. */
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
      wellFormedText,
      primitivesBeforeAdapter,
      microtask: { order, capturedDiagnostics: diagnostics - before },
    });
  }

  Object.defineProperty(root, '__moonpoolIosHost', {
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
