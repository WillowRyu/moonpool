(async () => {
  const target = document.body.dataset.target;
  const channel = document.body.dataset.channel ?? 'fetch';
  const documentKind = document.body.dataset.kind;
  const redirects = documentKind?.endsWith('-redirects');
  const kind = redirects ? documentKind.replace(/-redirects$/, '') : documentKind;
  // In these cases the parent installs the probe into the observed child document.
  if (window === parent) {
    const source = document.currentScript.textContent;
    function startProbe(child) {
      child.body.dataset.target = target;
      child.body.dataset.channel = channel;
      if (redirects) {
        child.body.dataset.kind = documentKind;
      }
      const script = child.createElement('script');
      script.textContent = source;
      child.body.append(script);
    }

    const frame = document.createElement('iframe');
    if (kind === 'blank-navigation' || kind === 'srcdoc-navigation') {
      const usesSrcdoc = kind === 'srcdoc-navigation';
      const previousMarkerId = usesSrcdoc ? 'before-srcdoc' : 'before-blank';
      const replacementUrl = usesSrcdoc ? 'about:srcdoc' : 'about:blank';
      const srcdoc = '<!doctype html><p id="srcdoc-replacement">After navigation</p>';
      const servedUrl = `${window.origin}/child`;
      let previous;
      let previousMarker;
      function observeLoad() {
        const child = frame.contentDocument;
        if (!previous) {
          const marker = child?.getElementById(previousMarkerId);
          if (child?.URL !== servedUrl || !marker) {
            return;
          }
          previous = child;
          previousMarker = marker.id;
          if (usesSrcdoc) {
            frame.srcdoc = srcdoc;
          } else {
            frame.src = replacementUrl;
          }
          return;
        }
        if (!child?.body || child.URL !== replacementUrl || child === previous) {
          return;
        }
        const marker = child.getElementById('srcdoc-replacement');
        if (usesSrcdoc && !marker) {
          return;
        }
        frame.removeEventListener('load', observeLoad);
        window.c09Navigation = {
          previousUrl: previous.URL,
          previousMarker,
          ...(usesSrcdoc
            ? {
                srcAtReplacement: frame.getAttribute('src'),
                srcdocMatches: frame.getAttribute('srcdoc') === srcdoc,
                replacementMarker: marker.id,
              }
            : { requestedUrl: frame.getAttribute('src') }),
          replacementUrl: child.URL,
          documentReplaced: child !== previous,
        };
        window.c09SameReplacement = (doc) => doc === child && frame.contentDocument === child;
        startProbe(child);
      }
      frame.addEventListener('load', observeLoad);
      frame.src = servedUrl;
      document.body.append(frame);
      return;
    }
    document.body.append(frame);
    const initial = frame.contentDocument;
    const urlAtAttach = initial.URL;
    const srcAbsent = !frame.hasAttribute('src');
    const srcdocAbsent = !frame.hasAttribute('srcdoc');
    window.c09BlankEvidence = (child) => ({
      urlAtAttach,
      sameDocument: child === initial && frame.contentDocument === initial,
      srcAbsent: srcAbsent && !frame.hasAttribute('src'),
      srcdocAbsent: srcdocAbsent && !frame.hasAttribute('srcdoc'),
    });
    startProbe(initial);
    return;
  }
  let chain;
  let stillLinked;
  if (kind === 'nested') {
    const entry = window.top.document;
    const middle = parent.document;
    const outerFrame = parent.frameElement;
    const innerFrame = window.frameElement;
    stillLinked = () =>
      parent !== window.top &&
      parent.parent === window.top &&
      window.top.document === entry &&
      parent.document === middle &&
      outerFrame?.isConnected === true &&
      outerFrame.ownerDocument === entry &&
      outerFrame.contentDocument === middle &&
      innerFrame?.isConnected === true &&
      innerFrame.ownerDocument === middle &&
      innerFrame.contentDocument === document;
    chain = { urls: [entry.URL, middle.URL, document.URL], linkedAtStart: stillLinked() };
    if (
      !chain.linkedAtStart ||
      entry.URL !== `${window.origin}/entry` ||
      middle.URL !== `${window.origin}/child` ||
      document.URL !== `${window.origin}/grandchild`
    ) {
      window.c09Child = { chain, error: 'Unexpected grandchild document chain' };
      return;
    }
  }
  const events = [];
  let notify;
  const violation = new Promise((resolve) => {
    notify = resolve;
  });
  document.addEventListener('securitypolicyviolation', (event) => {
    events.push({
      directive: event.effectiveDirective,
      disposition: event.disposition,
      trusted: event.isTrusted,
      document: event.documentURI,
      localTarget: event.target === document || event.target?.ownerDocument === document,
      blocked: event.blockedURI,
    });
    if (event.effectiveDirective === 'connect-src' && event.blockedURI === target) {
      notify();
    }
  });
  async function decodeImage(name) {
    const image = new Image();
    document.body.append(image);
    image.src = `/image/${name}`;
    const decoded = await image.decode().then(
      () => true,
      () => false,
    );
    return {
      requestedUrl: image.src,
      currentUrl: image.currentSrc,
      decoded,
      width: image.naturalWidth,
      height: image.naturalHeight,
    };
  }
  const direct = await decodeImage('direct');
  let redirectImages;
  if (redirects) {
    redirectImages = { approved: await decodeImage('approved'), path: await decodeImage('path') };
  }
  function readXhr() {
    return new Promise((resolve) => {
      const xhr = new XMLHttpRequest();
      function finish(event) {
        resolve({
          event,
          status: xhr.status,
          body: xhr.responseText,
          responseUrl: xhr.responseURL,
        });
      }
      xhr.onload = () => finish('load');
      xhr.onerror = () => finish('error');
      xhr.ontimeout = () => finish('timeout');
      xhr.onabort = () => finish('abort');
      try {
        xhr.open('GET', target, true);
        xhr.withCredentials = false;
        xhr.timeout = 5000;
        xhr.send();
      } catch (error) {
        resolve({ event: 'exception', name: error.name });
      }
    });
  }

  function readStream() {
    const isSocket = channel === 'socket';
    const Stream = isSocket ? window.WebSocket : window.EventSource;
    if (typeof Stream !== 'function') {
      return { event: 'unsupported', opened: false };
    }
    let source;
    try {
      source = isSocket ? new Stream(target) : new Stream(target, { withCredentials: false });
    } catch (error) {
      return { event: 'exception', name: error.name, opened: false };
    }
    return new Promise((resolve) => {
      let opened = false;
      const deadline = setTimeout(() => finish('timeout'), 5000);
      function finish(event, message) {
        clearTimeout(deadline);
        source.onmessage = source.onopen = source.onerror = null;
        if (isSocket) {
          source.onclose = null;
        }
        source.close();
        const result = { event, opened };
        if (message) {
          result.data = message.data;
          if (!isSocket) {
            result.id = message.lastEventId;
          }
        }
        resolve(result);
      }
      source.onopen = () => {
        opened = true;
      };
      source.onmessage = (message) => finish('message', message);
      source.onerror = () => finish('error');
      if (isSocket) {
        source.onclose = () => finish('close');
      }
    });
  }

  let outcome;
  switch (channel) {
    case 'beacon':
      if (typeof navigator.sendBeacon !== 'function') {
        outcome = { event: 'unsupported' };
      } else {
        try {
          const run = new URL(target).searchParams.get('run');
          outcome = { queued: navigator.sendBeacon(target, `beacon ${run}`) };
        } catch (error) {
          outcome = { event: 'exception', name: error.name };
        }
      }
      // Beacon has no completion callback. Keep the document alive in both modes.
      await new Promise((resolve) => setTimeout(resolve, 2500));
      break;
    case 'socket':
    case 'eventsource':
      outcome = await readStream();
      break;
    case 'xhr':
      outcome = await readXhr();
      break;
    default:
      try {
        const response = await fetch(target, { credentials: 'omit' });
        outcome = response.ok ? await response.text() : `HTTP ${response.status}`;
      } catch {
        outcome = 'rejected';
      }
  }
  if (
    outcome === 'rejected' ||
    outcome?.event === 'error' ||
    (outcome?.event === 'exception' && outcome.name === 'SecurityError')
  ) {
    await Promise.race([violation, new Promise((resolve) => setTimeout(resolve, 2500))]);
  }
  window.c09Child = {
    framed: parent !== window,
    parentUrl: parent.location.href,
    url: location.href,
    origin: window.origin,
    baseURI: document.baseURI,
    cookie: document.cookie,
    imageUrl: direct.currentUrl,
    imageDecoded: direct.decoded,
    imageWidth: direct.width,
    imageHeight: direct.height,
    ...(redirectImages && { redirectImages }),
    [channel]: outcome,
    target,
    events,
  };
  if (chain) {
    window.c09Child.chain = { ...chain, linkedAtEnd: stillLinked() };
  }
  if (typeof parent.c09SameReplacement === 'function') {
    window.c09Child.sameReplacement = parent.c09SameReplacement(document);
  } else if (location.href === 'about:blank') {
    window.c09Child.initialBlank = parent.c09BlankEvidence(document);
  }
})();
