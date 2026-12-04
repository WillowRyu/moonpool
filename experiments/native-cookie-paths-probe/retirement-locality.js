(() => {
  const url = new URL(location.href);
  const role = url.searchParams.get('role');
  const path = new URL('.', url).pathname;
  const instance = crypto.randomUUID();
  const observations = new Map();

  async function capture(phase, ordinal) {
    const beforeCookies = document.cookie;
    document.cookie = `mp_c10_${phase}=fixture-${role}; Path=${path}; Secure; SameSite=Lax`;
    const immediateCookies = document.cookie;
    const receipt = new URL('receipt', url);
    receipt.search = new URLSearchParams({ role, phase });
    const status = await fetch(receipt, { cache: 'no-store', credentials: 'same-origin' }).then(
      (response) => response.status,
      () => 0,
    );
    const afterCookies = document.cookie;
    return { instance, ordinal, beforeCookies, immediateCookies, afterCookies, status };
  }

  window.c10Control = {
    observe(phase) {
      if (!observations.has(phase)) {
        observations.set(phase, null);
        void capture(phase, observations.size).then((sample) => observations.set(phase, sample));
      }
      return observations.get(phase);
    },
  };
})();
