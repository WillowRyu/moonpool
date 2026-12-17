// T38 part 1 probe for app A. The reference app reads `window.__t38` with
// evaluateJavascript; there is no guest bridge yet (T40).
(() => {
  const OTHER_APP = 'https://mp-a4x2ajc6pfzpd7pqnnfthhkgumsdtwurme36m4p7323zjk7gvqfa.invalid';
  const REMOTE = 'https://moonpool-t38.example';
  const results = { origin: location.origin, violations: [], fetches: {}, frames: {}, workers: {} };
  window.__t38 = { done: false };

  document.addEventListener('securitypolicyviolation', (event) => {
    results.violations.push({
      directive: event.effectiveDirective,
      blocked: event.blockedURI,
      disposition: event.disposition,
    });
  });

  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  // Every observation settles, even if an event never fires.
  const within = (promise) => Promise.race([promise, wait(3000).then(() => 'timeout')]);
  const hex = (buffer) =>
    [...new Uint8Array(buffer)].map((byte) => byte.toString(16).padStart(2, '0')).join('');

  async function request(path, init) {
    try {
      const response = await fetch(path, init);
      const body = await response.arrayBuffer();
      return {
        outcome: 'response',
        url: response.url,
        status: response.status,
        type: response.headers.get('content-type'),
        policy: response.headers.get('content-security-policy'),
        length: body.byteLength,
        sha256: hex(await crypto.subtle.digest('SHA-256', body)),
      };
    } catch (error) {
      return { outcome: 'error', name: error.name };
    }
  }

  function image(url) {
    return new Promise((resolve) => {
      const element = new Image();
      element.onload = () => resolve('load');
      element.onerror = () => resolve('error');
      element.src = url;
      setTimeout(() => resolve('timeout'), 3000);
    });
  }

  function frame(attributes) {
    const element = document.createElement('iframe');
    Object.assign(element, attributes);
    document.body.append(element);
    return element;
  }

  const loaded = (element) =>
    new Promise((resolve) => element.addEventListener('load', () => resolve(), { once: true }));

  // L10: every remote channel and an off-origin form, run in the realm of `win`
  // so that document's own (inherited or delivered) policy applies.
  async function channels(win, tag) {
    const doc = win.document;
    const violations = [];
    doc.addEventListener('securitypolicyviolation', (event) => {
      violations.push({
        directive: event.effectiveDirective,
        blocked: event.blockedURI,
        disposition: event.disposition,
      });
    });
    const url = (name) => `${REMOTE}/${name}?path=${tag}`;
    const out = { url: win.location.href, origin: win.origin, violations };
    try {
      await win.fetch(url('fetch'));
      out.fetch = 'response';
    } catch (error) {
      out.fetch = error.name;
    }
    out.xhr = await within(
      new Promise((resolve) => {
        const xhr = new win.XMLHttpRequest();
        xhr.onload = () => resolve('load');
        xhr.onerror = () => resolve('error');
        try {
          xhr.open('GET', url('xhr'));
          xhr.send();
        } catch (error) {
          resolve(error.name);
        }
      }),
    );
    try {
      out.beacon = win.navigator.sendBeacon(url('beacon'), 'x');
    } catch (error) {
      out.beacon = error.name;
    }
    out.eventSource = await within(
      new Promise((resolve) => {
        try {
          const source = new win.EventSource(url('events'));
          source.onopen = () => resolve('open');
          source.onerror = () => resolve('error');
        } catch (error) {
          resolve(error.name);
        }
      }),
    );
    out.webSocket = await within(
      new Promise((resolve) => {
        try {
          const socket = new win.WebSocket(`wss://moonpool-t38.example/socket?path=${tag}`);
          socket.onopen = () => resolve('open');
          socket.onerror = () => resolve('error');
        } catch (error) {
          resolve(error.name);
        }
      }),
    );
    const sink = doc.createElement('iframe');
    sink.name = `sink-${tag}`;
    doc.body.append(sink);
    const form = doc.createElement('form');
    form.method = 'post';
    form.action = url('form');
    form.target = sink.name;
    doc.body.append(form);
    form.submit();
    await wait(1500);
    return out;
  }

  async function documentPaths() {
    // The six C09 document paths, plus the main document, with the real loader.
    results.paths = {};
    results.paths.main = await channels(window, 'main');

    const served = frame({ src: 'child.html' });
    await loaded(served);
    results.paths.served = await channels(served.contentWindow, 'served');

    const nested = served.contentDocument.createElement('iframe');
    nested.src = 'child.html';
    served.contentDocument.body.append(nested);
    await loaded(nested);
    results.paths.nested = await channels(nested.contentWindow, 'nested');

    // An iframe without src holds its initial about:blank document at once.
    const blank = frame({});
    results.paths.initialBlank = await channels(blank.contentWindow, 'initialBlank');

    const srcdoc = frame({ srcdoc: '<p>srcdoc</p>' });
    await loaded(srcdoc);
    results.paths.initialSrcdoc = await channels(srcdoc.contentWindow, 'initialSrcdoc');

    const toBlank = frame({ src: 'child.html' });
    await loaded(toBlank);
    toBlank.src = 'about:blank';
    await loaded(toBlank);
    results.paths.replacedBlank = await channels(toBlank.contentWindow, 'replacedBlank');

    const toSrcdoc = frame({ src: 'child.html' });
    await loaded(toSrcdoc);
    toSrcdoc.srcdoc = '<p>replaced</p>';
    await loaded(toSrcdoc);
    results.paths.replacedSrcdoc = await channels(toSrcdoc.contentWindow, 'replacedSrcdoc');
  }

  async function same_app_requests() {
    // L07: requests through the real WebView reach the same loader as L05.
    const cases = {
      hello: ['data/hello.json'],
      head: ['index.html', { method: 'HEAD' }],
      post: ['data/hello.json', { method: 'POST', body: 'x' }],
      missing: ['missing.html'],
      directory: ['nested/'],
      space: ['files/space name.txt'],
      unicode: ['files/한글.txt'],
      percent: ['files/100%25.txt'],
      decodedOnce: ['files/a%252Fb.txt'],
      decodedSlash: ['files/a%2Fb.txt'],
      decodedBackslash: ['files/a%5Cb.txt'],
      dotSegments: ['files/%2e%2e/%2e%2e/outside.txt'],
      backslashSegments: ['files\\..\\..\\outside.txt'],
      unsupported: ['files/noext'],
    };
    for (const [name, [path, init]] of Object.entries(cases)) {
      results.fetches[name] = await request(path, init);
    }
  }

  async function frames() {
    // L09: same-origin and inherited frames run; data: and blob: frames are refused.
    const messages = [];
    window.addEventListener('message', (event) => {
      messages.push({ ...event.data, sender: event.origin });
    });
    frame({ src: 'frame.html' });
    // about:srcdoc has an opaque URL origin, so the frame reports `self.origin`.
    frame({
      srcdoc: `<script>
        const violations = [];
        document.addEventListener('securitypolicyviolation', (event) => {
          violations.push({ directive: event.effectiveDirective, blocked: event.blockedURI });
        });
        let worker;
        try {
          const created = new Worker('worker.js');
          worker = 'created';
          created.onmessage = () => { worker = 'ran'; };
          created.onerror = () => { worker = 'error'; };
        } catch (error) {
          worker = error.name;
        }
        setTimeout(() => {
          parent.postMessage({ kind: 'srcdoc', origin: self.origin, worker, violations }, '*');
        }, 800);
      </script>`,
    });
    // Frames at another origin never load: frame-src names only this app's origin.
    frame({ src: `${REMOTE}/frame.html` });
    frame({ src: `${OTHER_APP}/index.html` });
    frame({ src: "data:text/html,<script>parent.postMessage({kind:'data'},'*')</script>" });
    const blob = new Blob(["<script>parent.postMessage({kind:'blob'},'*')</script>"], {
      type: 'text/html',
    });
    frame({ src: URL.createObjectURL(blob) });
    // <object> and <embed> can also hold a document; object-src 'none' refuses them.
    const embedded = (tag, attribute, url) => {
      const element = document.createElement(tag);
      element.type = 'text/html';
      element[attribute] = url;
      document.body.append(element);
    };
    const documentUrl = (kind, scheme) => {
      const html = `<script>parent.postMessage({kind:'${kind}'},'*')</script>`;
      return scheme === 'data'
        ? `data:text/html,${html}`
        : URL.createObjectURL(new Blob([html], { type: 'text/html' }));
    };
    embedded('object', 'data', documentUrl('objectData', 'data'));
    embedded('object', 'data', documentUrl('objectBlob', 'blob'));
    embedded('embed', 'src', documentUrl('embedData', 'data'));
    embedded('embed', 'src', documentUrl('embedBlob', 'blob'));
    await wait(2500);
    for (const kind of [
      'frame',
      'srcdoc',
      'data',
      'blob',
      'objectData',
      'objectBlob',
      'embedData',
      'embedBlob',
    ]) {
      results.frames[kind] = messages.find((message) => message.kind === kind) ?? null;
    }
  }

  async function workers() {
    // L09: worker-src 'none' refuses dedicated and service workers.
    try {
      const worker = new Worker('worker.js');
      results.workers.dedicated = 'created';
      worker.onmessage = () => {
        results.workers.dedicated = 'ran';
      };
      worker.onerror = () => {
        results.workers.dedicated = 'error';
      };
    } catch (error) {
      results.workers.dedicated = error.name;
    }
    try {
      await navigator.serviceWorker.register('sw.js');
      results.workers.service = 'registered';
    } catch (error) {
      results.workers.service = error.name;
    }
    await wait(1000);
  }

  async function connections() {
    // L10: direct remote connections are refused before any request is made.
    results.connections = {};
    results.connections.fetch = await request(`${REMOTE}/fetch`);
    results.connections.xhr = await within(
      new Promise((resolve) => {
        const xhr = new XMLHttpRequest();
        xhr.onload = () => resolve('load');
        xhr.onerror = () => resolve('error');
        try {
          xhr.open('GET', `${REMOTE}/xhr`);
          xhr.send();
        } catch (error) {
          resolve(error.name);
        }
      }),
    );
    try {
      results.connections.beacon = navigator.sendBeacon(`${REMOTE}/beacon`, 'x');
    } catch (error) {
      results.connections.beacon = error.name;
    }
    results.connections.eventSource = await within(
      new Promise((resolve) => {
        try {
          const source = new EventSource(`${REMOTE}/events`);
          source.onopen = () => resolve('open');
          source.onerror = () => resolve('error');
        } catch (error) {
          resolve(error.name);
        }
      }),
    );
    results.connections.webSocket = await within(
      new Promise((resolve) => {
        try {
          const socket = new WebSocket('wss://moonpool-t38.example/socket');
          socket.onopen = () => resolve('open');
          socket.onerror = () => resolve('error');
        } catch (error) {
          resolve(error.name);
        }
      }),
    );
    // A WebSocket to the app's own host never passes through request interception.
    results.connections.ownWebSocket = await within(
      new Promise((resolve) => {
        try {
          const socket = new WebSocket(`wss://${location.host}/socket`);
          socket.onopen = () => resolve('open');
          socket.onerror = () => resolve('error');
        } catch (error) {
          resolve(error.name);
        }
      }),
    );
    // Controls: an image is outside this policy, so it reaches the request
    // interception; another app's origin is answered locally by A's loader.
    results.connections.remoteImage = await image(`${REMOTE}/control.png`);
    results.connections.otherAppImage = await image(`${OTHER_APP}/index.html`);
  }

  async function form() {
    // L10: an off-origin form submission is refused before a request is sent.
    frame({ name: 'formsink', src: 'about:blank' });
    const element = document.createElement('form');
    element.method = 'post';
    element.action = `${REMOTE}/form`;
    element.target = 'formsink';
    document.body.append(element);
    element.submit();
    await wait(1500);
  }

  async function storage() {
    // L11: A's own store, kept across the restart between the two runs.
    results.storage = { previous: localStorage.getItem('t38-owner'), cookie: document.cookie };
    localStorage.setItem('t38-owner', 'A');
    // biome-ignore lint/suspicious/noDocumentCookie: L11 observes the page's own cookie write.
    document.cookie = 't38-owner=A; Secure; SameSite=Strict; Max-Age=600';
  }

  (async () => {
    try {
      await storage();
      await same_app_requests();
      await frames();
      await workers();
      await connections();
      await form();
      await documentPaths();
    } catch (error) {
      results.failure = `${error.name}: ${error.message}`;
    }
    document.getElementById('status').textContent = 'done';
    window.__t38 = { done: true, result: results };
  })();
})();
