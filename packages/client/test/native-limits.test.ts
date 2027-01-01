import type { JsonValue } from '@moonpool/protocol';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createNativeClientEndpoint } from '../src/native-entry';

// SPEC §4.8.1: what the guest side checks before it sends a request.
const LONGEST_TEXT = 4_194_304;
const TOO_LARGE = { code: -32602, message: 'the request is too large' };
const TOO_MANY = { code: -32006, message: 'too many requests are waiting' };

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

function setup() {
  const sent: string[] = [];
  let carry = (text: string) => {
    sent.push(text);
  };
  const { client, receiveVerifiedText } = createNativeClientEndpoint(
    { documentGeneration: '1', isActive: () => true, sendText: (text) => carry(text) },
    1000,
  );
  /** What became of a call, or `undefined` while it waits. */
  const call = (method: string, params?: Record<string, JsonValue>) => {
    const outcome: { error?: { code: number; message: string; data?: unknown }; result?: unknown } =
      {};
    client.call(method, params).then(
      (result) => {
        outcome.result = result;
      },
      ({ code, message, data }) => {
        outcome.error = data === undefined ? { code, message } : { code, message, data };
      },
    );
    return outcome;
  };
  const answer = (id: number, result: JsonValue = {}) =>
    receiveVerifiedText(JSON.stringify({ jsonrpc: '2.0', documentGeneration: '1', id, result }));
  return {
    client,
    sent,
    call,
    answer,
    /** From now on texts are carried like this. */
    carryWith: (next: typeof carry) => {
      carry = next;
    },
  };
}

const settle = () => vi.advanceTimersByTimeAsync(0);

/** Parameters with which the next call of `method` makes a text of exactly `length` units. */
function paramsFor(length: number, id: number, method = 'storage.set') {
  const frame = { jsonrpc: '2.0', id, method, documentGeneration: '1', params: { key: '' } };
  return { key: 'k'.repeat(length - JSON.stringify(frame).length) };
}

it('sends a text of the largest size, and refuses one that is one unit longer', async () => {
  const { call, sent } = setup();

  const largest = call('storage.set', paramsFor(LONGEST_TEXT, 1));
  const larger = call('storage.set', paramsFor(LONGEST_TEXT + 1, 2));
  await settle();

  expect(sent.map((text) => text.length)).toEqual([LONGEST_TEXT]);
  expect(largest).toEqual({});
  expect(larger).toEqual({ error: TOO_LARGE });
});

it('counts the units of the text, not the characters of a value', async () => {
  const { call, sent } = setup();

  // Each of these takes six units in JSON.
  const outcome = call('storage.set', { key: 'k', value: '\u0001'.repeat(LONGEST_TEXT / 6) });
  await settle();

  expect(sent).toEqual([]);
  expect(outcome).toEqual({ error: TOO_LARGE });
});

it('refuses an object with more than 4,096 members, wherever it is', async () => {
  const { call, sent } = setup();
  const members = (count: number) =>
    Object.fromEntries(Array.from({ length: count }, (_, index) => [`m${index}`, 0]));

  const allowed = call('storage.set', { key: 'k', value: [members(4096)] });
  const refused = call('storage.set', { key: 'k', value: [{ inside: [members(4097)] }] });
  await settle();

  expect(sent).toHaveLength(1);
  expect(allowed).toEqual({});
  expect(refused).toEqual({ error: TOO_LARGE });
});

it('lets 1,000 requests wait, and besides them 100 of the portal namespace', async () => {
  const { call, sent } = setup();

  const ordinary = Array.from({ length: 1001 }, () => call('profile.get'));
  const core = Array.from({ length: 101 }, () => call('portal.ping'));
  await settle();

  expect(sent).toHaveLength(1100);
  expect(ordinary.slice(0, -1).every((outcome) => outcome.error === undefined)).toBe(true);
  expect(core.slice(0, -1).every((outcome) => outcome.error === undefined)).toBe(true);
  expect(ordinary.at(-1)).toEqual({ error: TOO_MANY });
  expect(core.at(-1)).toEqual({ error: TOO_MANY });
});

