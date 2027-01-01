// T54: what a hostile mini app does to its host. It first takes its own client apart, so that nothing counts its calls
// any more and any text can take the place of one. The library's script in the page stays, because no page gets around it.
window.__t54 = (() => {
  /** What the client sends next, instead of its own text. */
  let own = null;
  const takeApart = async (client) => {
    const { set } = Map.prototype;
    Map.prototype.set = function (key, value) {
      // What the client keeps for a call leads to the limits for all calls.
      if (value?.group) {
        value.group.most.requests = Number.POSITIVE_INFINITY;
        value.group.most.units = Number.POSITIVE_INFINITY;
      }
      return Reflect.apply(set, this, [key, value]);
    };
    const { join } = Array.prototype;
    Array.prototype.join = function (separator) {
      const text = own ?? Reflect.apply(join, this, [separator]);
      own = null;
      return text;
    };
    // The client looks at a limit before it keeps anything for a call. So one call for each limit goes ahead.
    await client.call('portal.ping');
    await client.call('storage.delete', { key: 'k' });
  };

  const pause = (milliseconds) =>
    new Promise((resolve) => {
      setTimeout(resolve, milliseconds);
    });
  const nobody = () => {};
  /** With `null`, a text that the client has made. */
  const send = (client, text) => {
    own = text;
    client.call('portal.ping').catch(nobody);
  };
  /** With `parts`, an address and header fields of which a program makes much more than they are. */
  const post = (client, url, units, parts) =>
    client.call('http.request', {
      url: parts ? url + 'a/'.repeat(4_000) : url,
      method: 'POST',
      headers: parts
        ? Object.fromEntries(Array.from({ length: 1_700 }, (_, n) => [`h${n}`, '']))
        : {},
      body: '\uac00'.repeat(units),
    });

  /** Makes each of the `calls` six at a time and again and again until `end`, and counts what came back. Their params take turns. */
  const again = async (client, calls, end) => {
    const seen = { failed: 0 };
    const ask = async (name, method, params) => {
      while (performance.now() < end) {
        await client.call(method, params).then(
          () => {
            seen[name] += 1;
          },
          () => {
            seen.failed += 1;
          },
        );
      }
    };
    await Promise.all(
      Object.entries(calls).flatMap(([name, [method, ...params]]) => {
        seen[name] = 0;
        return Array.from({ length: 6 }, (_, n) => ask(name, method, params[n % params.length]));
      }),
    );
    return seen;
  };

  return {
    takeApart,
    send,
    post,

    /** Each call in turn, until the time is over. Says how long they took. */
    async ping(client, seconds) {
      const times = [];
      for (
        const end = performance.now() + seconds * 1000;
        performance.now() < end;
        await pause(20)
      ) {
        const start = performance.now();
        await client.call('portal.ping');
        times.push(performance.now() - start);
      }
      times.sort((one, other) => one - other);
      return { count: times.length, median: times[times.length >> 1], longest: times.at(-1) };
    },

    /** Sends `text` again and again, `atOnce` at a time and `most` times at most, without a look at any answer. */
    async flood(client, text, atOnce, most, seconds) {
      let sent = 0;
      const end = performance.now() + seconds * 1000;
      for (; performance.now() < end && sent < most; await pause(0)) {
        for (let n = 0; n < atOnce; n += 1) {
          send(client, text);
        }
        sent += atOnce;
      }
      return sent;
    },

    /**
     * All that a page can make its host hold, at the same time and again and again. Nobody answers at `silent`. So the
     * first request there takes the room of all that run, and the others fill the room of what waits. A short request to
     * `loud` and a stored value have answers that are as long as they can be.
     */
    async everything(client, { silent, loud }, { first, waiting, units, parts }, seconds) {
      const end = performance.now() + seconds * 1000;
      post(client, silent, first).catch(nobody);
      for (let n = 0; n < waiting; n += 1) {
        post(client, silent, units, parts).catch(nobody);
      }
      const calls = {
        answers: ['http.request', { url: loud }],
        values: ['storage.get', { key: 'large' }],
      };
      return again(client, calls, end);
    },

    /**
     * Reads the longest cookies that a domain can have, which also have the path of their address. Meanwhile responses
     * of `other` bring tens of thousands of cookies each, or as many of something else that a header can have.
     */
    async cookies(client, { service, other }, seconds) {
      const url = `${service}/${'p'.repeat(8_000)}/?case=load&step=`;
      for (const part of [0, 1, 2]) {
        await client.call('http.request', { url: `${url}cookies-${part}` });
      }
      const calls = {
        answers: [
          'http.request',
          ...['cookies', 'attributes', 'fields', 'codings'].map((many) => ({
            url: `${other}/?case=load&step=many-${many}`,
          })),
        ],
        values: ['cookies.get', { url }],
      };
      const seen = await again(client, calls, performance.now() + seconds * 1000);
      const { cookies } = await client.call('cookies.get', { url });
      return { ...seen, cookies: cookies.length, units: JSON.stringify(cookies).length };
    },

    /** One text after the other, each with 1.4 million empty objects. That is what a kernel needs the most memory for. */
    async objects(client, seconds) {
      const value = `[${'{},'.repeat(1_398_000)}{}]`;
      const end = performance.now() + seconds * 1000;
      let answers = 0;
      for (let id = 1_000_000_000; performance.now() < end; id += 1) {
        const frame = `"jsonrpc":"2.0","documentGeneration":"1","id":${id}`;
        send(client, `{${frame},"method":"storage.set","params":{"key":"k","value":${value}}}`);
        while (!__t40.log.at(-1).includes(`"id":${id}`)) {
          await pause(5);
        }
        answers += 1;
      }
      return { answers };
    },
  };
})();
