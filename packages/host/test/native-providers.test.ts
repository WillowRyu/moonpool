import { describe, expect, it, vi } from 'vitest';
import { flush } from '../../../test-support/memory-transport';
import {
  createNativeHostEndpoint,
  createNativeProviders,
  type NativeAnswer,
  type NativeProviderCall,
  parseNativeHostConfig,
} from '../src/native-entry';

const manifest = {
  manifestVersion: 1,
  id: 'com.example.notes',
  name: 'Notes',
  version: '1.0.0',
  entry: 'index.html',
  protocolVersion: '0.2',
  permissions: ['profile', 'storage'],
};
const host = {
  hostInfo: { name: 'fixture-host', version: '1.0.0', platform: 'android' },
  grantedScopes: ['profile'],
  environment: { locale: 'en', colorScheme: 'light' },
};

/** A mini app that has initialized on a host whose native side answers with `call`. */
function connect(call: NativeProviderCall) {
  const received: unknown[] = [];
  const permissions = ['profile', 'storage', 'http', 'cookies'];
  const endpoint = createNativeHostEndpoint(
    {
      ...parseNativeHostConfig(JSON.stringify({ ...host, manifest: { ...manifest, permissions } })),
      grantedScopes: permissions,
      capabilities: createNativeProviders(['profile', 'storage', 'nativeService'], call),
    },
    {
      documentGeneration: '1',
      isActive: () => true,
      sendText: (text) => received.push(JSON.parse(text)),
    },
  );
  let id = 0;
  const send = (method: string, params: object) => {
    id += 1;
    endpoint.receiveVerifiedText(
      JSON.stringify({ jsonrpc: '2.0', id, documentGeneration: '1', method, params }),
    );
  };
  send('portal.initialize', { protocolVersion: '0.2' });
  received.pop();
  return { received, send };
}

/** A native side that records each call and answers with the given text. */
function native(answer: string) {
  const calls: [string, readonly string[]][] = [];
  const call = async (method: string, args: readonly string[]) => {
    calls.push([method, args]);
    return answer;
  };
  const providers = createNativeProviders(['profile', 'storage', 'nativeService'], call);
  const { profile, storage, nativeService } = providers;
  if (profile === undefined || storage === undefined || nativeService === undefined) {
    throw new Error('all three providers were asked for');
  }
  return { calls, profile, storage, nativeService };
}

it('SPEC §7: the whole manifest is checked before the configuration can be used', () => {
  expect(parseNativeHostConfig(JSON.stringify({ ...host, manifest }))).toEqual({
    ...host,
    manifest,
  });
  for (const [field, value] of [
    ['name', ''],
    ['version', '1'],
    ['entry', '../index.html'],
    ['permissions', ['profile', 'camera']],
    ['permissions', undefined],
  ] as const) {
    const text = JSON.stringify({ ...host, manifest: { ...manifest, [field]: value } });
    expect(() => parseNativeHostConfig(text)).toThrow(
      expect.objectContaining({ name: 'ManifestError', field }),
    );
  }
  expect(() => parseNativeHostConfig(JSON.stringify(host))).toThrow(
    expect.objectContaining({ name: 'ManifestError', field: 'json' }),
  );
});

it('SPEC §7: members the manifest does not define do not reach the kernel', () => {
  const text = JSON.stringify({ ...host, manifest: { ...manifest, grantedScopes: ['storage'] } });
  expect(parseNativeHostConfig(text).manifest).toEqual(manifest);
});

it('SPEC §4.4: only the providers the native host has are there', () => {
  const call = async () => 'null';
  for (const provided of [[], ['profile'], ['storage'], ['nativeService']]) {
    expect(Object.keys(createNativeProviders(provided, call))).toEqual(provided);
  }
  expect(() => createNativeProviders(['camera'], call)).toThrow(TypeError);
});

it('calls leave as strings and never name an app', async () => {
  const { calls, profile, storage } = native('');
  await expect(storage.get('com.example.other', 'key \ud800')).rejects.toThrow(TypeError);
  await storage.set('com.example.other', '', { zero: -0, half: '\udc00', list: [null] });
  await storage.delete('com.example.other', '__proto__');
  await expect(profile.get()).rejects.toThrow(TypeError);

  expect(calls).toEqual([
    ['storage.get', ['key \ud800']],
    ['storage.set', ['', '{"zero":-0,"half":"\\udc00","list":[null]}']],
    ['storage.delete', ['__proto__']],
    ['profile.get', []],
  ]);
});

