// An ordinary mini app: it knows `window.moonpool` and nothing else of the bridge.
const globals = Object.getOwnPropertyNames(window);
const atStart = {
  readyState: document.readyState,
  api: typeof window.moonpool,
  members: Object.keys(window.moonpool ?? {}),
  handler: typeof window.webkit?.messageHandlers?.moonpool,
  bundle: typeof window.MoonpoolNativeClient,
};
// IG04: an object as old as the bridge. When a garbage collection has taken it,
// that collection could have taken a part of the bridge too.
let companion = {};
let collected = false;
const collections = new FinalizationRegistry(() => {
  collected = true;
});
collections.register(companion, null);

async function allocate(rounds) {
  let kept = [];
  for (let round = 0; !collected && round < rounds; round += 1) {
    kept = kept.length < 8 ? kept : [];
    kept.push(Array.from({ length: 100_000 }, (_, index) => ({ index })));
    await new Promise((resolve) => setTimeout(resolve));
  }
}

async function start() {
  const client = await window.moonpool.connect();
  const session = await client.initialize();
  const ping = await client.call('portal.ping');
  // First the companion has to outlive the collections of young objects.
  await allocate(30);
  const early = collected;
  companion = null;
  await allocate(1000);
  const later = await (await window.moonpool.connect()).call('portal.ping');
  return { session, ping, collected: collected && !early, later };
}

start().then(
  (value) => {
    window.t41page = { globals, atStart, value };
  },
  (error) => {
    window.t41page = { globals, atStart, error: error.name };
  },
);
