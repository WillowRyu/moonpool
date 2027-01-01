// Moonpool Android guest adapter (T40). WebView runs this file, inside one
// function after the shared client bundle, at the start of every document at the
// app's exact origin and before any of its scripts. It gives the document's own
// client to the page and keeps the channel to itself.
(() => {
  const CHANNEL = '__moonpoolAndroidGuest';
  // Fixed texts agreed with GuestChannel.kt. None is JSON, so none can be
  // taken for an RPC frame. They are compared, never parsed. The first one is
  // followed by the document's ticket.
  const HELLO = 'moonpool:document-started:';
  const CLOSED = 'moonpool:portal-closed';
  const TAKEN = 'moonpool:texts-taken';
  // SPEC §4.8.1, in UTF-16 code units.
  const LONGEST_TEXT = 4_194_304;
  // A batch of texts ends with the one by which it has so many texts or units.
  // TextBatches.kt counts in the same way.
  const BATCH_TEXTS = 64;
  const BATCH_UNITS = 1_048_576;

  // WebView also injects the channel into same-origin subframes. The host drops
  // whatever they send (SPEC §9.1), so they get no API either.
  const channel = window[CHANNEL];
  delete window[CHANNEL];
  if (channel === undefined || window.top !== window) {
    return;
  }

  // `connect` reaches the channel through this object. That matters: WebView
  // holds the channel only weakly, so it lives as long as page code can use it.
  const bridge = { channel, endpoint: null, closed: false, client: null };

  // SPEC §4.8.1 limits what the host holds of a page. But WebView puts a text into the
  // host app's memory and into the queue of its UI thread before the host can look at it.
  // So only two batches are on their way at a time, and further texts wait here until the
  // host has taken a whole batch. A page can change every built-in object, so this uses none.
  let texts = 0;
  let units = 0;
  /** Batches that are complete, and that the host has not taken. */
  let batches = 0;
  /** The texts that wait, as a list: each has the next one. */
  let first = null;
  let last = null;

  function send(text) {
    if (batches === 2) {
      const waiting = { text, next: null };
      if (first === null) {
        first = waiting;
      } else {
        last.next = waiting;
      }
      last = waiting;
      return;
    }
    bridge.channel.postMessage(text);
    texts += 1;
    units += text.length;
    if (texts >= BATCH_TEXTS || units >= BATCH_UNITS) {
      batches += 1;
      texts = 0;
      units = 0;
    }
  }

  /** The host has taken all texts of one batch. */
  function sendWaiting() {
    batches -= 1;
    while (first !== null && batches < 2) {
      const { text } = first;
      first = first.next;
      send(text);
    }
  }

  bridge.client = new Promise((resolve) => {
    channel.onmessage = ({ data }) => {
      if (bridge.closed) {
        return;
      }
      if (data === CLOSED) {
        // SPEC §4.9: a local control for this document's client. No RPC data.
        bridge.closed = true;
        first = null;
        bridge.endpoint?.client.close();
        return;
      }
      if (data === TAKEN) {
        sendWaiting();
        return;
      }
      if (bridge.endpoint !== null) {
        bridge.endpoint.receiveVerifiedText(data);
        return;
      }
      // The first text is the public bootstrap: the generation, and only that.
      bridge.endpoint = MoonpoolNativeClient.createNativeClientEndpoint({
        documentGeneration: JSON.parse(data).documentGeneration,
        isActive: () => !bridge.closed,
        sendText(text) {
          // The client sends nothing else. But a page can change what the client is built on, and
          // whatever passes here is in the host app's memory before the host can look at it.
          if (typeof text !== 'string' || text.length > LONGEST_TEXT) {
            throw new TypeError('not a text for the host');
          }
          send(text);
        },
      });
      resolve(bridge.endpoint.client);
    };
  });

  window.moonpool = Object.freeze({
    /** Resolves to this document's one client, after the host has admitted the document. */
    connect: () => bridge.client,
  });
  // SPEC §9.2: the loader gives each document that it serves a ticket, in a header of
  // the response. A document that a script made has none, and the host does not admit it.
  const [navigation] = performance.getEntriesByType('navigation');
  const served = navigation?.serverTiming.find(({ name }) => name === 'moonpool');
  channel.postMessage(HELLO + (served?.description ?? ''));
})();
