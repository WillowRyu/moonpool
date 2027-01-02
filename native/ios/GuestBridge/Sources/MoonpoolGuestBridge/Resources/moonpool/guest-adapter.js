// Moonpool iOS guest adapter (T41). WebKit runs this file, inside one function
// after the shared client bundle, at the start of every main document and before
// any of its scripts. It gives a document of the app its own client.
//
// The host never pushes. A script that it evaluates in the page would run in
// whatever document is there by then, but the answer to a message can only reach
// the document that sent it (SPEC §9.1). So the document asks: first with a fixed
// start text, whose answer is its generation and a key, and from then on, always
// one request at a time, for the next host texts. WebKit does not tell the host
// which document sent a message, so each one starts with the key. The key alone
// is such a request; otherwise one JSON-RPC text follows it.
//
// The page has no handler of the host. guest-relay.js has it, in another script world, and
// takes messages as events of an element that this file brings.
(() => {
  // Agreed with GuestChannel.swift. It is no JSON, so it cannot be taken for an RPC frame.
  const STARTED = 'moonpool:document-started';

  // The host drops whatever another main document sends, so that one gets no API.
  // `document.open` keeps the window, and WebKit then runs this file in it again.
  if (location.protocol !== 'moonpool:' || 'moonpool' in window) {
    return;
  }
  const line = document.createElement('i');
  // A page may use these names for things of its own later.
  const { InputEvent } = window;
  const dispatch = line.dispatchEvent.bind(line);
  /** How to settle each message that has no answer yet. */
  const asked = new Map();
  let messages = 0;

  /** Sends one message to the host. Resolves to its answer. */
  function post(text, inputType = '') {
    messages += 1;
    return new Promise((resolve, reject) => {
      asked.set(messages, { resolve, reject });
      dispatch(new InputEvent('moonpool:post', { detail: messages, data: text, inputType }));
    });
  }

  line.addEventListener('moonpool:answer', ({ detail: [number, value, refusal] }) => {
    const { resolve, reject } = asked.get(number);
    asked.delete(number);
    if (refusal === undefined) {
      resolve(value);
    } else {
      reject(refusal);
    }
  });

  /** Asks the host to admit this document. `client` settles only once it has. */
  function start() {
    let endpoint = null;
    let active = true;

    function end() {
      active = false;
      endpoint?.client.close();
    }

    async function receive(key) {
      try {
        while (active) {
          for (const text of await post(key, 'ask')) {
            endpoint.receiveVerifiedText(text);
          }
        }
      } catch {
        // SPEC §4.9: a refused request is the local control that ends this client. A request
        // that is on its way when the host removes the handler gets no texts from WebKit either.
      }
      end();
    }

    const client = new Promise((resolve) => {
      post(STARTED)
        .then(([documentGeneration, key]) => {
          endpoint = MoonpoolNativeClient.createNativeClientEndpoint({
            documentGeneration,
            isActive: () => active,
            sendText(text) {
              // A refused text is only lost. The refused request ends the client.
              post(key + text).catch(() => {});
            },
          });
          receive(key);
          resolve(endpoint.client);
        })
        // No admission, no client.
        .catch(() => {});
    });
    return { client, end };
  }

  /** The relay has taken the element. */
  function begin() {
    removeEventListener('moonpool:relay', bring);
    let current = start();

    // The page cache gives back the same window, but the host has ended its
    // generation. SPEC §4.9: the old client closes before a new one can start.
    // An event that page code makes up says nothing about the host.
    addEventListener(
      'pageshow',
      ({ isTrusted, persisted }) => {
        if (isTrusted && persisted) {
          current.end();
          current = start();
        }
      },
      { capture: true },
    );

    window.moonpool = Object.freeze({
      /** Resolves to this document's one client, after the host has admitted the document. */
      connect: () => current.client,
    });
  }

  function bring() {
    dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
  }

  line.addEventListener('moonpool:connected', begin, { once: true });
  // The relay runs before any script of the page, but not always before this one.
  addEventListener('moonpool:relay', bring);
  bring();
})();
