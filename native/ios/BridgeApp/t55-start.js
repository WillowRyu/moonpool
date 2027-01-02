// IE15: when the page has the first answer of its host, by the clock that the app has too.
addEventListener('DOMContentLoaded', async () => {
  await (await window.moonpool.connect()).initialize();
  window.answered = performance.timeOrigin + performance.now();
});
