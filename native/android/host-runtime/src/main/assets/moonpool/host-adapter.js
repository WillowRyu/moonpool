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
  let endpoint = null;
  let port = null;

  function retire() {
    if (phase === 'retired') {
      return;
    }
    phase = 'retired';
    port = null;
    const closing = endpoint;
    endpoint = null;
    if (closing !== null) {
      closing.close();
    }
  }

  /**
   * A06: no endpoint, and so no guest authority, exists before this resolves.
   * Kotlin creates the named channel first; host text leaves only through it.
   */
  async function configure(configText, documentGeneration, portName) {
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
      const config = JSON.parse(configText);
      port = await getNamedPort(portName);
      if (phase !== 'configuring') {
        throw new Error('runtime is retired');
      }
      phase = 'configured';
      endpoint = root.MoonpoolNativeHost.createNativeHostEndpoint(config, {
        documentGeneration,
        isActive: () => phase === 'configured',
        sendText(text) {
          if (phase === 'configured') {
            port.postMessage(ascii({ text }));
          }
        },
      });
    } catch (error) {
      // A07: a configuration failure is terminal for this runtime.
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
    return ascii({ phase, endpoint: endpoint !== null, port: port !== null, diagnostics });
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
    value: Object.freeze({ configure, receive, retire, state, loadCheck }),
  });
})();
