import { setFlagsFromString } from 'node:v8';
import { runInNewContext } from 'node:vm';
import type { JsonValue } from '@moonpool/protocol';
import { afterEach, beforeEach, expect, it, type MockInstance, vi } from 'vitest';
import { flush } from '../../../test-support/memory-transport';
import {
  createNativeHostEndpoint,
  createNativeProviders,
  type NativeProviderCall,
} from '../src/native-entry';

// SPEC §4.8.1: what the host side does with texts that are too large, in both directions.
const LONGEST_TEXT = 4_194_304;
const url = 'https://api.example.com/s';
const scopes = ['profile', 'storage', 'http', 'cookies'];

/** What the kernel reports on the host leaves through here. */
let diagnostics: MockInstance<typeof queueMicrotask>;
beforeEach(() => {
  diagnostics = vi.spyOn(globalThis, 'queueMicrotask').mockImplementation(() => {});
});
afterEach(() => {
  diagnostics.mockRestore();
});

/** A mini app that has initialized on a host whose native side answers with `call`. */
function connect(call: NativeProviderCall = async () => 'null', granted = scopes) {
  const sent: string[] = [];
  const endpoint = createNativeHostEndpoint(
    {
      hostInfo: { name: 'fixture-host', version: '1.0.0', platform: 'android' },
      grantedScopes: granted,
      environment: { locale: 'en', colorScheme: 'light' },
      manifest: {
        manifestVersion: 1,
        id: 'com.example.notes',
        name: 'Notes',
        version: '1.0.0',
        entry: 'index.html',
        protocolVersion: '0.2',
        permissions: scopes,
      },
      capabilities: createNativeProviders(['profile', 'storage', 'nativeService'], call),
    },
    { documentGeneration: '1', isActive: () => true, sendText: (text) => sent.push(text) },
  );
  let id = 0;
  const receive = (text: string) => {
    sent.length = 0;
    endpoint.receiveVerifiedText(text);
  };
  const request = (method: string, params: Record<string, JsonValue> = {}) => {
    id += 1;
    receive(JSON.stringify({ jsonrpc: '2.0', id, documentGeneration: '1', method, params }));
    return id;
  };
  request('portal.initialize', { protocolVersion: '0.2' });
  return { sent, receive, request, replies: () => sent.map((text) => JSON.parse(text)) };
}

it('drops a guest text that is one unit too long, without a reply', () => {
  const calls: string[] = [];
  const { sent, receive, replies } = connect(async (method) => {
    calls.push(method);
    return 'null';
  });
  const request = (length: number) => {
    const params = { url, method: 'POST', body: '' };
    const frame = { jsonrpc: '2.0', id: 7, documentGeneration: '1', method: 'http.request' };
    const text = JSON.stringify({ ...frame, params });
    return text.replace('""', `"${'k'.repeat(length - text.length)}"`);
  };

  receive(request(LONGEST_TEXT + 1));
  expect(sent).toEqual([]);
  expect(calls).toEqual([]);
  receive('['.repeat(LONGEST_TEXT + 1));
  expect(sent).toEqual([]);

  receive('['.repeat(LONGEST_TEXT));
  expect(replies()).toMatchObject([{ id: null, error: { code: -32700 } }]);
  receive(request(LONGEST_TEXT));
  expect(calls).toEqual(['http.request']);
});

it('drops a guest text with more than 4,096 members in one object, without a reply', async () => {
  const { sent, request, receive, replies } = connect(async () => '');
  const members = (count: number) =>
    Object.fromEntries(Array.from({ length: count }, (_, index) => [`m${index}`, 0]));

  const id = request('storage.set', { key: 'k', value: { inside: [members(4096)] } });
  await flush();
  expect(replies()).toMatchObject([{ id, result: {} }]);

  request('storage.set', { key: 'k', value: { inside: [members(4097)] } });
  await flush();
  expect(sent).toEqual([]);

  // It is no error of the text either, also if it is one besides.
  receive(`${JSON.stringify(members(4097))}}`);
  expect(sent).toEqual([]);
});

