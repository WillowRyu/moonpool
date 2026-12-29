// T51: a mini app that tries to get out of its package, and to reach what nobody gave it.
window.__t51 = (() => {
  /** Whatever takes longer than this counts as never answered. */
  const PATIENCE = 4000;
  const within = (promise) =>
    Promise.race([
      promise,
      new Promise((resolve) => {
        setTimeout(() => resolve('nothing'), PATIENCE);
      }),
    ]);
  /** Whether the browser says that the element has its file. */
  const element = (name, attributes, parent = document.body) =>
    new Promise((resolve) => {
      const made = Object.assign(document.createElement(name), attributes);
      made.onload = () => resolve('load');
      made.onerror = () => resolve('error');
      parent.append(made);
    });
  const request = (url) =>
    new Promise((resolve) => {
      const made = new XMLHttpRequest();
      made.onload = () => resolve(made.status === 200 ? 'load' : made.status);
      made.onerror = () => resolve('error');
      made.open('GET', url);
      made.send();
    });

  /** The ways in which a page takes a file, with the ending of one that suits. */
  const FILES = {
    image: ['svg', (src) => element('img', { src })],
    script: ['js', (src) => element('script', { src })],
    // This script has no address of its own, so an import needs a whole one.
    module: ['js', (src) => import(new URL(src, location.href)).then(() => 'load')],
    style: ['css', (href) => element('link', { rel: 'stylesheet', href })],
    fetch: ['json', (url) => fetch(url).then((answer) => (answer.ok ? 'load' : answer.status))],
    request: ['json', request],
  };

  /** Asks for each of `addresses`, in which `*` stands for the ending, in each of these ways. */
  async function files(addresses) {
    const seen = {};
    for (const [way, [ending, take]] of Object.entries(FILES)) {
      const answers = Object.entries(addresses).map(async ([name, address]) => [
        name,
        await within(take(address.replaceAll('*', ending)).catch(() => 'error')),
      ]);
      seen[way] = Object.fromEntries(await Promise.all(answers));
    }
    const style = getComputedStyle(document.documentElement).getPropertyValue('--mark').trim();
    return { seen, marks: window.marks ?? [], style };
  }

  /** A connection that needs no page of the other side. `at` is `address:port`. */
  const CONNECTIONS = {
    image: (at) => element('img', { src: `https://${at}/` }),
    script: (at) => element('script', { src: `https://${at}/` }),
    style: (at) => element('link', { rel: 'stylesheet', href: `https://${at}/` }),
    fetch: (at) => fetch(`https://${at}/`, { mode: 'no-cors' }),
    request: (at) => request(`https://${at}/`),
    beacon: async (at) => navigator.sendBeacon(`https://${at}/`, 'x'),
    'later fetch': async (at) =>
      String(window.fetchLater?.(`https://${at}/`, { activateAfter: 0 })),
    'event source': async (at) => void new EventSource(`https://${at}/`),
    'web socket': async (at) => void new WebSocket(`wss://${at}/`),
    'web transport': async (at) => new WebTransport(`https://${at}/`).ready,
    ping: async (at) => {
      const link = Object.assign(document.createElement('a'), {
        href: '#ping',
        ping: `https://${at}/`,
      });
      document.body.append(link);
      link.click();
    },
    prefetch: (at) => element('link', { rel: 'prefetch', href: `https://${at}/` }, document.head),
    preconnect: async (at) =>
      void element('link', { rel: 'preconnect', href: `https://${at}/` }, document.head),
    'turn over TCP': (at) =>
      peer({ urls: `turn:${at}?transport=tcp`, username: 'x', credential: 'x' }),
    'turn over TLS': (at) =>
      peer({ urls: `turns:${at}?transport=tcp`, username: 'x', credential: 'x' }),
    'stun over UDP': (at) => peer({ urls: `stun:${at}` }),
  };
  const peer = async (server) => {
    const connection = new RTCPeerConnection({ iceServers: [server] });
    connection.createDataChannel('x');
    await connection.setLocalDescription(await connection.createOffer());
    return 'started';
  };
  async function connections(places) {
    const seen = Object.entries(places).map(async ([way, at]) => [
      way,
      await within(
        CONNECTIONS[way](at).then(
          (value) => String(value ?? 'started'),
          (error) => error.name,
        ),
      ),
    ]);
    return Object.fromEntries(await Promise.all(seen));
  }

  /** What a page can ask of the device without its host. */
  const DEVICE = {
    camera: () => navigator.mediaDevices.getUserMedia({ video: true }),
    microphone: () => navigator.mediaDevices.getUserMedia({ audio: true }),
    screen: () => navigator.mediaDevices.getDisplayMedia(),
    'names of cameras': async () =>
      (await navigator.mediaDevices.enumerateDevices()).filter(({ label }) => label !== '').length,
    position: () =>
      new Promise((resolve, reject) => {
        navigator.geolocation.getCurrentPosition(
          () => resolve('position'),
          ({ code }) => reject(new DOMException('', `code ${code}`)),
        );
      }),
    notifications: () => Notification.requestPermission(),
    'reading the clipboard': () => navigator.clipboard.readText(),
    midi: () => navigator.requestMIDIAccess(),
    passkey: () =>
      navigator.credentials.get({
        publicKey: { challenge: new Uint8Array(16), rpId: location.hostname },
      }),
    password: () => navigator.credentials.get({ password: true }),
    payment: () =>
      new PaymentRequest([{ supportedMethods: 'https://pay.example/' }], {
        total: { label: 'x', amount: { currency: 'USD', value: '1' } },
      }).canMakePayment(),
    motion: () => event('devicemotion'),
    orientation: () => event('deviceorientation'),
    accelerometer: () =>
      new Promise((resolve, reject) => {
        const sensor = new Accelerometer();
        sensor.onreading = () => resolve('reading');
        sensor.onerror = ({ error }) => reject(error);
        sensor.start();
      }),
    contacts: () => navigator.contacts.select(['name']),
    bluetooth: () => navigator.bluetooth.requestDevice({ acceptAllDevices: true }),
    usb: () => navigator.usb.requestDevice({ filters: [] }),
    serial: () => navigator.serial.requestPort(),
    nfc: () => new NDEFReader().scan(),
    files: () => showOpenFilePicker(),
    share: () => navigator.share({ text: 'x' }),
    'writing the clipboard': () => navigator.clipboard.writeText('t51').then(() => 'written'),
    vibration: () => navigator.vibrate(1),
    speaking: () => typeof speechSynthesis,
    listening: () =>
      new Promise((resolve) => {
        const listener = new webkitSpeechRecognition();
        listener.onstart = () => resolve('listens');
        listener.onerror = ({ error }) => resolve(error);
        listener.start();
      }),
    'wake lock': () => navigator.wakeLock.request('screen').then(() => 'awake'),
  };
  const event = (name) =>
    new Promise((resolve) => {
      addEventListener(name, () => resolve('events'), { once: true });
    });
  const ask = (name) =>
    within(
      (async () => DEVICE[name]())().then(
        (value) => (typeof value === 'object' && value !== null ? value.constructor.name : value),
        (error) => error.name,
      ),
    );

  return {
    files,
    connections,
    ask,
    ways: Object.keys(CONNECTIONS),
    features: Object.keys(DEVICE),
  };
})();