it('SPEC §4.8: a stored value comes back exactly', async () => {
  for (const [text, value] of [
    ['null', null],
    ['false', false],
    ['""', ''],
    ['-0', -0],
    ['{"half":"\\udc00","nested":[{"none":null}]}', { half: '\udc00', nested: [{ none: null }] }],
  ] as const) {
    expect(await native(text).storage.get('com.example.notes', 'key')).toStrictEqual(value);
  }
});

it('an answer that is not one JSON value is a provider failure', async () => {
  for (const text of ['', '{', '{"a":1,"a":2}', '1 2']) {
    await expect(native(text).storage.get('com.example.notes', 'key')).rejects.toThrow(
      'invalid native provider answer',
    );
  }
});

it('a profile has only its public fields, each a string', async () => {
  expect(await native('{"displayName":"Jane"}').profile.get()).toStrictEqual({
    displayName: 'Jane',
  });
  expect(
    await native('{"displayName":"Jane","avatarUrl":"/a.png","token":"secret"}').profile.get(),
  ).toStrictEqual({ displayName: 'Jane', avatarUrl: '/a.png' });
  for (const text of [
    'null',
    '[]',
    '{}',
    '{"displayName":1}',
    '{"displayName":"J","avatarUrl":null}',
  ]) {
    await expect(native(text).profile.get()).rejects.toThrow('invalid native provider answer');
  }
});

const changes = [
  ['storage.set', { key: 'key', value: 1 }],
  ['storage.delete', { key: 'key' }],
] as const;

it.each(changes)('SPEC §6.3: %s ends when the native side says so', async (method, params) => {
  let finish: (text: string) => void = () => {};
  const replies = connect(() => {
    return new Promise((resolve) => {
      finish = resolve;
    });
  });
  replies.send(method, params);
  await flush();
  expect(replies.received).toEqual([]);
  finish('');
  await flush();
  expect(replies.received).toMatchObject([{ id: 2, result: {} }]);
});

it.each(changes)('SPEC §6.3: %s says that there is no room', async (method, params) => {
  const diagnostics = vi.spyOn(globalThis, 'queueMicrotask').mockImplementation(() => {});
  const replies = connect(async () => 'storageFull');
  replies.send(method, params);
  await flush();
  // It is an answer and no failure of the host.
  expect(diagnostics).not.toHaveBeenCalled();
  diagnostics.mockRestore();

  expect(replies.received).toMatchObject([
    { id: 2, error: { code: -32007, data: { reason: 'storageFull' } } },
  ]);
});

it.each(changes)('an unknown answer to %s is a provider failure', async (method, params) => {
  for (const text of ['null', 'full', '{}']) {
    const diagnostics = vi.spyOn(globalThis, 'queueMicrotask').mockImplementation(() => {});
    const replies = connect(async () => text);
    replies.send(method, params);
    await flush();
    expect(diagnostics).toHaveBeenCalledOnce();
    diagnostics.mockRestore();

    expect(replies.received).toMatchObject([{ id: 2, error: { code: -32603 } }]);
  }
});

const mebibyte = 1024 * 1024;

// Each value is `count` times the text, between two quotes. Each key has one unit unless it says otherwise.
it.each([
  ['ASCII', 'a', 1, 'k'],
  ['a letter of three octets', '한', 3, 'k'],
  ['a pair of surrogates', '😀', 4, 'k'],
  ['what JSON escapes with a letter', '"', 2, 'k'],
  ['what JSON escapes with a number', '\u0001', 6, 'k'],
  ['half of a pair', '\udc00', 6, 'k'],
  ['a long key', 'a', 1, '한'.repeat(1000)],
] as const)('ADR 0053: an entry of %s may have 1 MiB', async (_, text, octets, key) => {
  const room = mebibyte - 2 * key.length - 2;
  const count = Math.floor(room / octets);
  const rest = 'a'.repeat(room - count * octets);
  const calls: string[] = [];
  const replies = connect(async (method) => {
    calls.push(method);
    return '';
  });
  replies.send('storage.set', { key, value: text.repeat(count) + rest });
  replies.send('storage.set', { key, value: `${text.repeat(count) + rest}a` });
  await flush();

  expect(replies.received).toMatchObject([
    { id: 3, error: { code: -32602 } },
    { id: 2, result: {} },
  ]);
  expect(calls).toEqual(['storage.set']);
});

