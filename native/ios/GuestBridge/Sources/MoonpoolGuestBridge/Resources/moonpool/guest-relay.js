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
//
// No object of this world may get to the page, because its constructor makes functions that run
// here, next to the handler. WebKit lets two kinds through. One is a rejected promise that nobody
// takes, so nothing in this file may fail because of what a page does. The other is a function
// that is not strict, which `caller` names if it reads something that runs a getter of the page.
// So this file is strict, and it reads only what holds no objects of a page: `detail` of a
// CustomEvent does, but that of an InputEvent is a number.
(() => {
  // biome-ignore lint/suspicious/noRedundantUseStrict: WebKit runs this file as a script and not as a module.
  'use strict';
  const handler = window.webkit.messageHandlers.moonpool;
  // An element of the page can have a child whose name hides its own methods.
  const { addEventListener: listen, dispatchEvent: dispatch } = EventTarget.prototype;

  /** Sends one text to the host, and its answer `[number, value]` or `[number, null, why it was refused]` to the page. */
  function pass(line, number, text) {
    const answer = (...outcome) => {
      try {
        dispatch.call(line, new CustomEvent('moonpool:answer', { detail: [number, ...outcome] }));
      } catch {}
    };
    handler.postMessage(text).then(answer, (error) => answer(null, String(error)));
  }

  function connect({ relatedTarget: line }) {
    if (!(line instanceof HTMLElement)) {
      return;
    }
    listen.call(line, 'moonpool:post', (event) => {
      if (!(event instanceof InputEvent)) {
        return;
      }
      const { detail: number, data: text } = event;
      if (typeof text === 'string') {
        // Not now: a page that has used up its stack would let the host's answer find nobody.
        queueMicrotask(() => pass(line, number, text));
      }
    });
    dispatch.call(line, new Event('moonpool:connected'));
  }

  // `document.open` keeps the window without its listeners, and WebKit then runs this file in it
  // again. An element that has been brought before keeps its own.
  addEventListener('moonpool:line', connect);
  // WebKit runs the worlds in any order, so an adapter may be waiting.
  dispatchEvent(new Event('moonpool:relay'));
})();
