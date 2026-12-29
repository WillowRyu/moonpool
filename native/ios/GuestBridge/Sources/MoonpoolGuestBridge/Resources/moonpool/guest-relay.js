// Moonpool iOS guest relay (T52). WebKit runs this file at the start of every main document,
// in the script world of the library. The host's message handler is in this world, and a page's
// own scripts cannot reach it.
//
// WebKit makes objects of whatever a script gives to a handler, inside the host app and before
// it asks anybody. An array that is nested deep enough would end the host app when it is
// released (ADR 0058). So this file passes on text and nothing else.
//
// The two worlds share the nodes of the document. An adapter in the page brings an element of
// its own, and both sides send their messages as events of that element. A page can bring more
// of them, but none of them gets more than the adapter's.
(() => {
  const handler = window.webkit.messageHandlers.moonpool;

  /** Answers each `[number, text]` with `[number, value]` or with `[number, null, why it was refused]`. */
  function connect({ relatedTarget: line }) {
    line.addEventListener('moonpool:post', ({ detail }) => {
      const [number, text] = detail;
      if (typeof number !== 'number' || typeof text !== 'string') {
        return;
      }
      const answer = (...outcome) =>
        line.dispatchEvent(new CustomEvent('moonpool:answer', { detail: [number, ...outcome] }));
      handler.postMessage(text).then(answer, (error) => answer(null, String(error)));
    });
    line.dispatchEvent(new Event('moonpool:connected'));
  }

  // `document.open` keeps the window without its listeners, and WebKit then runs this file in it
  // again. An element that has been brought before keeps its own.
  addEventListener('moonpool:line', connect);
  // WebKit runs the worlds in any order, so an adapter may be waiting.
  dispatchEvent(new Event('moonpool:relay'));
})();
