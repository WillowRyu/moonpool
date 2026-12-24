import { expect, it, vi } from 'vitest';
import type { StorageProvider } from '../src/index';
import { createNativeProviders, parseNativeHostConfig } from '../src/native-entry';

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
  const providers = createNativeProviders(['profile', 'storage'], async (method, args) => {
    calls.push([method, args]);
    return answer;
  });
  const { profile, storage } = providers;
  if (profile === undefined || storage === undefined) {
    throw new Error('both providers were asked for');
  }
  return { calls, profile, storage };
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
  for (const provided of [[], ['profile'], ['storage']]) {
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
