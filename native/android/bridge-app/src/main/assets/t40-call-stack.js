// G03: a hostile page that looks for the channel on the call stack. It changes every function of JavaScript, so that
// the library's own calls of them tell it who calls, with which arguments and on which object. `__onCallStack` has all
// that it was given. guest-adapter.test.mjs runs this too.
(() => {
  const { apply, construct, ownKeys, getOwnPropertyDescriptor, defineProperty } = Reflect;
  const PageError = Error;
  const found = new Set();
  let looking = false;
  function look(patched) {
    if (looking) {
      return;
    }
    looking = true;
    found.add(patched.caller).add(patched.arguments);
    PageError.prepareStackTrace = (_, sites) => sites;
    for (const site of new PageError().stack) {
      found.add(site.getThis()).add(site.getFunction());
    }
    delete PageError.prepareStackTrace;
    looking = false;
  }
  const names = 'Object Function Array String Number RegExp Promise Map Set JSON'.split(' ');
  for (const owner of names.flatMap((name) => [globalThis[name], globalThis[name].prototype])) {
    for (const key of owner === undefined ? [] : ownKeys(owner)) {
      const { value, configurable } = getOwnPropertyDescriptor(owner, key);
      if (typeof value !== 'function' || !configurable || key === 'constructor') {
        continue;
      }
      defineProperty(owner, key, {
        configurable: true,
        writable: true,
        value: function patched(...given) {
          look(patched);
          return new.target ? construct(value, given) : apply(value, this, given);
        },
      });
    }
  }
  globalThis.__onCallStack = found;
})();
