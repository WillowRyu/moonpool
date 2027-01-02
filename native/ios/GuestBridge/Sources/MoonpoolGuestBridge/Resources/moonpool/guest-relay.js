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

  // Agreed with GuestChannel.swift and guest-adapter.js.
  const STARTED = 'moonpool:document-started';
  // In UTF-16 code units. Once its document is admitted, every text begins with a key, a UUID.
  const KEY = 36;
  const LONGEST_TEXT = 4_194_304 + KEY;

  // SPEC §4.8.1 limits what the host holds of a page. But WebKit puts a text into the host app's memory and into the
  // queue of its main thread before the host can look at it. So only some are on their way at a time, and the
  // others wait here until the kernel has read one, which is when the host answers it.
  const MOST_TEXTS = 128;
  const MOST_UNITS = 2_097_152;
  // `document.open` keeps the window without its listeners, and WebKit then runs this file in it again. An element that
  // has been brought before keeps the earlier run, so all of them share this.
  window[Symbol.for('moonpool.way')] ??= {
    isAdmitted: false,
    texts: 0,
    units: 0,
    /** The texts that wait, as a list: each has the next one. */
    first: null,
    last: null,
    /** Whether a request for the host's texts is open. The host leaves one unanswered as long as it has none. */
    isAsking: false,
  };
  const way = window[Symbol.for('moonpool.way')];

  /** Gives the page the answer to one message: `[number, value]` or `[number, null, why it was refused]`. */
  function answer(line, number, ...outcome) {
    try {
      dispatch.call(line, new CustomEvent('moonpool:answer', { detail: [number, ...outcome] }));
    } catch {}
  }

  /** Sends one message to the host. `ended` runs before the page has the answer, and hears whether it was refused. */
  function pass({ line, number, text }, ended) {
    const end = (isRefused, ...outcome) => {
      ended(isRefused);
      answer(line, number, ...outcome);
    };
    handler.postMessage(text).then(
      (value) => end(false, value),
      (error) => end(true, null, String(error)),
    );
  }

  /** One text may always leave, also one that is longer than all may be together. */
  function hasRoom({ length }) {
    const { isAdmitted, texts, units } = way;
    return texts === 0 || (isAdmitted && texts < MOST_TEXTS && units + length <= MOST_UNITS);
  }

  function passWaiting() {
    while (way.first !== null && hasRoom(way.first.text)) {
      const message = way.first;
      const { length } = message.text;
      way.first = message.next;
      way.texts += 1;
      way.units += length;
      pass(message, (isRefused) => {
        way.texts -= 1;
        way.units -= length;
        way.isAdmitted ||= !isRefused;
        passWaiting();
      });
    }
  }

  function take(message, asks) {
    const { line, number, text } = message;
    if (text.length > LONGEST_TEXT) {
      answer(line, number, null, 'too long');
    } else if (!way.isAdmitted && text !== STARTED) {
      // The host takes nothing else from a document that has no key yet. And a page can make one window after the
      // other, each of them with room of its own.
      answer(line, number, null, 'not admitted');
    } else if (asks && text.length === KEY && !way.isAsking) {
      // Otherwise the answers would wait until all texts of the page have left.
      way.isAsking = true;
      pass(message, () => {
        way.isAsking = false;
      });
    } else {
      if (way.first === null) {
        way.first = message;
      } else {
        way.last.next = message;
      }
      way.last = message;
      passWaiting();
    }
  }

  function connect({ relatedTarget: line }) {
    if (!(line instanceof HTMLElement)) {
      return;
    }
    listen.call(line, 'moonpool:post', (event) => {
      if (!(event instanceof InputEvent)) {
        return;
      }
      const { detail: number, data: text, inputType } = event;
      if (typeof text === 'string') {
        // Not now: a page that has used up its stack would let the host's answer find nobody.
        queueMicrotask(() => take({ line, number, text, next: null }, inputType === 'ask'));
      }
    });
    dispatch.call(line, new Event('moonpool:connected'));
  }

  addEventListener('moonpool:line', connect);
  // WebKit runs the worlds in any order, so an adapter may be waiting.
  dispatchEvent(new Event('moonpool:relay'));
})();