it.each([
  ['ordinary requests', 'storage.set', 8_388_608],
  ['requests of the portal namespace', 'portal.close', 1_048_576],
])('lets the texts of %s have so many units together', async (_name, method, together) => {
  const { call, sent } = setup();
  const quarter = together / 4;

  for (const id of [1, 2, 3]) {
    call(method, paramsFor(quarter, id, method));
  }
  const beyond = call(method, paramsFor(quarter + 1, 4, method));
  const last = call(method, paramsFor(quarter, 5, method));
  await settle();

  expect(sent.map((text) => text.length)).toEqual(Array(4).fill(quarter));
  expect(beyond).toEqual({ error: TOO_MANY });
  expect(last).toEqual({});
});

it('gives back the units of every request that was answered', async () => {
  const { call, sent, answer } = setup();

  for (const id of [1, 2, 3, 4, 5]) {
    call('storage.set', paramsFor(4_000_000, id));
    await settle();
    answer(id);
  }

  expect(sent).toHaveLength(5);
});

it('takes an answer with more members than a request may have', async () => {
  const { call, answer } = setup();
  const value = Object.fromEntries(Array.from({ length: 4097 }, (_, index) => [`m${index}`, 0]));

  const outcome = call('storage.get', { key: 'k' });
  await settle();
  answer(1, { value });
  await settle();

  expect(outcome).toEqual({ result: { value } });
});

it('says that a request is too large before it says that too many wait', async () => {
  const { call } = setup();
  for (let waiting = 0; waiting < 1000; waiting += 1) {
    call('profile.get');
  }

  const outcome = call('storage.set', { key: 'k'.repeat(LONGEST_TEXT) });
  await settle();

  expect(outcome).toEqual({ error: TOO_LARGE });
});

it('counts a request until its response arrives, also after the client gave it up', async () => {
  const { call, sent, answer } = setup();
  const first = call('profile.get');
  for (let waiting = 1; waiting < 1000; waiting += 1) {
    call('profile.get');
  }
  await vi.advanceTimersByTimeAsync(1000);
  expect(first.error?.code).toBe(-32003);

  const early = call('profile.get');
  await settle();
  expect(early).toEqual({ error: TOO_MANY });

  answer(1);
  answer(1);
  answer(5000);
  const next = call('profile.get');
  const another = call('profile.get');
  await settle();

  expect(next).toEqual({});
  expect(another).toEqual({ error: TOO_MANY });
  expect(sent).toHaveLength(1001);
});

it('does not count a request that could not be sent', async () => {
  const { call, sent, carryWith } = setup();
  carryWith(() => {
    throw new Error('the channel is gone');
  });
  const failed = Array.from({ length: 1000 }, () => call('profile.get'));
  await settle();
  expect(failed.every((outcome) => outcome.error?.code === -32603)).toBe(true);

  carryWith((text) => {
    sent.push(text);
  });
  const outcome = call('profile.get');
  await settle();

  expect(outcome).toEqual({});
  expect(sent).toHaveLength(1);
});

it('counts a response that comes before the request has left `sendText`', async () => {
  const { call, sent, answer, carryWith } = setup();
  carryWith((text) => {
    sent.push(text);
    answer(JSON.parse(text).id);
  });

  const outcomes = Array.from({ length: 1500 }, () => call('profile.get'));
  await settle();

  expect(sent).toHaveLength(1500);
  expect(outcomes.every((outcome) => outcome.error === undefined)).toBe(true);
});

it('leaves no timer behind and says nothing of a failed sending', async () => {
  const { call } = setup();

  const outcome = call('storage.set', { key: 'k'.repeat(LONGEST_TEXT) });
  expect(vi.getTimerCount()).toBe(0);
  await settle();

  expect(outcome.error).toEqual(TOO_LARGE);
  expect(outcome.error).not.toHaveProperty('data');
});

it('answers first that the client is closed', async () => {
  const { client, call } = setup();
  client.close();

  const outcome = call('storage.set', { key: 'k'.repeat(LONGEST_TEXT) });
  await settle();

  expect(outcome.error?.code).toBe(-32008);
});

it('has no limits without a native document', async () => {
  const { createClient } = await import('../src/index');
  const sent: JsonValue[] = [];
  const client = createClient({
    transport: { send: (frame) => sent.push(frame), onMessage: () => () => {}, close() {} },
  });
  for (let waiting = 0; waiting < 1200; waiting += 1) {
    client.call('profile.get').catch(() => {});
  }

  expect(sent).toHaveLength(1200);
  client.close();
});
