import { TextDecoder } from 'node:util';
import {
  decodeGuestText,
  decodeNativeText,
  encodeNativeText,
  NativeTextLimitError,
} from '@moonpool/protocol';
import { describe, expect, it, vi } from 'vitest';
import vectors from './fixtures/native-text-vectors.json';

it('decodes the JSON value domain used by the native text profile', () => {
  expect(decodeNativeText('{"values":[null,false,0,-0,"","\\ud800"]}')).toEqual({
    kind: 'value',
    value: { values: [null, false, 0, -0, '', '\ud800'] },
  });
});

it.each(vectors.text)('$name', ({ input, kind }) => {
  expect(decodeNativeText(input).kind).toBe(kind);
});

it.each(vectors.bytes)('$name', ({ input, kind }) => {
  let text: string;
  try {
    // The byte carrier must retain a leading BOM for the text boundary to reject.
    text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(
      Uint8Array.from(input),
    );
  } catch {
    expect(kind).toBe('malformed');
    return;
  }
  expect(decodeNativeText(text).kind).toBe(kind);
});

it.each([
  ['{"a":1,"b":2,"a":3}', 'duplicate-member'],
  ['{"a":1,"b":2,"c":3,"b":4}', 'duplicate-member'],
  ['{"a":{"b":1},"c":2,"a":3}', 'duplicate-member'],
  ['{"a":{"a":1},"b":[{"a":2},{"b":3}]}', 'value'],
])('SPEC §4.8: compares each name with all others of its object: %s', (text, kind) => {
  expect(decodeNativeText(text).kind).toBe(kind);
});

it.each([
  ['letters', 'a'],
  ['wide letters', '\uac00'],
  ['escaped controls', '\\u0001'],
  ['escaped quotes', '\\"'],
  ['escaped backslashes', '\\\\'],
])('SPEC §4.8: 20 MiB of %s hide no duplicate member name', (_name, unit) => {
  const long = `"${unit.repeat((20 * 1024 * 1024) / unit.length)}"`;

  expect(decodeNativeText(`{"text":${long},"id":1}`).kind).toBe('value');
  expect(decodeNativeText(`{"text":${long},"id":1,"id":2}`).kind).toBe('duplicate-member');
  expect(decodeNativeText(`{${long}:1,${long}:2}`).kind).toBe('duplicate-member');
});

// V8 gives a string that is an array index a hash that everybody can work out. These all share their low bits,
// so a set of them compares each one with all before it. The text below then took ten seconds instead of 50 ms.
const alike = Array.from({ length: 65_000 }, (_, index) => `"${(index + 1) * 2 ** 16}":0`).join();

it.each([
  ['an object', `{${alike}}`],
  ['an object far inside', `${'['.repeat(200)}{${alike}}${']'.repeat(200)}`],
])('reads %s with many names that the engine cannot tell apart quickly', (_name, text) => {
  const started = performance.now();
  const { kind } = decodeNativeText(text);

  expect(kind).toBe('value');
  expect(performance.now() - started).toBeLessThan(2000);
});

it('encodes signed zero and escaped code units without normalization', () => {
  const text = encodeNativeText({ number: -0, words: ['\ud800', 'draft'] });

  expect(text).toBe('{"number":-0,"words":["\\ud800","draft"]}');
});

it('leaves non-finite parsed parameters to the staged request validator', () => {
  expect(decodeNativeText('{"value":1e400}')).toEqual({
    kind: 'value',
    value: { value: Infinity },
  });
});

it('rejects an accessor without evaluating it', () => {
  let reads = 0;
  const value = {
    get text() {
      reads++;
      return 'draft';
    },
  };

  expect(() => encodeNativeText(value)).toThrow(TypeError);
  expect(reads).toBe(0);
});

it('refuses a value that holds itself', () => {
  const cycle: unknown[] = [];
  cycle.push([cycle]);

  expect(() => encodeNativeText(cycle, { length: 1000 })).toThrow(TypeError);
});

