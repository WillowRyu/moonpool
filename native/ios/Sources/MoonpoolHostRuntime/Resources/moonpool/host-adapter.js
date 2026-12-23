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
  /** An endpoint that is never active, for what the kernel has to check without a document. */
  let idle = null;
  // The Swift block that receives host text. Only this closure holds it.
  let sink = null;
  /** The admitted guest document: its generation and its own kernel endpoint. */
  let current = null;

  const createEndpoint = (binding) =>
    root.MoonpoolNativeHost.createNativeHostEndpoint(config, binding);

  /** SPEC §5.2: the generation ends before its endpoint is cleaned up. */
  function endDocument() {
    const ending = current;
    current = null;
    ending?.endpoint?.close();
    return 'ended';
  }

  function retire() {
    phase = 'retired';
    sink = null;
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
   * Swift passes the sink block here; host text leaves only through it.
   */
  function configure(text, nativeSink) {
    if (phase === 'retired') {
      throw new Error('runtime is retired');
    }
    if (phase !== 'loaded') {
      throw new Error('runtime is already configured');
    }
    try {
      if (typeof nativeSink !== 'function') {
        throw new TypeError('configure requires a native sink function');
      }
      config = JSON.parse(text);
      // I07: a configuration that the kernel refuses fails here, before the host
      // loads any guest. The kernel does not parse the manifest yet (T43).
      idle = createEndpoint({ documentGeneration: '1', isActive: () => false, sendText() {} });
      sink = nativeSink;
      phase = 'configured';
    } catch (error) {
      // A configuration failure is terminal for this runtime.
      retire();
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
    const admitted = { documentGeneration, endpoint: null };
    const isActive = () => current === admitted;
    current = admitted;
    try {
      admitted.endpoint = createEndpoint({
        documentGeneration,
        isActive,
        sendText(text) {
          if (isActive()) {
            send(documentGeneration, text);
          }
        },
      });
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

  /** SPEC §6.4: the kernel sends nothing until the document is initialized. */
  async function notifyLifecycle(documentGeneration, state) {
    const refused = refusal(documentGeneration);
    if (refused === null) {
      await current.endpoint.notifyLifecycle(state);
    }
    return refused ?? 'notified';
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
      notifyLifecycle,
      notifyEnvironment,
      retire,
      state,
      loadCheck,
    }),
  });
})();
