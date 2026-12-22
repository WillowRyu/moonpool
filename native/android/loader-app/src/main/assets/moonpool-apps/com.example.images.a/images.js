// L22-L24: the host drives these functions; each reports through window.__t38.
window.__ran = [];

const hex = (buffer) =>
  [...new Uint8Array(buffer)].map((byte) => byte.toString(16).padStart(2, '0')).join('');
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// The query is the guest's own; the host must not forward it.
const loadImage = (path, query = 'guest=secret') =>
  new Promise((resolve) => {
    const image = new Image();
    const report = (event) =>
      resolve({
        event,
        width: image.naturalWidth,
        height: image.naturalHeight,
        src: image.currentSrc || image.src,
      });
    image.onload = () => report('load');
    image.onerror = () => report('error');
    image.src = `/${path}?${query}`;
  });

const read = async (path, options) => {
  try {
    const response = await fetch(`/${path}`, options);
    const status = response.status;
    const headers = [...response.headers.keys()].sort();
    const type = response.headers.get('content-type');
    const policy = response.headers.get('content-security-policy');
    const body = await response.arrayBuffer();
    return {
      status,
      type,
      policy,
      headers,
      sha256: hex(await crypto.subtle.digest('SHA-256', body)),
    };
  } catch (error) {
    return { error: error.name };
  }
};

const embed = (tag, attributes) => {
  const element = document.createElement(tag);
  Object.assign(element, attributes);
  document.body.append(element);
};

const run = (task) => {
  window.__t38 = null;
  task().then(
    (result) => {
      window.__t38 = { done: true, result };
    },
    (error) => {
      window.__t38 = { done: true, result: { failure: String(error) } };
    },
  );
};

window.__images = (paths) =>
  run(async () => {
    const images = {};
    for (const path of paths) {
      images[path] = await loadImage(path);
    }
    return { origin: self.origin, images, cookie: document.cookie };
  });

// Requests the images and leaves them loading.
window.__start = (paths) => {
  for (const path of paths) {
    loadImage(path);
  }
};

window.__reads = (requests) =>
  run(async () => {
    const reads = [];
    for (const { path, options } of requests) {
      reads.push(await read(path, options));
    }
    return reads;
  });

// The same bytes as an image route and as package files, in each way a page can run them.
window.__execute = (image) =>
  run(async () => {
    const attempt = async (frame, script) => {
      window.__ran = [];
      embed('iframe', { src: frame });
      embed('object', { data: frame, type: 'text/html' });
      embed('script', { src: script });
      await pause(2000);
      return [...window.__ran].sort();
    };
    const loaded = await loadImage(image);
    return {
      image: loaded.event,
      route: await attempt(`/${image}`, `/${image}`),
      control: await attempt('/payload.html', '/payload.js'),
    };
  });

// Distinct queries keep the page's own image cache out of the measurement.
window.__race = (image, count, file) =>
  run(async () => {
    const start = performance.now();
    const since = () => Math.round(performance.now() - start);
    const slow = Array.from({ length: count }, (_, index) =>
      loadImage(image, `n=${count}-${index}`).then(({ event }) => ({ event, ms: since() })),
    );
    await pause(200);
    const local = await read(file);
    const fileMs = since();
    return { file: local.status, fileMs, images: await Promise.all(slow) };
  });

window.__t38 = { done: true, result: { origin: self.origin } };