/** Answers the first question, which comes from the check, in another way than the second one. */
const changing = (first: unknown, second: unknown) => {
  const answers = [second, first];
  return () => answers.pop() as never;
};

it.each([
  [
    'a member that has gone',
    {
      getOwnPropertyDescriptor: changing(
        { value: 1, enumerable: true, configurable: true },
        undefined,
      ),
    },
  ],
  [
    'a record that has become something else',
    { getPrototypeOf: changing(Object.prototype, Array.prototype) },
  ],
])('ADR 0064: leaves out nothing that has changed since it was checked: %s', (_name, traps) => {
  expect(() => encodeNativeText([0, new Proxy({ a: 1 }, traps)])).toThrow(TypeError);
});

/** How deeply the brackets of a text without strings are nested. */
function depthOf(text: string): number {
  let depth = 0;
  let deepest = 0;
  for (const character of text) {
    depth += '[{'.includes(character) ? 1 : ']}'.includes(character) ? -1 : 0;
    deepest = Math.max(deepest, depth);
  }
  return deepest;
}

it.each([
  ['arrays', '['.repeat(100_000) + ']'.repeat(100_000), 'value'],
  ['objects', `${'{"a":'.repeat(100_000)}1${'}'.repeat(100_000)}`, 'value'],
  ['arrays that never end', '['.repeat(1_000_000), 'malformed'],
  ['objects that never end', '{"a":'.repeat(100_000), 'malformed'],
  [
    'a duplicate far inside',
    `${'['.repeat(100_000)}{"a":1,"\\u0061":2}${']'.repeat(100_000)}`,
    'duplicate-member',
  ],
])('keeps deeply nested text from the parser of the engine: %s', (_name, text, kind) => {
  const parse = vi.spyOn(JSON, 'parse');
  try {
    expect(decodeNativeText(text).kind).toBe(kind);

    // That parser calls itself for each level, and in some engines nothing stops it at the end of its stack.
    expect(parse.mock.calls.filter(([given]) => depthOf(given) > 100)).toEqual([]);
  } finally {
    parse.mockRestore();
  }
});

const deep = (inside: string) =>
  `${'[ '.repeat(60)}${'{"a" :\n'.repeat(60)}${inside}${'}\t'.repeat(60)}${']'.repeat(60)}`;
const shallow = (value: unknown) => {
  let inside = value;
  for (let level = 0; level < 60; level += 1) {
    inside = (inside as unknown[])[0];
  }
  for (let level = 0; level < 60; level += 1) {
    inside = (inside as { a: unknown }).a;
  }
  return inside;
};

it.each([
  ...[
    '0',
    '-0',
    '1e400',
    '-12.5E+3',
    '"\\ud800\\n\\""',
    '"[{"',
    'true',
    'false',
    'null',
    '[]',
    '{}',
    ' [ ] ',
    ' { } ',
  ],
  ...[
    '[1,2 , 3]',
    '{"b":1,"a":{"b":2}}',
    '{"__proto__":{"x":1},"constructor":2,"":3}',
    '{"2":0,"1":0,"b":0,"a":0}',
  ],
  ...[
    '',
    ',',
    ':',
    '[1,]',
    '[,1]',
    '[1 2]',
    '{"a"}',
    '{"a":}',
    '{"a":1,}',
    '{,}',
    '{a:1}',
    '{1:1}',
    '{"a" 1}',
    '{"a" "b" 1}',
    '{"a"::1}',
    '{"a":1:2}',
  ],
  ...[
    '[1}',
    '{"a":1]',
    '[1:2]',
    '01',
    '+1',
    '.5',
    '1.',
    '1e',
    '--1',
    'nul',
    'nulll',
    'undefined',
    'NaN',
    '"a',
    '"\\x"',
    '"\n"',
    "'a'",
  ],
  ...['\u00a01', '\ufeff1', '1/**/', '1 1', '"a""b"', '[]]', '[[]', '"a"b'],
])('reads %j far inside as it does alone', (inside) => {
  const alone = decodeNativeText(inside);
  const within = decodeNativeText(deep(inside));

  expect(within.kind).toBe(alone.kind);
  if (within.kind === 'value' && alone.kind === 'value') {
    expect(shallow(within.value)).toStrictEqual(alone.value);
    expect(Object.is(shallow(within.value), alone.value) || typeof alone.value === 'object').toBe(
      true,
    );
  }
});

