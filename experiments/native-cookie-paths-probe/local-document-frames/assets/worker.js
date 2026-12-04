if (typeof self.postMessage === 'function') {
  self.postMessage('local-frame-worker');
} else {
  self.onconnect = (event) => {
    event.ports[0].postMessage('local-frame-shared-worker');
  };
}
