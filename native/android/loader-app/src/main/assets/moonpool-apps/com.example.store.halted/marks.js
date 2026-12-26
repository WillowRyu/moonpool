// L27: what every kind of website storage of this origin holds, before and after an optional new mark.
window.__t38marks = async (mark) => {
  const settled = (request) =>
    new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result ?? null);
      request.onerror = () => reject(request.error);
    });
  const database = async () => {
    const request = indexedDB.open('t38', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('marks');
    return settled(request);
  };
  const file = async (create) =>
    (await navigator.storage.getDirectory()).getFileHandle('t38-mark', { create });
  const read = async () => ({
    localStorage: localStorage.getItem('t38-mark'),
    indexedDB: await settled(
      (await database()).transaction('marks').objectStore('marks').get('mark'),
    ),
    cache: (await (await (await caches.open('t38-marks')).match('/mark'))?.text()) ?? null,
    file: await file(false).then(
      async (handle) => (await handle.getFile()).text(),
      () => null,
    ),
    workers: (await navigator.serviceWorker.getRegistrations()).length,
    cookie: document.cookie,
  });
  const write = async () => {
    localStorage.setItem('t38-mark', mark);
    await settled(
      (await database()).transaction('marks', 'readwrite').objectStore('marks').put(mark, 'mark'),
    );
    await (await caches.open('t38-marks')).put('/mark', new Response(mark));
    const writable = await (await file(true)).createWritable();
    await writable.write(mark);
    await writable.close();
  };
  let result;
  try {
    const before = await read();
    if (mark !== null) {
      await write();
    }
    result = { origin: self.origin, before, mark, after: await read() };
  } catch (error) {
    result = { error: String(error) };
  }
  window.__t38 = { done: true, result };
};
