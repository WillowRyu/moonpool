// T49: what a page finds in the browser store of its app, and what it leaves there.
window.__t49 = (() => {
  const settled = (request) =>
    new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result ?? null);
      request.onerror = () => reject(request.error);
    });
  const database = async (mode, work) => {
    const request = indexedDB.open('kept', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('marks');
    const opened = await settled(request);
    try {
      return await settled(work(opened.transaction('marks', mode).objectStore('marks')));
    } finally {
      opened.close();
    }
  };
  const file = async (create) =>
    (await navigator.storage.getDirectory()).getFileHandle('mark', { create });

  const look = async () => ({
    localStorage: localStorage.getItem('mark'),
    indexedDB: await database('readonly', (marks) => marks.get('mark')),
    cache: (await (await (await caches.open('kept')).match('/mark'))?.text()) ?? null,
    file: await file(false).then(
      async (handle) => (await handle.getFile()).text(),
      () => null,
    ),
  });
  const leave = async (mark) => {
    localStorage.setItem('mark', mark);
    await database('readwrite', (marks) => marks.put(mark, 'mark'));
    await (await caches.open('kept')).put('/mark', new Response(mark));
    const writable = await (await file(true)).createWritable();
    await writable.write(mark);
    await writable.close();
  };

  return {
    look,
    leave,
    rounds: 0,
    /** Goes on until the page ends. The script never waits for the timer, and the timer never for the script. */
    leaveWithoutPause(mark) {
      setInterval(() => localStorage.setItem('mark', mark), 0);
      const again = async () => {
        await leave(mark);
        this.rounds += 1;
        again();
      };
      again();
    },
    /** The same with a script that never ends. It leaves a millisecond between two changes, so that they do not pile up. */
    storeAndHang() {
      setTimeout(() => {
        for (let last = 0; ; ) {
          const now = performance.now();
          if (now - last >= 1) {
            localStorage.setItem('mark', String(now));
            last = now;
          }
        }
      });
    },
    /** What belongs to the number `count`, so that a half-written value is seen. */
    text: (count) => 'x'.repeat(20000 + ((count * 7) % 5000)),
    /** Values that a careless store changes, and names that it takes for the same one. */
    entries(texts) {
      const [everyUnit, apart] = __t40.samples();
      const names = ['', apart, '\u00e9', 'e\u0301', '\ud800', '\udc00', '\ufffd'];
      return [
        ...texts.map((text, index) => [`value ${index}`, JSON.parse(text)]),
        ...names.map((name, index) => [name, `name ${index}`]),
        ['everyUnit', everyUnit],
        ['wide', '\uac00'.repeat(1 << 18)],
      ];
    },
  };
})();
