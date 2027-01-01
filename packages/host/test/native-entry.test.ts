import { decodeNativeText } from '@moonpool/protocol';
import { expect, it, vi } from 'vitest';
import { flush } from '../../../test-support/memory-transport';
import type { HostConfig } from '../src/index';
import { createNativeHostEndpoint } from '../src/native-entry';

const config: HostConfig = {
  hostInfo: { name: 'fixture-host', version: '1.0.0', platform: 'ios' },
  manifest: {
    manifestVersion: 1,
    id: 'com.example.notes',
    name: 'Notes',
    version: '1.0.0',
    entry: 'index.html',
    protocolVersion: '0.2',
    permissions: ['storage'],
  },
  grantedScopes: ['storage'],
  environment: { locale: 'en', colorScheme: 'light' },
};

function setup(overrides: Partial<HostConfig> = {}) {
  const replies: string[] = [];
  const host = createNativeHostEndpoint(
    { ...config, ...overrides },
    {
      documentGeneration: '1',
      isActive: () => true,
      sendText: (text) => replies.push(text),
    },
  );
  return { host, replies };
}

const initialization =
  '{"jsonrpc":"2.0","id":1,"method":"portal.initialize","documentGeneration":"1","params":{"protocolVersion":"0.2"}}';

it('returns a native initialization reply as text on the verified endpoint', () => {
  const { host, replies } = setup();

  host.receiveVerifiedText(initialization);

  expect(replies.map(decodeNativeText)).toMatchObject([
    {
      kind: 'value',
      value: { id: 1, documentGeneration: '1', result: { protocolVersion: '0.2' } },
    },
  ]);
});

it('returns a generation-bound parse error for malformed request text', () => {
  const { host, replies } = setup();
  host.receiveVerifiedText('{"jsonrpc":');

  expect(replies.map(decodeNativeText)).toMatchObject([
    { kind: 'value', value: { id: null, documentGeneration: '1', error: { code: -32700 } } },
  ]);
});

it('maps an approved service provider outcome to a typed bridge error', async () => {
  const calls: string[] = [];
  const replies: string[] = [];
  const host = createNativeHostEndpoint(
    {
      ...config,
      manifest: { ...config.manifest, permissions: ['http'] },
      grantedScopes: ['http'],
      capabilities: {
        nativeService: {
          async invoke(appId, method) {
            calls.push(`${appId}/${method}`);
            return { kind: 'network' };
          },
        },
      },
    },
    { documentGeneration: '1', isActive: () => true, sendText: (text) => replies.push(text) },
  );
  host.receiveVerifiedText(initialization);
  host.receiveVerifiedText(
    '{"jsonrpc":"2.0","id":2,"method":"http.request","documentGeneration":"1","params":{"url":"https://fixture.invalid/read"}}',
  );
  await flush();

  expect(calls).toEqual(['com.example.notes/http.request']);
  expect(decodeNativeText(replies.at(-1))).toMatchObject({
    kind: 'value',
    value: { id: 2, error: { code: -32007, data: { reason: 'network' } } },
  });
});

it.each([
  ['a part', { kind: 'result', result: { status: 200, headers: {}, bodyText: '', size: NaN } }],
  ['a getter', Object.defineProperty({}, 'kind', { enumerable: true, get: () => 'denied' })],
])(
  'SPEC §9.6: an outcome with %s that is no JSON data is a provider failure',
  async (_name, outcome) => {
    const report = vi.spyOn(globalThis, 'queueMicrotask').mockImplementation(() => {});
    const { host, replies } = setup({
      manifest: { ...config.manifest, permissions: ['http'] },
      grantedScopes: ['http'],
      capabilities: { nativeService: { invoke: async () => outcome as never } },
    });
    host.receiveVerifiedText(initialization);
    host.receiveVerifiedText(
      '{"jsonrpc":"2.0","id":2,"method":"http.request","documentGeneration":"1","params":{"url":"https://fixture.invalid/read"}}',
    );
    await flush();
    report.mockRestore();

    expect(decodeNativeText(replies.at(-1))).toMatchObject({
      kind: 'value',
      value: { id: 2, error: { code: -32603 } },
    });
  },
);

it('projects only the public cookie identity and fields from the trusted provider', async () => {
  const cookie = {
    name: 'pref',
    value: 'light',
    domain: 'fixture.invalid',
    path: '/',
    hostOnly: true,
  };
  const { host, replies } = setup({
    manifest: { ...config.manifest, permissions: ['cookies'] },
    grantedScopes: ['cookies'],
    capabilities: {
      nativeService: {
        async invoke() {
          return { kind: 'result', result: { cookies: [cookie], trace: 'internal' } };
        },
      },
    },
  });
  host.receiveVerifiedText(initialization);
  host.receiveVerifiedText(
    '{"jsonrpc":"2.0","id":2,"method":"cookies.get","documentGeneration":"1","params":{"url":"https://fixture.invalid/read"}}',
  );
  await flush();

  expect(decodeNativeText(replies.at(-1))).toEqual({
    kind: 'value',
    value: { jsonrpc: '2.0', id: 2, documentGeneration: '1', result: { cookies: [cookie] } },
  });
});