it.each(['', ' ', ' 1', ']', ',', '[]', ' x'])(
  'allows only white space after deeply nested text: %j',
  (end) => {
    expect(decodeNativeText(deep('1') + end).kind).toBe(end.trim() === '' ? 'value' : 'malformed');
  },
);

describe('SPEC §4.8.1: a guest text', () => {
  const longest = 4_194_304;
  const members = (count: number) =>
    `{${Array.from({ length: count }, (_, index) => `"m${index}":{"a":1}`).join()}}`;
  const text = (length: number) => `"${'a'.repeat(length - 2)}"`;

  it.each([
    ['as long as it may be', text(longest), 'value'],
    ['one unit longer', text(longest + 1), 'too-large'],
    ['too long and malformed', '['.repeat(longest + 1), 'too-large'],
    ['as long as it may be and malformed', '['.repeat(longest), 'malformed'],
    ['with 4,096 members in an object', members(4096), 'value'],
    ['with one more', members(4097), 'too-large'],
    [
      'with one more far inside',
      `${'['.repeat(200)}${members(4097)}${']'.repeat(200)}`,
      'too-large',
    ],
    ['with one more and a mistake after them', `${members(4097)}]`, 'too-large'],
    ['with 4,096 members and a mistake after them', `${members(4096)}]`, 'malformed'],
    ['with many such objects', `[${Array(5).fill(members(4096)).join()}]`, 'value'],
    ['with the same name 4,097 times', `{${Array(4097).fill('"a":0').join()}}`, 'too-large'],
    ['with many parts in an array', `[${Array(10_000).fill('""').join()}]`, 'value'],
    ['with many colons in an array', `[${':'.repeat(30_000)}]`, 'malformed'],
    ['with many colons in a string', `{"a":"${'\\":'.repeat(10_000)}"}`, 'value'],
    ['that is none', 7, 'malformed'],
  ])('%s', (_name, given, kind) => {
    expect(decodeGuestText(given).kind).toBe(kind);
  });

  it('is not read at all if it is too large', () => {
    const parse = vi.spyOn(JSON, 'parse');
    try {
      decodeGuestText(text(longest + 1));
      decodeGuestText(members(4097));

      expect(parse).not.toHaveBeenCalled();
    } finally {
      parse.mockRestore();
    }
  });

  it('has limits that a text of the host does not have', () => {
    expect(decodeNativeText(members(4097)).kind).toBe('value');
  });
});

describe('SPEC §4.8.1: encoding for a receiver with limits', () => {
  it('stops at a text that is longer than allowed', () => {
    expect(encodeNativeText(['abc'], { length: 7 })).toBe('["abc"]');
    expect(() => encodeNativeText(['abcd'], { length: 7 })).toThrow(NativeTextLimitError);
  });

  it('stops at an object with more members than allowed, also far inside', () => {
    const object = { a: 1, b: [{ c: 1, d: 2 }] };

    expect(encodeNativeText(object, { members: 2 })).toBe('{"a":1,"b":[{"c":1,"d":2}]}');
    expect(() => encodeNativeText([[{ ...object, e: 0 }]], { members: 2 })).toThrow(
      NativeTextLimitError,
    );
    expect(encodeNativeText([1, 2, 3], { members: 2 })).toBe('[1,2,3]');
  });
});
