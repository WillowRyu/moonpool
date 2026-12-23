// A sandboxed frame cannot be read from outside, so it tells its parent what it has.
if (self.origin === 'null') {
  window.parent.postMessage(
    {
      channel: typeof window.__moonpoolAndroidGuest,
      hook: typeof window.__t40,
      api: typeof window.moonpool,
    },
    '*',
  );
}