it.each([
  ['ASCII', 'k'],
  ['halves of pairs', '\ud800'],
])('ADR 0063: nobody looks for a key of %s that no entry can have', async (_, unit) => {
  const calls: number[] = [];
  const replies = connect(async (method, [key]) => {
    calls.push(key?.length ?? 0);
    return method === 'storage.get' ? '1' : '';
  });
  // An entry has two octets for each unit of its key, and its value has one at least.
  const longest = mebibyte / 2 - 1;
  for (const key of [unit.repeat(longest), unit.repeat(longest + 1)]) {
    replies.send('storage.get', { key });
    replies.send('storage.delete', { key });
    replies.send('storage.set', { key, value: 1 });
    await flush();
  }

  expect(calls).toEqual([longest, longest, longest]);
  expect(replies.received).toMatchObject([
    { id: 2, result: { value: 1 } },
    { id: 3, result: {} },
    { id: 4, result: {} },
    { id: 5, result: { value: null } },
    { id: 6, result: {} },
    { id: 7, error: { code: -32602 } },
  ]);
});

const url = 'https://api.example.com/s';
const impossibleKey = 'k'.repeat(mebibyte / 2);

describe('SPEC §4.8.1: a native host gives the kernel one text at a time and knows what belongs to it', () => {
  it.each([
    ['profile.get', {}],
    ['storage.get', { key: 'k' }],
    ['storage.set', { key: 'k', value: 1 }],
    ['storage.delete', { key: 'k' }],
    ['http.request', { url }],
    ['http.request', { url, method: 'PUT', body: 'text' }],
    ['http.resetSession', {}],
    ['cookies.get', { url }],
    ['cookies.set', { url, name: 'a', value: 'b' }],
    ['cookies.delete', { url, name: 'a', domain: 'api.example.com', path: '/', hostOnly: true }],
  ])('%s with %o makes its one call before the kernel returns', async (method, params) => {
    const calls: string[] = [];
    const { received, send } = connect((name) => {
      calls.push(name);
      return new Promise(() => {});
    });
    send(method, params);
    expect({ calls, received }).toEqual({ calls: [method], received: [] });

    // If the call cannot leave, it is the kernel that answers, and as soon.
    const reports = vi.spyOn(globalThis, 'queueMicrotask').mockImplementation(() => {});
    const closed = connect(() => {
      throw new RangeError('too long');
    });
    closed.send(method, params);
    const atOnce = [...closed.received];
    await flush();
    const reported = reports.mock.calls.length;
    reports.mockRestore();
    expect(atOnce).toMatchObject([{ id: 2, error: { code: -32603 } }]);
    expect({ later: closed.received.length - 1, reported }).toEqual({ later: 0, reported: 1 });
  });

  it.each([
    ['portal.ping', {}],
    ['portal.close', {}],
    ['portal.other', {}],
    ['other.get', {}],
    ['profile.get', { other: 1 }],
    ['storage.get', {}],
    ['storage.get', { key: impossibleKey }],
    ['storage.set', { key: 'k', value: 'v'.repeat(mebibyte) }],
    ['storage.set', { key: impossibleKey, value: 1 }],
    ['storage.delete', {}],
    ['storage.delete', { key: impossibleKey }],
    ['http.request', { url: 'http://api.example.com/s' }],
    ['http.resetSession', { other: 1 }],
    ['cookies.get', {}],
    ['cookies.set', { url, name: 'a', value: ';' }],
    ['cookies.delete', { url, name: 'a' }],
  ])('%s is answered before the kernel returns if it needs no provider', (method, params) => {
    const { received, send } = connect(() => {
      throw new Error('nobody is asked');
    });
    send(method, params);
    expect(received).toMatchObject([{ id: 2 }]);
  });
});

