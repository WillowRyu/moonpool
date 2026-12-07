// A fixed fixture page, served only after native admission.
(async () => {
  const origin = window.origin;
  const entry = window === parent;
  const registrationAvailable = typeof navigator.serviceWorker?.register === 'function';
  const result = { origin, url: location.href, registrationAvailable };
  try {
    if (registrationAvailable) {
      const scope = entry ? '/' : '/child/';
      const target = `${origin + scope}eligibility-worker.js`;
      let listener;
      const violation = new Promise((resolve) => {
        listener = (event) => {
          if (event.effectiveDirective === 'worker-src' && event.blockedURI === target) {
            resolve({
              target: event.blockedURI,
              directive: event.effectiveDirective,
              disposition: event.disposition,
              trusted: event.isTrusted,
              local: event.target === document || event.target?.ownerDocument === document,
            });
          }
        };
        document.addEventListener('securitypolicyviolation', listener);
      });
      let deadline;
      try {
        await navigator.serviceWorker.register(target, { scope });
        result.registration = 'registered';
      } catch (error) {
        result.registration = error.name;
        result.violation = await Promise.race([
          violation,
          new Promise((resolve) => {
            deadline = setTimeout(() => resolve(null), 1500);
          }),
        ]);
      } finally {
        clearTimeout(deadline);
        document.removeEventListener('securitypolicyviolation', listener);
      }
      if (entry) {
        result.scopes = (await navigator.serviceWorker.getRegistrations()).map((r) => r.scope);
        result.controller = navigator.serviceWorker.controller?.scriptURL ?? null;
      }
    }
    if (!entry) {
      result.before = await workerAdmissionData();
      if (document.body.dataset.phase === 'seed' && result.before === null) {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        const marker = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
        await workerAdmissionData(marker);
      }
      result.marker = await workerAdmissionData();
    }
  } catch (error) {
    result.error = String(error);
  }
  window.c09Store = result;
})();
