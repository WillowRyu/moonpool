// A sandboxed frame cannot be reached from outside. It looks for a way to the host itself and
// tells its parent what it has found.
function look() {
  const line = document.createElement('i');
  let relay = false;
  line.addEventListener('moonpool:connected', () => {
    relay = true;
  });
  dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
  const handler = typeof window.webkit?.messageHandlers?.moonpool;
  return { url: 'sandboxed', handler, relay, api: typeof window.moonpool };
}

if (self.origin === 'null') {
  window.parent.postMessage(look(), '*');
}
