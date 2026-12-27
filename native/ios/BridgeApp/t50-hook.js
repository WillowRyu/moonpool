// T50 uses the page script of T49. That takes its samples from the test script of T40, and puts `/mark` into a
// cache, which only takes addresses with `http` or `https`. The pages of iOS have another scheme.
window.__t40 = window.__t41;
for (const name of ['put', 'match']) {
  const own = Cache.prototype[name];
  Cache.prototype[name] = function (path, ...rest) {
    return own.call(this, `https://cache.invalid${path}`, ...rest);
  };
}
