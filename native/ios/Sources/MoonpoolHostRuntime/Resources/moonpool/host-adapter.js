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
  let endpoint = null;
  // The Swift block that receives host text. Only this closure holds it.
  let sink = null;

  function retire() {
    if (phase === 'retired') {
      return;
    }
    phase = 'retired';
    sink = null;
    const closing = endpoint;
    endpoint = null;
    if (closing !== null) {
      closing.close();
    }
  }

  /**
   * Swift strings cannot hold an unpaired surrogate, so a text that is not
   * well-formed would change on its way out. Send no text, tell Swift with an
   * empty call, and retire. JSON host text escapes such units, so the shared
   * kernel never takes this path.
   */
  function send(text) {
    if (phase !== 'configured') {
      return;
    }
    const target = sink;
    if (typeof text === 'string' && isWellFormed.call(text)) {
      target(text);
      return;
    }
    retire();
    target(undefined);
  }

  /**
   * I06: no endpoint, and so no guest authority, exists before this returns.
   * Swift passes the sink block here; host text leaves only through it.
   */
  function configure(configText, documentGeneration, nativeSink) {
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
      const config = JSON.parse(configText);
      sink = nativeSink;
      phase = 'configured';
      endpoint = root.MoonpoolNativeHost.createNativeHostEndpoint(config, {
        documentGeneration,
        isActive: () => phase === 'configured',
        sendText: send,
      });
    } catch (error) {
      // I07: a configuration failure is terminal for this runtime.
      retire();
      throw error;
    }
    return 'configured';
  }

  function receive(text) {
    if (phase === 'retired') {
      return 'retired';
    }
    if (phase !== 'configured') {
      return 'refused';
    }
    endpoint.receiveVerifiedText(text);
    return 'delivered';
  }

  function state() {
    return JSON.stringify({ phase, endpoint: endpoint !== null, sink: sink !== null, diagnostics });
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
    value: Object.freeze({ configure, receive, retire, state, loadCheck }),
  });
})();