it('reads values of the native side that have more members than a guest may send', async () => {
  const value = Object.fromEntries(Array.from({ length: 5000 }, (_, index) => [`m${index}`, 0]));
  const { request, replies } = connect(async () => JSON.stringify(value));

  const id = request('storage.get', { key: 'k' });
  await flush();

  expect(replies()).toEqual([{ jsonrpc: '2.0', id, documentGeneration: '1', result: { value } }]);
});

/** The native side answers so that the response to request 2 is this long. */
function answering(method: string, length: number) {
  const inner =
    method === 'http.request' ? { status: 200, headers: {}, bodyText: '' } : { value: '' };
  const frame = { jsonrpc: '2.0', id: 2, documentGeneration: '1', result: inner };
  const text = 'a'.repeat(length - JSON.stringify(frame).length);
  const answer =
    method === 'http.request'
      ? { kind: 'result', result: { status: 200, headers: {}, bodyText: text } }
      : text;
  return connect(async () => JSON.stringify(answer));
}

it.each([
  [
    'http.request',
    { url },
    { code: -32007, message: 'Host unavailable', data: { reason: 'network' } },
    0,
  ],
  ['storage.get', { key: 'k' }, { code: -32603, message: 'storage.get failed inside the host' }, 1],
])(
  'answers %s with an error if the response would be too long',
  async (method, params, error, reports) => {
    const longest = answering(method, LONGEST_TEXT);
    expect(longest.request(method, params)).toBe(2);
    await flush();
    expect(longest.sent.map((text) => text.length)).toEqual([LONGEST_TEXT]);

    const longer = answering(method, LONGEST_TEXT + 1);
    longer.request(method, params);
    await flush();
    expect(longer.replies()).toEqual([{ jsonrpc: '2.0', id: 2, documentGeneration: '1', error }]);
    // The service did nothing wrong, and neither did the host.
    expect(diagnostics).toHaveBeenCalledTimes(reports);
  },
);

it('repeats no name of a request that has more than 100 units', () => {
  const { request, replies } = connect(undefined, ['profile']);

  request(`${'n'.repeat(100)}.get`);
  expect(replies()).toMatchObject([{ error: { code: -32000, data: { scope: 'n'.repeat(100) } } }]);
  request(`${'n'.repeat(101)}.get`);
  expect(replies()[0].error).toEqual({
    code: -32000,
    message: 'scope not granted to this mini app',
  });

  request('profile.'.padEnd(100, 'x'));
  expect(replies()[0].error.message).toContain('profile.'.padEnd(100, 'x'));
  request('profile.'.padEnd(101, 'x'));
  expect(replies()[0].error).toEqual({ code: -32601, message: 'unknown method' });
});

it('has sent every answer that needs no provider when the text has been received', () => {
  const calls: string[] = [];
  const { sent, receive, request } = connect(
    async (method) => {
      calls.push(method);
      return 'null';
    },
    ['profile', 'storage', 'http'],
  );
  const answered = (action: () => void) => {
    action();
    return sent.length;
  };

  // Native code counts these answers by it, and a call that it was asked for is there by then as well.
  expect(answered(() => receive('{'))).toBe(1);
  expect(answered(() => receive('[]'))).toBe(1);
  expect(answered(() => request('portal.initialize', { protocolVersion: '9' }))).toBe(1);
  expect(answered(() => request('portal.ping'))).toBe(1);
  expect(answered(() => request('portal.close'))).toBe(1);
  expect(answered(() => request('cookies.get', { url }))).toBe(1);
  expect(answered(() => request('storage.get'))).toBe(1);
  expect(answered(() => request('storage.other'))).toBe(1);
  expect(answered(() => request('http.request', { url: 'http://a.example/' }))).toBe(1);
  const tooLong = 'k'.repeat(1_048_576);
  expect(answered(() => request('storage.get', { key: tooLong }))).toBe(1);
  expect(answered(() => request('storage.delete', { key: tooLong }))).toBe(1);
  expect(answered(() => request('storage.set', { key: 'k', value: tooLong }))).toBe(1);
  expect(calls).toEqual([]);

  request('storage.set', { key: 'k', value: 1 });
  expect(calls).toEqual(['storage.set']);
});

