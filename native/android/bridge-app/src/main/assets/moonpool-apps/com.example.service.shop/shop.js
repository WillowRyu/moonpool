// An app that kept its login in a cookie of the browser. The host now sends its requests and keeps its cookies.
// The parts marked "Before" are all that had to change.

/** The query tells the test service which of its answers is meant. */
const address = (service, path, step) => `${service}${path}?case=C12-shop&step=${step}`;

async function shop(service) {
  const client = await window.moonpool.connect();
  await client.initialize();
  const answers = {};

  /** Before: `fetch(url, { credentials: 'include', ...options })`, which followed redirects by itself. */
  async function request(step, path, options) {
    const answer = await client.call('http.request', {
      url: address(service, path, step),
      ...options,
    });
    answers[step] = answer;
    const { status, headers, bodyText } = answer;
    return {
      ok: status >= 200 && status < 300,
      status,
      location: headers.location,
      json: () => JSON.parse(bodyText),
    };
  }

  await request('login', '/login', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ user: '민아' }),
  });
  const { name } = (await request('profile', '/profile')).json();
  const missing = await request('missing', '/orders/7');
  const moved = await request('moved', '/cart');
  const basket = await request('basket', moved.location);

  const browser = await inBrowser(service);
  // An image of the service is loaded as before, but only one that the host has registered, and without a login.
  const picture = new Image();
  picture.src = 'picture.gif';
  await picture.decode();

  // Before: `document.cookie = 'theme=dark; Path=/'`.
  await client.call('cookies.set', { url: service, name: 'theme', value: 'dark' });
  const { cookies } = await client.call('cookies.get', { url: service });
  await request('themed', '/profile');

  // Before: a request to the service, which let the cookie expire. An app may still send that one first.
  await client.call('http.resetSession');
  const signedOut = await request('signedOut', '/profile');
  return {
    answers,
    app: {
      name,
      missing: missing.json().error,
      basket: basket.json(),
      signedOut: signedOut.status,
    },
    browser,
    picture: [picture.naturalWidth, picture.naturalHeight],
    cookies,
  };
}

/** What the app did in a browser. In a Portal none of it reaches the service or the cookies of the app. */
async function inBrowser(service) {
  document.cookie = 'theme=light; Path=/';
  const { get, set } = Object.getOwnPropertyDescriptor(Document.prototype, 'cookie');
  set.call(document, 'theme=light; Path=/');
  const fetched = await fetch(address(service, '/profile', 'fetch'), {
    credentials: 'include',
  }).then(
    () => 'answered',
    (error) => error.name,
  );
  const xhr = await new Promise((resolve) => {
    const request = new XMLHttpRequest();
    request.onload = () => resolve('answered');
    request.onerror = () => resolve('error');
    request.open('GET', address(service, '/profile', 'xhr'));
    request.withCredentials = true;
    request.send();
  });
  navigator.sendBeacon(address(service, '/profile', 'beacon'));
  const worker = await new Promise((resolve) => {
    const created = new Worker('worker.js', { name: address(service, '/profile', 'worker') });
    created.onmessage = () => resolve('ran');
    created.onerror = () => resolve('error');
  });
  return { cookie: document.cookie, prototype: get.call(document), fetched, xhr, worker };
}

// The test starts the app, because the service has another port in every run.
window.startShop = (service) =>
  shop(service).then(
    (value) => {
      window.t42page = { value };
    },
    (error) => {
      window.t42page = { error: `${error.name} ${error.code} ${error.message}` };
    },
  );
