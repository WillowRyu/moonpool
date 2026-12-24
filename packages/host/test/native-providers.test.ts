import { expect, it, vi } from 'vitest';
import { flush } from '../../../test-support/memory-transport';
import type { StorageProvider } from '../src/index';
import {
  createNativeHostEndpoint,
  createNativeProviders,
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
  const { calls, profile, storage } = native('null');
  await storage.get('com.example.other', 'key \ud800');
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

it.each([
  ['write', (storage: StorageProvider) => storage.set('com.example.notes', 'key', 1)],
  ['deletion', (storage: StorageProvider) => storage.delete('com.example.notes', 'key')],
] as const)(
  'a %s resolves when the native side has answered, whatever it says',
  async (_, start) => {
    let finish: (text: string) => void = () => {};
    const { storage } = createNativeProviders(['storage'], () => {
      return new Promise((resolve) => {
        finish = resolve;
      });
    });
    const done = vi.fn();
    const finished = start(storage as StorageProvider).then(done);
    await Promise.resolve();
    expect(done).not.toHaveBeenCalled();
    finish('');
    await finished;
    expect(done).toHaveBeenCalledWith(undefined);
  },
);

it('SPEC §6.5: a service call carries its checked parameters and never names an app', async () => {
  const { calls, nativeService } = native('{"kind":"denied"}');
  const url = 'https://api.example.com/s';
  await nativeService.invoke('com.example.other', 'http.request', {
    url,
    method: 'POST',
    credentials: 'omit',
    body: '한\u0000',
  });
  await nativeService.invoke('com.example.other', 'cookies.set', {
    url,
    name: 'a',
    path: '/',
    value: '',
    maxAge: -0,
  });

  expect(calls).toEqual([
    ['http.request', [`{"url":"${url}","method":"POST","credentials":"omit","body":"한\\u0000"}`]],
    ['cookies.set', [`{"url":"${url}","name":"a","path":"/","value":"","maxAge":-0}`]],
  ]);
});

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
  const request = (id: number, method: string, params: object) =>
    JSON.stringify({ jsonrpc: '2.0', id, documentGeneration: '1', method, params });
  endpoint.receiveVerifiedText(request(1, 'portal.initialize', { protocolVersion: '0.2' }));
  endpoint.receiveVerifiedText(request(2, 'http.resetSession', {}));
  await flush();
  diagnostics.mockRestore();

  expect(JSON.parse(replies[1] ?? '')).toMatchObject({ id: 2, ...reply });
});
