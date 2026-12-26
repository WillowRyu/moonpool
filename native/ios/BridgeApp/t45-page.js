// T45 test script. WebKit runs it at the start of every main document, after t41-hook.js. It
// runs what the driver gives it: from a timer of its own, or when the user taps. Code that the
// driver starts itself would count as the user's action for WebKit.
(() => {
  if (window.__t45 !== undefined) {
    return;
  }
  const make = (tag, attributes) => {
    const element = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes)) {
      element.setAttribute(name, value);
    }
    return element;
  };
  const loaded = (element) =>
    new Promise((resolve) => {
      element.addEventListener('load', resolve, { once: true });
    });
  /** What the code in `t45-ways.json` can use. */
  const helpers = {
    loaded,
    embed: (tag, attributes) => document.body.append(make(tag, attributes)),
    async frame(attributes) {
      const element = make('iframe', attributes);
      const done = loaded(element);
      document.body.append(element);
      await done;
      return element;
    },
    link(attributes) {
      const element = make('a', attributes);
      document.body.append(element);
      element.click();
    },
    form(attributes) {
      const element = make('form', attributes);
      document.body.append(element);
      element.submit();
    },
    ahead(url) {
      const rules = make('script', { type: 'speculationrules' });
      rules.textContent = JSON.stringify({ prefetch: [{ urls: [url], eagerness: 'immediate' }] });
      document.head.append(rules);
    },
    page: (text) => URL.createObjectURL(new Blob([text], { type: 'text/html' })),
  };
  const AsyncFunction = (async () => {}).constructor;
  const state = {
    /** Code for the next turn of the timer. */
    next: null,
    /** Whether the page has code for a tap that it has not heard of. */
    awaitsTap: false,
    /** How the last code went. */
    taken: null,
    /** Shows a button over the whole page that runs `code` when it is tapped. */
    onTap(code) {
      const button = make('button', { style: 'position:fixed;inset:0;width:100%;height:100%' });
      button.addEventListener('click', () => {
        state.awaitsTap = false;
        run(code);
      });
      document.body.append(button);
      state.awaitsTap = true;
    },
  };
  const run = (code) =>
    new AsyncFunction(...Object.keys(helpers), code)(...Object.values(helpers)).then(
      () => {
        state.taken = 'done';
      },
      (error) => {
        state.taken = String(error);
      },
    );
  setInterval(() => {
    const code = state.next;
    state.next = null;
    if (code !== null) {
      run(code);
    }
  }, 10);
  window.__t45 = state;
})();
