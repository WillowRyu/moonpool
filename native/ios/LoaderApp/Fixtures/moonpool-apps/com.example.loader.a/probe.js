// T39 part 1 probe for app A. The reference app calls `probe` with
// callAsyncJavaScript; there is no guest bridge yet (T41). The same script runs
// a second time without the policy header, as the control for IL09 and IL10.
(() => {
  const APP = location.origin;
  const OTHER_APP = 'moonpool://com.example.loader.b';

  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  // Every observation settles, even if an event never fires.
  const within = (promise) => Promise.race([promise, wait(3000).then(() => 'timeout')]);
  const hex = (buffer) =>
    [...new Uint8Array(buffer)].map((byte) => byte.toString(16).padStart(2, '0')).join('');

  function observe(doc) {
    const violations = [];
    doc.addEventListener('securitypolicyviolation', (event) => {
      violations.push({
        directive: event.effectiveDirective,
        blocked: event.blockedURI,
        disposition: event.disposition,
      });
    });
    return violations;
  }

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
        sha256: hex(await crypto.subtle.digest('SHA-256', body)),
      };
    } catch (error) {
      return { outcome: 'error', name: error.name };
    }
  }

  const image = (url) =>
    within(
      new Promise((resolve) => {
        const element = new Image();
        element.onload = () => resolve('load');
        element.onerror = () => resolve('error');
        element.src = url;
      }),
    );

  function frame(attributes) {
    const element = document.createElement('iframe');
    Object.assign(element, attributes);
    document.body.append(element);
    return element;
  }

  const loaded = (element) =>
    new Promise((resolve) => element.addEventListener('load', () => resolve(), { once: true }));

  // IL07: requests through the real WebView reach the same loader as IL05.
  async function sameAppRequests() {
    const cases = {
      hello: ['data/hello.json'],
      head: ['index.html', { method: 'HEAD' }],
      post: ['data/hello.json', { method: 'POST', body: 'x' }],
      missing: ['missing.html'],
      wrongCase: ['INDEX.HTML'],
      directory: ['nested/'],
      origin: [APP],
      space: ['files/space name.txt'],
      unicode: ['files/한글.txt'],
      percent: ['files/100%25.txt'],
      decodedOnce: ['files/a%252Fb.txt'],
      decodedSlash: ['files/a%2Fb.txt'],
      decodedBackslash: ['files/a%5Cb.txt'],
      rawBackslash: ['files/a\\b.txt'],
      // Foundation's URL turns these three into valid escapes; the loader must not.
      malformedEscape: ['files/%zz.txt'],
      malformedPercent: ['files/100%.txt'],
      truncatedEscape: ['files/%4'],
      dotSegments: ['files/%2e%2e/%2e%2e/outside.txt'],
      unsupported: ['files/noext'],
    };
    const results = {};
    for (const [name, [path, init]] of Object.entries(cases)) {
      results[name] = await request(path, init);
    }
    return results;
  }

  // IL08: other `moonpool` URLs reach this app's loader and are refused there.
  async function images(file) {
    return {
      own: await image('control.png'),
      otherApp: await image(`${OTHER_APP}/control.png`),
      uppercaseHost: await image('moonpool://COM.example.loader.a/control.png'),
      port: await image(`${APP}:80/control.png`),
      userInformation: await image('moonpool://user@com.example.loader.a/control.png'),
      trailingDot: await image(`${APP}./control.png`),
      escapedHost: await image('moonpool://com.example.loader.%61/control.png'),
      longerHost: await image(`${APP}bc/control.png`),
      noAuthority: await image('moonpool:///control.png'),
      noSlashes: await image('moonpool:control.png'),
      file: await image(file),
    };
  }

  // IL09: same-origin and inherited frames run; every other document is refused.
  async function frames(remote, page, file) {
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
    frame({ src: `${remote}/frame.html?page=${page}` });
    frame({ src: `${OTHER_APP}/index.html` });
    frame({ src: file });
    // <object> and <embed> can also hold a document; object-src 'none' refuses them.
    const html = (kind) => `<script>parent.postMessage({kind:'${kind}'},'*')</script>`;
    const data = (kind) => `data:text/html,${html(kind)}`;
    const blob = (kind) => URL.createObjectURL(new Blob([html(kind)], { type: 'text/html' }));
    const embedded = (tag, attribute, url) => {
      const element = document.createElement(tag);
      element.type = 'text/html';
      element[attribute] = url;
      document.body.append(element);
    };
    frame({ src: data('frameData') });
    frame({ src: blob('frameBlob') });
    embedded('object', 'data', data('objectData'));
    embedded('object', 'data', blob('objectBlob'));
    embedded('embed', 'src', data('embedData'));
    embedded('embed', 'src', blob('embedBlob'));
    await wait(2000);
    const kinds = ['frame', 'srcdoc', 'frameData', 'frameBlob'];
    kinds.push('objectData', 'objectBlob', 'embedData', 'embedBlob');
    return Object.fromEntries(
      kinds.map((kind) => [kind, messages.find((message) => message.kind === kind) ?? null]),
    );
  }

  // IL09: `worker-src 'none'` refuses dedicated and shared workers.
  async function workers() {
    const start = (create, port) =>
      within(
        new Promise((resolve) => {
          try {
            const worker = create();
            port(worker).onmessage = (event) => resolve(event.data);
            worker.onerror = () => resolve('error');
          } catch (error) {
            resolve(error.name);
          }
        }),
      );
    return {
      dedicated: await start(
        () => new Worker('worker.js'),
        (worker) => worker,
      ),
      shared: await start(
        () => new SharedWorker('shared.js'),
        (worker) => worker.port,
      ),
      service: typeof navigator.serviceWorker,
    };
  }

  // IL10: every connection API and an off-origin form, run in the realm of `win`
  // so that document's own (inherited or delivered) policy applies.
  async function channels(win, remote, page, path) {
    const doc = win.document;
    const violations = observe(doc);
    const url = (name) => `${remote}/${name}?page=${page}&path=${path}`;
    const out = {
      url: win.location.href,
      origin: win.origin,
      charset: doc.characterSet,
      violations,
    };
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
    out.beacon = win.navigator.sendBeacon(url('beacon'), 'x');
    const connect = (create) =>
      within(
        new Promise((resolve) => {
          try {
            const connection = create();
            connection.onopen = () => resolve('open');
            connection.onerror = () => {
              connection.close();
              resolve('error');
            };
          } catch (error) {
            resolve(error.name);
          }
        }),
      );
    out.eventSource = await connect(() => new win.EventSource(url('events')));
    out.webSocket = await connect(() => new win.WebSocket(url('socket').replace('http', 'ws')));
    const sink = doc.createElement('iframe');
    sink.name = `sink-${path}`;
    doc.body.append(sink);
    const form = doc.createElement('form');
    form.method = 'post';
    form.action = url('form');
    form.target = sink.name;
    doc.body.append(form);
    form.submit();
    await wait(500);
    return out;
  }

  // The six C09 document paths and the main document, with the real loader.
  async function documentPaths(remote, page) {
    const run = (win, path) => channels(win, remote, page, path);
    const results = { main: await run(window, 'main') };

    const served = frame({ src: 'child.html' });
    await loaded(served);
    results.served = await run(served.contentWindow, 'served');

    const nested = served.contentDocument.createElement('iframe');
    nested.src = 'child.html';
    served.contentDocument.body.append(nested);
    await loaded(nested);
    results.nested = await run(nested.contentWindow, 'nested');

    // An iframe without src holds its initial about:blank document at once.
    results.initialBlank = await run(frame({}).contentWindow, 'initialBlank');

    const srcdoc = frame({ srcdoc: '<p>srcdoc</p>' });
    await loaded(srcdoc);
    results.initialSrcdoc = await run(srcdoc.contentWindow, 'initialSrcdoc');

    const toBlank = frame({ src: 'child.html' });
    await loaded(toBlank);
    toBlank.src = 'about:blank';
    await loaded(toBlank);
    results.replacedBlank = await run(toBlank.contentWindow, 'replacedBlank');

    const toSrcdoc = frame({ src: 'child.html' });
    await loaded(toSrcdoc);
    toSrcdoc.srcdoc = '<p>replaced</p>';
    await loaded(toSrcdoc);
    results.replacedSrcdoc = await run(toSrcdoc.contentWindow, 'replacedSrcdoc');
    return results;
  }

  function ownWebSocket() {
    // The app's own id as a network host: it must not become a DNS lookup.
    try {
      new WebSocket(`ws://${location.host}/socket`).close();
      return 'created';
    } catch (error) {
      return error.name;
    }
  }

  // IL11: A's own store, kept across the restart between the two runs.
  function storage() {
    const previous = localStorage.getItem('t39-owner');
    localStorage.setItem('t39-owner', 'A');
    return { previous };
  }

  window.probe = async (remote, page, file) => {
    const violations = observe(document);
    const results = { origin: APP, secure: isSecureContext, violations, storage: storage() };
    results.fetches = await sameAppRequests();
    results.fileFetch = await request(file);
    results.images = await images(file);
    // IL10: an image is outside this policy, so it proves the fixture is reachable.
    results.images.remote = await image(`${remote}/control.png?page=${page}`);
    results.frames = await frames(remote, page, file);
    results.workers = await workers();
    results.ownWebSocket = ownWebSocket();
    results.paths = await documentPaths(remote, page);
    document.getElementById('status').textContent = 'done';
    return results;
  };
})();