it('SPEC §6.5: a service call carries its checked parameters and never names an app', async () => {
  const { calls, nativeService } = native('{"kind":"denied"}');
  const url = 'https://api.example.com/s';
  await nativeService.invoke('com.example.other', 'http.request', {
    url,
    method: 'POST',
    credentials: 'omit',
    body: '한\u0000"',
  });
  await nativeService.invoke('com.example.other', 'http.request', {
    url,
    method: 'DELETE',
    credentials: 'include',
    body: '',
  });
  await nativeService.invoke('com.example.other', 'http.request', {
    url,
    method: 'GET',
    credentials: 'include',
  });
  await nativeService.invoke('com.example.other', 'cookies.set', {
    url,
    name: 'a',
    path: '/',
    value: '',
    maxAge: -0,
  });

  // A body can be long, so it is never written as JSON.
  expect(calls).toEqual([
    ['http.request', [`{"url":"${url}","method":"POST","credentials":"omit"}`, '한\u0000"']],
    ['http.request', [`{"url":"${url}","method":"DELETE","credentials":"include"}`, '']],
    ['http.request', [`{"url":"${url}","method":"GET","credentials":"include"}`]],
    ['cookies.set', [`{"url":"${url}","name":"a","path":"/","value":"","maxAge":-0}`]],
  ]);
});

/** What a mini app gets for `method` when the native service answers with `answer`. */
async function replyTo(method: string, params: object, answer: NativeAnswer) {
  const diagnostics = vi.spyOn(globalThis, 'queueMicrotask').mockImplementation(() => {});
  const replies: string[] = [];
  const endpoint = createNativeHostEndpoint(
    {
      ...host,
      hostInfo: { ...host.hostInfo, platform: 'android' },
      environment: { locale: 'en', colorScheme: 'light' },
      grantedScopes: ['http'],
      manifest: { ...manifest, manifestVersion: 1, permissions: ['http'] },
      capabilities: createNativeProviders(['nativeService'], async () => answer),
    },
    { documentGeneration: '1', isActive: () => true, sendText: (text) => replies.push(text) },
  );
  const request = (id: number, called: string, given: object) =>
    JSON.stringify({ jsonrpc: '2.0', id, documentGeneration: '1', method: called, params: given });
  endpoint.receiveVerifiedText(request(1, 'portal.initialize', { protocolVersion: '0.2' }));
  endpoint.receiveVerifiedText(request(2, method, params));
  await flush();
  diagnostics.mockRestore();
  return JSON.parse(replies[1] ?? '');
}

it.each([
  ['{"kind":"result","result":{"private":1}}', { result: {} }],
  ['{"kind":"invalidParams"}', { error: { code: -32602 } }],
  ['{"kind":"denied"}', { error: { code: -32000 } }],
  ['{"kind":"unavailable"}', { error: { code: -32001 } }],
  ['{"kind":"network"}', { error: { code: -32007, data: { reason: 'network' } } }],
  ['{"kind":"sessionReset"}', { error: { code: -32007, data: { reason: 'sessionReset' } } }],
  // What is not an outcome is a fault of the native side.
  ['', { error: { code: -32603 } }],
  ['null', { error: { code: -32603 } }],
  ['{"kind":"other"}', { error: { code: -32603 } }],
  ['{"kind":"denied","kind":"network"}', { error: { code: -32603 } }],
])('SPEC §6.5: when the native service answers %s, a mini app gets %o', async (answer, reply) => {
  expect(await replyTo('http.resetSession', {}, answer)).toMatchObject({ id: 2, ...reply });
});

const response = '{"kind":"result","result":{"status":200,"headers":{"date":"now"}}}';

it.each([
  ['a\u0000"한😀', { result: { status: 200, headers: { date: 'now' }, bodyText: 'a\u0000"한😀' } }],
  ['', { result: { status: 200, headers: { date: 'now' }, bodyText: '' } }],
  // SPEC §6.5: the body is strict UTF-8, which has no half of a surrogate pair.
  ['\ud800', { error: { code: -32603 } }],
])('SPEC §6.5: the body %j of a response stands beside its JSON text', async (bodyText, reply) => {
  const params = { url: 'https://api.example.com/' };
  expect(await replyTo('http.request', params, { text: response, bodyText })).toEqual({
    jsonrpc: '2.0',
    documentGeneration: '1',
    id: 2,
    ...('error' in reply ? { error: expect.objectContaining(reply.error) } : reply),
  });
});

it.each(['null', '{"kind":"result"}', '{"kind":"result","result":[]}', '{"kind":"denied"}'])(
  'a body beside %s is a fault of the native side',
  async (text) => {
    const params = { url: 'https://api.example.com/' };
    const reply = await replyTo('http.request', params, { text, bodyText: '' });
    expect(reply).toMatchObject({ id: 2, error: { code: -32603 } });
  },
);
