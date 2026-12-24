import { expect, it } from 'vitest';
import { flush } from '../../../test-support/memory-transport';
import { createNativeHostEndpoint } from '../src/native-entry';

const url = 'https://api.example.com/s';
const identity = { name: 'a', domain: 'api.example.com', path: '/', hostOnly: true };

/** Sends one granted request and tells what the mini app and the native service each saw of it. */
async function call(method: string, params: unknown) {
  const calls: unknown[] = [];
  const replies: string[] = [];
  const endpoint = createNativeHostEndpoint(
    {
      hostInfo: { name: 'fixture-host', version: '1.0.0', platform: 'android' },
      manifest: {
        manifestVersion: 1,
        id: 'com.example.notes',
        name: 'Notes',
        version: '1.0.0',
        entry: 'index.html',
        protocolVersion: '0.2',
        permissions: ['http', 'cookies'],
      },
      grantedScopes: ['http', 'cookies'],
      environment: { locale: 'en', colorScheme: 'light' },
      capabilities: {
        nativeService: {
          async invoke(_appId, _method, prepared) {
            calls.push(prepared);
            return { kind: 'denied' };
          },
        },
      },
    },
    { documentGeneration: '1', isActive: () => true, sendText: (text) => replies.push(text) },
  );
  const request = (id: number, name: string, value: unknown) =>
    JSON.stringify({ jsonrpc: '2.0', id, documentGeneration: '1', method: name, params: value });
  endpoint.receiveVerifiedText(request(1, 'portal.initialize', { protocolVersion: '0.2' }));
  endpoint.receiveVerifiedText(request(2, method, params));
  await flush();
  return { calls, code: JSON.parse(replies[1] ?? '').error?.code };
}

const refusedUrls = [
  7,
  '',
  '/s',
  'http://api.example.com/s',
  'https:api.example.com',
  'https://',
  ' https://api.example.com/s',
  // §6.5: user information and fragments.
  'https://user@api.example.com/s',
  'https://user:secret@api.example.com/s',
  'https://@api.example.com/s',
  'https://api.example.com/s#part',
  'https://api.example.com/s#',
  // §8.6: a host that some parser would turn into another one.
  'https://API.example.com/s',
  'https://a..example.com/s',
  'https://127.0.0.1./s',
  'https://127.1/s',
  'https://0x7f.0.0.1/s',
  'https://010.0.0.1/s',
  'https://256.0.0.1/s',
  'https://%6cocalhost/s',
  'https://\uff4cocalhost/s',
  'https://lo\u00adcalhost/s',
  'https://[::ffff:127.0.0.1]/s',
  'https://[::ffff:7f00:1]/s',
  'https://[::1/s',
  'https://api.example.com:0/s',
  'https://api.example.com:65536/s',
  'https://api.example.com:9999999999999999999999/s',
  // Text that a client would have to change before sending.
  'https://api.example.com/a b',
  'https://api.example.com/a\\b',
  'https://api.example.com/\u0001',
  'https://api.example.com/%zz',
  'https://api.example.com/\ud800',
];

