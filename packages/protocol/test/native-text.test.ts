import { TextDecoder } from 'node:util';
import { decodeNativeText, encodeNativeText } from '@moonpool/protocol';
import { expect, it } from 'vitest';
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
