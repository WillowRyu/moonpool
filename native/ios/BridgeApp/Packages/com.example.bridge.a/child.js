// A sandboxed frame cannot be reached from outside. It is given the key of its
// parent's document, tries the handler itself and tells its parent what came of it.
async function look() {
  const handler = window.webkit?.messageHandlers?.moonpool;
  const key = location.hash.slice(1);
  const answers = [];
  for (const body of ['from sandboxed', 'moonpool:document-started', key, `${key}from sandboxed`]) {
    answers.push(
      await handler?.postMessage(body).then(
        (value) => ({ value }),
        (error) => ({ refused: String(error) }),
      ),
    );
  }
  return { url: 'sandboxed', handler: typeof handler, api: typeof window.moonpool, answers };
}

if (self.origin === 'null') {
  look().then((seen) => window.parent.postMessage(seen, '*'));
}