const refused: [method: string, params: unknown][] = [
  ...['http.request', 'cookies.get'].flatMap((method) =>
    refusedUrls.map((target): [string, unknown] => [method, { url: target }]),
  ),
  ['cookies.set', { url: 'http://api.example.com/s', name: 'a', value: '1' }],
  ['cookies.delete', { ...identity, url: 'http://api.example.com/s' }],

  ['http.request', undefined],
  ['http.request', {}],
  ['http.request', [url]],
  // A mini app cannot name its app, its origin or its context (§8.7).
  ['http.request', { url, app: 'com.example.other' }],
  ['http.request', { url, sameSite: 'strict' }],
  ['http.request', { url, method: 'TRACE' }],
  ['http.request', { url, method: 'get' }],
  ['http.request', { url, method: null }],
  ['http.request', { url, credentials: 'same-origin' }],
  ['http.request', { url, credentials: null }],
  ['http.request', { url, body: 'x' }],
  ['http.request', { url, method: 'GET', body: '' }],
  ['http.request', { url, method: 'HEAD', body: 'x' }],
  ['http.request', { url, method: 'POST', body: 1 }],
  ['http.request', { url, method: 'POST', body: null }],
  ['http.request', { url, method: 'POST', body: '\ud800' }],
  ['http.request', { url, headers: null }],
  ['http.request', { url, headers: ['a'] }],
  ['http.request', { url, headers: { a: 1 } }],
  ['http.request', { url, headers: { '': 'x' } }],
  ['http.request', { url, headers: { 'a b': 'x' } }],
  ['http.request', { url, headers: { 'a:': 'x' } }],
  ['http.request', { url, headers: { 'a\r\nb': 'x' } }],
  ['http.request', { url, headers: { a: 'x\r\nb: y' } }],
  ['http.request', { url, headers: { a: '\u00e9' } }],
  ['http.request', { url, headers: { a: '\u0000' } }],
  ['http.request', { url, headers: { Accept: 'x', accept: 'y' } }],
  ...[
    ...['Cookie', 'cookie2', 'HOST', 'Origin', 'Content-Length', 'Transfer-Encoding'],
    ...['Connection', 'TE', 'Upgrade', 'Keep-Alive', 'Sec-Fetch-Site', 'Proxy-Authorization'],
  ].map((name): [string, unknown] => ['http.request', { url, headers: { [name]: 'x' } }]),

  ['http.resetSession', { app: 'com.example.other' }],

  ['cookies.get', { url, name: 'a' }],
  ['cookies.set', { url, name: 'a' }],
  ['cookies.set', { url, value: '1' }],
  ['cookies.set', { url, name: '', value: '1' }],
  ['cookies.set', { url, name: 'a b', value: '1' }],
  ['cookies.set', { url, name: 'a=b', value: '1' }],
  ['cookies.set', { url, name: 'a', value: '1; b=2' }],
  ['cookies.set', { url, name: 'a', value: '"1"' }],
  ['cookies.set', { url, name: 'a', value: '1,2' }],
  ['cookies.set', { url, name: 'a', value: '\u00e9' }],
  ['cookies.set', { url, name: 'a', value: '1', path: 's' }],
  ['cookies.set', { url, name: 'a', value: '1', path: '/a;b' }],
  ['cookies.set', { url, name: 'a', value: '1', path: '/\u007f' }],
  ['cookies.set', { url, name: 'a', value: '1', maxAge: 1.5 }],
  ['cookies.set', { url, name: 'a', value: '1', maxAge: '60' }],
  ['cookies.set', { url, name: 'a', value: '1', maxAge: null }],
  ['cookies.set', { url, name: 'a', value: '1', maxAge: 2 ** 53 }],
  ['cookies.set', { url, name: 'a', value: '1', domain: 'example.com' }],
  ['cookies.set', { url, name: 'a', value: '1', httpOnly: true }],
  // C04 D6: a script cannot plant a prefixed cookie.
  ['cookies.set', { url, name: '__Host-a', value: '1' }],
  ['cookies.set', { url, name: '__SECURE-a', value: '1' }],

  ...Object.keys(identity).map((member): [string, unknown] => [
    'cookies.delete',
    { url, ...identity, [member]: undefined },
  ]),
  ['cookies.delete', { url, ...identity, domain: 'API.example.com' }],
  ['cookies.delete', { url, ...identity, domain: '' }],
  ['cookies.delete', { url, ...identity, hostOnly: 'true' }],
  ['cookies.delete', { url, ...identity, path: 's' }],
  ['cookies.delete', { url, ...identity, value: '1' }],
];

it.each(refused)(
  'SPEC §6.5: %s refuses %j before the native service hears of it',
  async (method, params) => {
    expect(await call(method, params)).toEqual({ calls: [], code: -32602 });
  },
);