it('SPEC §6.5: says that a jar has no room for a cookie', async () => {
  const { request, replies } = connect(async () => '{"kind":"storageFull"}');

  const id = request('cookies.set', { url, name: 'a', value: '1' });
  await flush();

  expect(replies()).toMatchObject([
    { id, error: { code: -32007, data: { reason: 'storageFull' } } },
  ]);
  expect(diagnostics).not.toHaveBeenCalled();
});

setFlagsFromString('--expose_gc');
const collect: () => void = runInNewContext('gc');

/** Bytes that are still in use once nobody works any more. */
async function used(): Promise<number> {
  await new Promise((done) => setImmediate(done));
  collect();
  return process.memoryUsage().heapUsed;
}

it.each<[string, Record<string, JsonValue>]>([
  ['storage.set', { key: 'k', value: Array.from({ length: 100_000 }, () => ({})) }],
  ['storage.get', { key: 'k'.repeat(500_000) }],
  ['storage.delete', { key: 'k'.repeat(500_000) }],
  ['http.request', { url, method: 'POST', body: 'b'.repeat(1_000_000) }],
])('ADR 0064: keeps nothing of a request that the native side has: %s', async (method, params) => {
  const answers: ((text: string) => void)[] = [];
  const { request } = connect(() => new Promise((answer) => answers.push(answer)));
  request(method, params);
  const before = await used();

  for (let count = 0; count < 8; count += 1) {
    request(method, params);
  }

  expect((await used()) - before).toBeLessThan(1_000_000);
  expect(answers).toHaveLength(9);
});

it('ADR 0064: stops writing a value as soon as no entry can hold it', () => {
  const { request, replies } = connect();
  const write = vi.spyOn(JSON, 'stringify');

  request('storage.set', { key: 'k', value: Array(1_000).fill('a'.repeat(4_096)) });
  const written = write.mock.calls.length;
  write.mockRestore();

  expect(replies()).toMatchObject([{ error: { code: -32602 } }]);
  // An entry has 1 MiB at most, so 256 of these strings are too much for it.
  expect(written).toBeLessThan(300);
});

/** The most bytes that are in use while `work` runs. It looks whenever one of these functions has been used often. */
function highest(work: () => void): number {
  const before = process.memoryUsage().heapUsed;
  let most = 0;
  let steps = 0;
  const look = () => {
    steps += 1;
    if (steps % 50_000 === 0) {
      collect();
      most = Math.max(most, process.memoryUsage().heapUsed - before);
    }
  };
  const own = { at: Array.prototype.at, describe: Object.getOwnPropertyDescriptor };
  Array.prototype.at = function (index) {
    look();
    return own.at.call(this, index);
  };
  Object.getOwnPropertyDescriptor = (value, name) => {
    look();
    return own.describe(value, name);
  };
  try {
    work();
  } finally {
    Array.prototype.at = own.at;
    Object.getOwnPropertyDescriptor = own.describe;
  }
  expect(steps).toBeGreaterThan(1_000_000);
  return most;
}

// Each text has about 1 Mi units, and a mini app may send four times as much. The values alone take 22, 29, 17 and 10 MB.
it.each([
  ['objects', `[${'{},'.repeat(349_000)}0]`, 60],
  ['arrays', '['.repeat(524_000) + ']'.repeat(524_000), 90],
  ['arrays and numbers', `${'[1,'.repeat(262_000)}0${']'.repeat(262_000)}`, 55],
  ['objects and names', `${'{"a":'.repeat(174_000)}0${'}'.repeat(174_000)}`, 40],
])('ADR 0064: needs little more for a text than for its value: %s', async (_name, value, limit) => {
  const { receive, replies } = connect(async () => '');
  await used();

  const most = highest(() => {
    receive(
      `{"jsonrpc":"2.0","id":2,"documentGeneration":"1","method":"storage.set","params":{"key":"k","value":${value}}}`,
    );
  });
  await flush();

  expect(replies()).toMatchObject([{ id: 2, result: {} }]);
  expect(most / 1e6).toBeLessThan(limit);
});
