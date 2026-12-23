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
   * JSON text with every non-ASCII UTF-16 code unit escaped. Port strings must
   * be valid Unicode, so the host text travels as an escaped JSON string value.
   */
  function ascii(value) {
    const text = JSON.stringify(value);
    let output = '';
    for (let index = 0; index < text.length; index += 1) {
      const unit = text.charCodeAt(index);
      output += unit < 0x7f ? text[index] : `\\u${unit.toString(16).padStart(4, '0')}`;
    }
    return output;
  }

  let phase = 'loaded';
  /** What the kernel is told about the host. Every endpoint reads this one object. */
  let config = null;
  /** An endpoint that is never active, for what the kernel has to check without a document. */
  let idle = null;
  let port = null;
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
    port = null;
    config = null;
    idle = null;
    endDocument();
  }

  /**
   * A06: no document, and so no guest authority, exists before one is admitted.
   * Kotlin creates the named channel first; host text leaves only through it.
   */
  async function configure(text, portName) {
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
      config = JSON.parse(text);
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
    const admitted = { documentGeneration, endpoint: null };
    const isActive = () => current === admitted;
    current = admitted;
    try {
      admitted.endpoint = createEndpoint({
        documentGeneration,
        isActive,
        sendText(text) {
          if (isActive()) {
            port.postMessage(ascii({ documentGeneration, text }));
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
    return ascii({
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
    return ascii({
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
      notifyLifecycle,
      notifyEnvironment,
      retire,
      state,
      loadCheck,
    }),
  });
})();