const accepted: [method: string, params: unknown, prepared: unknown][] = [
  ['http.request', { url }, { url, method: 'GET', credentials: 'include' }],
  [
    'http.request',
    {
      url: 'HTTPS://[2001:db8::1]:9443/%2F..?q=%20|"\u{1f600}',
      method: 'DELETE',
      credentials: 'omit',
      headers: { Authorization: ' Bearer x\t', 'x-Empty': '', "!#$%&'*+-.^_`|~1aZ": '\t~' },
      body: '\u0000\u{1f600}',
    },
    {
      url: 'HTTPS://[2001:db8::1]:9443/%2F..?q=%20|"\u{1f600}',
      method: 'DELETE',
      credentials: 'omit',
      headers: { authorization: 'Bearer x', 'x-empty': '', "!#$%&'*+-.^_`|~1az": '~' },
      body: '\u0000\u{1f600}',
    },
  ],
  ...['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'].map(
    (method): [string, unknown, unknown] => [
      'http.request',
      { url, method },
      { url, method, credentials: 'include' },
    ],
  ),
  ['http.resetSession', undefined, {}],
  ['http.resetSession', {}, {}],
  ['cookies.get', { url: 'https://localhost.:65535' }, { url: 'https://localhost.:65535' }],
  ['cookies.set', { url, name: 'a', value: '' }, { url, name: 'a', value: '', path: '/' }],
  [
    'cookies.set',
    { url, name: 'a', value: '1', path: '/ ~', maxAge: -1 },
    { url, name: 'a', value: '1', path: '/ ~', maxAge: -1 },
  ],
  ['cookies.delete', { url, ...identity }, { url, ...identity }],
  // What a script may not write, it may still ask to delete: the jar decides on protected cookies.
  [
    'cookies.delete',
    { url, ...identity, name: '__Host-a', domain: '[::1]' },
    { url, ...identity, name: '__Host-a', domain: '[::1]' },
  ],
];

it.each(accepted)('SPEC §6.5: %s passes %j on', async (method, params, prepared) => {
  expect(await call(method, params)).toEqual({ calls: [prepared], code: -32000 });
});

it('C04 D1: a script cookie has the size limits of a received one', async () => {
  const cookie = (value: number, path: number) => ({
    url,
    name: 'sid',
    value: 'v'.repeat(value),
    path: '/'.padEnd(path, 'p'),
  });
  // 4096 octets for the name and the value together, 1024 for the path.
  const largest = cookie(4093, 1024);
  expect(await call('cookies.set', largest)).toEqual({ calls: [largest], code: -32000 });
  expect(await call('cookies.set', cookie(4094, 1))).toEqual({ calls: [], code: -32602 });
  expect(await call('cookies.set', cookie(1, 1025))).toEqual({ calls: [], code: -32602 });
});

it('SPEC §4.8: a body of 2 MiB passes on when its text is much longer', async () => {
  const params = {
    url,
    method: 'POST',
    credentials: 'omit',
    body: '\u0001'.repeat(2 * 1024 * 1024),
  };
  const { calls, code } = await call('http.request', params);
  expect(code).toBe(-32000);
  expect(calls).toEqual([params]);
});

/** Whether the call passes the kernel's check. The native service of these tests denies everything. */
async function passes(method: string, params: unknown) {
  const { calls, code } = await call(method, params);
  expect(code).toBe(calls.length === 1 ? -32000 : -32602);
  return calls.length === 1;
}

it.each([
  ['http.request', {}],
  ['cookies.get', {}],
  ['cookies.set', { name: 'a', value: '1' }],
  ['cookies.delete', identity],
])(
  'ADR 0046: %s takes a URL of 8192 characters and none that is longer',
  async (method, others) => {
    expect(await passes(method, { ...others, url: url.padEnd(8192, 'a') })).toBe(true);
    expect(await passes(method, { ...others, url: url.padEnd(8193, 'a') })).toBe(false);
  },
);

it('ADR 0046: header fields take up to 64 KiB, with 32 octets for each besides its text', async () => {
  const request = (headers: Record<string, string>) => passes('http.request', { url, headers });
  const longest = 65536 - ('Accept'.length + '*/*'.length + 32) - ('x'.length + 32);
  expect(await request({ Accept: '*/*', x: 'v'.repeat(longest) })).toBe(true);
  expect(await request({ Accept: '*/*', x: 'v'.repeat(longest + 1) })).toBe(false);
  // Each of these counts 37 octets.
  const empty = (count: number) =>
    Object.fromEntries(Array.from({ length: count }, (_, index) => [`x${1000 + index}`, '']));
  expect(await request(empty(1771))).toBe(true);
  expect(await request(empty(1772))).toBe(false);
});

it('SPEC §6.5: a header value loses the white space at its ends in linear time', async () => {
  const value = `a${' \t'.repeat(32_000)}b`;
  const request = { url, method: 'GET', credentials: 'omit' };
  expect(await call('http.request', { ...request, headers: { a: `\t ${value} \t` } })).toEqual({
    calls: [{ ...request, headers: { a: value } }],
    code: -32000,
  });
}, 1000);