it('passes the default path and exact identity to cookie mutations', async () => {
  const mutations: unknown[] = [];
  const { host, replies } = setup({
    manifest: { ...config.manifest, permissions: ['cookies'] },
    grantedScopes: ['cookies'],
    capabilities: {
      nativeService: {
        async invoke(_appId, method, params) {
          mutations.push({ method, params });
          return { kind: 'result', result: {} };
        },
      },
    },
  });
  const url = 'https://fixture.invalid/read';
  const identity = { name: 'pref', domain: 'fixture.invalid', path: '/', hostOnly: true };
  host.receiveVerifiedText(initialization);
  host.receiveVerifiedText(
    JSON.stringify({
      jsonrpc: '2.0',
      id: 2,
      method: 'cookies.set',
      documentGeneration: '1',
      params: { url, name: 'pref', value: 'light' },
    }),
  );
  host.receiveVerifiedText(
    JSON.stringify({
      jsonrpc: '2.0',
      id: 3,
      method: 'cookies.delete',
      documentGeneration: '1',
      params: { url, ...identity },
    }),
  );
  await flush();

  expect(mutations).toEqual([
    { method: 'cookies.set', params: { url, name: 'pref', path: '/', value: 'light' } },
    { method: 'cookies.delete', params: { url, ...identity } },
  ]);
  expect(replies.slice(1).map(decodeNativeText)).toMatchObject([
    { kind: 'value', value: { id: 2, result: {} } },
    { kind: 'value', value: { id: 3, result: {} } },
  ]);
});

it('does not send invalid native parameters to the provider', async () => {
  const calls: string[] = [];
  const { host, replies } = setup({
    manifest: { ...config.manifest, permissions: ['http', 'cookies'] },
    grantedScopes: ['http', 'cookies'],
    capabilities: {
      nativeService: {
        async invoke(_appId, method) {
          calls.push(method);
          return { kind: 'result', result: {} };
        },
      },
    },
  });
  const url = 'https://fixture.invalid/read';
  host.receiveVerifiedText(initialization);
  host.receiveVerifiedText(
    JSON.stringify({
      jsonrpc: '2.0',
      id: 2,
      method: 'cookies.set',
      documentGeneration: '1',
      params: { url, name: 'pref', value: 'light', path: null },
    }),
  );
  host.receiveVerifiedText(
    JSON.stringify({
      jsonrpc: '2.0',
      id: 3,
      method: 'http.request',
      documentGeneration: '1',
      params: { url, body: 'body' },
    }),
  );
  await flush();

  expect(calls).toEqual([]);
  expect(replies.slice(1).map(decodeNativeText)).toMatchObject([
    { kind: 'value', value: { id: 2, error: { code: -32602 } } },
    { kind: 'value', value: { id: 3, error: { code: -32602 } } },
  ]);
});

it('projects a redirect response without forwarding private provider fields', async () => {
  const requests: unknown[] = [];
  const { host, replies } = setup({
    manifest: { ...config.manifest, permissions: ['http'] },
    grantedScopes: ['http'],
    capabilities: {
      nativeService: {
        async invoke(_appId, _method, params) {
          requests.push(params);
          return {
            kind: 'result',
            result: {
              status: 302,
              headers: { location: '/next', 'set-cookie': 'fixture=private' },
              bodyText: '',
              trace: 'internal',
            },
          };
        },
      },
    },
  });
  const url = 'https://fixture.invalid/read';
  host.receiveVerifiedText(initialization);
  host.receiveVerifiedText(
    JSON.stringify({
      jsonrpc: '2.0',
      id: 2,
      method: 'http.request',
      documentGeneration: '1',
      params: { url, headers: { Accept: ' text/plain ' } },
    }),
  );
  await flush();

  expect(requests).toEqual([
    { url, method: 'GET', credentials: 'include', headers: { accept: 'text/plain' } },
  ]);
  expect(decodeNativeText(replies.at(-1))).toEqual({
    kind: 'value',
    value: {
      jsonrpc: '2.0',
      id: 2,
      documentGeneration: '1',
      result: { status: 302, headers: { location: '/next' }, bodyText: '' },
    },
  });
});

it('checks HTTPS URL syntax before reporting an unavailable provider', () => {
  const { host, replies } = setup({
    manifest: { ...config.manifest, permissions: ['http'] },
    grantedScopes: ['http'],
  });
  host.receiveVerifiedText(initialization);
  for (const [offset, url] of [
    'https://:',
    'https://[invalid',
    'https://fixture.invalid:9443/read',
    // Half of a surrogate pair has no UTF-8 form. A client would send another path in its place.
    'https://fixture.invalid/\ud800',
    'https://fixture.invalid/\udc00?q=\ud83d\ude00',
    'https://fixture.invalid/\ud83d\ude00',
  ].entries()) {
    host.receiveVerifiedText(
      JSON.stringify({
        jsonrpc: '2.0',
        id: offset + 2,
        method: 'http.request',
        documentGeneration: '1',
        params: { url },
      }),
    );
  }

  expect(replies.slice(1).map(decodeNativeText)).toMatchObject([
    { kind: 'value', value: { id: 2, error: { code: -32602 } } },
    { kind: 'value', value: { id: 3, error: { code: -32602 } } },
    { kind: 'value', value: { id: 4, error: { code: -32001 } } },
    { kind: 'value', value: { id: 5, error: { code: -32602 } } },
    { kind: 'value', value: { id: 6, error: { code: -32602 } } },
    { kind: 'value', value: { id: 7, error: { code: -32001 } } },
  ]);
});
