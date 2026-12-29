// The mini app of the capacity probe: connects, initializes and shows a list. The rest is what run_*.py asks for.

const at = () => performance.timeOrigin + performance.now();
const marks = { script: at() };
const frame = () => new Promise(requestAnimationFrame);
let client;
let beats = 0;
let frames = 0;
let animation;

const ready = (async () => {
  client = await window.moonpool.connect();
  marks.connected = at();
  await client.initialize();
  marks.initialized = at();
  for (let index = 1; index <= 60; index += 1) {
    const item = document.createElement('li');
    item.textContent = `Order ${index}: two coffees and a sandwich`;
    document.querySelector('#list').append(item);
  }
  // A page that nobody sees gets no frames.
  if (document.visibilityState === 'visible') {
    await frame();
  }
  marks.shown = at();
  return marks;
})();

/** Runs `work` and says how long its answer took, as the page sees it. */
async function timed(work) {
  const start = performance.now();
  const answer = await work().then(
    (value) => ({ value }),
    ({ code, message }) => ({ code, message }),
  );
  return { milliseconds: performance.now() - start, ...answer };
}

window.capacity = {
  ready,
  ping: () => timed(() => client.call('portal.ping')),

  /** One text to the host whose value has `length` units, plain letters or control characters, which JSON writes with six. */
  up: async (length, kind) => {
    const value = (kind === 'plain' ? 'a' : '\u0001').repeat(length);
    const { milliseconds, code } = await timed(() =>
      client.call('storage.set', { key: 'text', value }),
    );
    return { milliseconds, code: code ?? null };
  },

  /** One text of the host whose value has `length` units. */
  down: async (length, kind) => {
    const { milliseconds, code, value } = await timed(() =>
      client.call('storage.get', { key: `${kind}:${length}` }),
    );
    return { milliseconds, code: code ?? null, length: value?.value?.length ?? null };
  },

  /** Asks for `count` things that no provider answers. Each call carries `length` letters. */
  wait: (count, length) => {
    const value = 'a'.repeat(length);
    for (let index = 0; index < count; index += 1) {
      client.call('storage.set', { key: 'never', value }).catch(() => {});
    }
  },

  /** One call whose parameters have this many names. */
  names: async (kind, count) => {
    const params = Object.fromEntries(window.names(kind, count).map((name) => [name, 0]));
    const { milliseconds, code } = await timed(() => client.call('portal.ping', params));
    return { milliseconds, code: code ?? null, count: Object.keys(params).length };
  },

  /** Works as a page with an animation and a timer does. A polite one stops while its host says `paused`. */
  animate: (polite) => {
    const list = document.querySelector('#list');
    const draw = () => {
      frames += 1;
      list.style.transform = `translateX(${frames % 20}px)`;
      animation = requestAnimationFrame(draw);
    };
    let timer;
    const start = () => {
      timer = setInterval(() => {
        beats += 1;
      }, 50);
      animation = requestAnimationFrame(draw);
    };
    client.onNotification(({ method, params }) => {
      if (polite && method === 'portal.lifecycle') {
        clearInterval(timer);
        cancelAnimationFrame(animation);
        if (params.state === 'resumed') {
          start();
        }
      }
    });
    start();
  },

  /** Keeps its process busy, so that somebody outside can see which one it is. */
  burn: (milliseconds) => {
    const end = performance.now() + milliseconds;
    while (performance.now() < end) {
      // Nothing else.
    }
  },
  worked: () => ({ beats, frames, visibility: document.visibilityState }),
};
