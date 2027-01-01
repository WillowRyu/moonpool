import { endOfString } from './json-string';
import { countOf, isJsonValue, isScalar, type Parts, partOf, partsOf } from './json-value';
import { type JsonOutline, outlineJson, parseJson } from './nested-json';

export type NativeTextDecodeResult =
  | { kind: 'value'; value: unknown }
  | { kind: 'malformed' }
  | { kind: 'duplicate-member' };

/** SPEC §4.8.1 — the longest text in either direction, in UTF-16 code units. */
const MAX_TEXT_LENGTH = 4_194_304;

/** SPEC §4.8.1 — the most members of one object in a text of a guest. */
const MAX_GUEST_MEMBERS = 4_096;

export type NativeTextLimits = { length: number; members: number };

/** SPEC §4.8.1 — what each side keeps to when it writes. */
export const NATIVE_TEXT_LIMITS = {
  host: { length: MAX_TEXT_LENGTH, members: Number.POSITIVE_INFINITY },
  guest: { length: MAX_TEXT_LENGTH, members: MAX_GUEST_MEMBERS },
} as const satisfies Record<string, NativeTextLimits>;

/** The text would be longer than the other side takes, or one of its objects larger (SPEC §4.8.1). */
export class NativeTextLimitError extends Error {
  constructor() {
    super('the value is larger than one native text may hold');
    this.name = 'NativeTextLimitError';
  }
}

/** SPEC §4.8 — decode text after the adapter verifies the document binding. */
export function decodeNativeText(text: unknown): NativeTextDecodeResult {
  return typeof text === 'string' ? decode(text) : { kind: 'malformed' };
}

/** SPEC §4.8.1 — a guest's text has limits. One beyond them is dropped, so nothing is built from it. */
export function decodeGuestText(text: unknown): NativeTextDecodeResult | { kind: 'too-large' } {
  if (typeof text !== 'string') {
    return { kind: 'malformed' };
  }
  if (text.length > MAX_TEXT_LENGTH) {
    return { kind: 'too-large' };
  }
  const outline = outlineJson(text);
  return outline.members > MAX_GUEST_MEMBERS ? { kind: 'too-large' } : decode(text, outline);
}

function decode(text: string, outline?: JsonOutline): NativeTextDecodeResult {
  let value: unknown;
  try {
    value = parseJson(text, outline);
  } catch {
    return { kind: 'malformed' };
  }
  return hasDuplicateMemberNames(text) ? { kind: 'duplicate-member' } : { kind: 'value', value };
}

/** Scan already validated syntax, decoding member names before comparing them. */
function hasDuplicateMemberNames(text: string): boolean {
  const tokens = /["{}[\]]/gu;
  const memberSeparator = /[ \t\r\n]*:/y;
  /** What is known of each open object: no name, its only name, or all. A text can have a million objects. */
  const scopes: (null | string | Set<string> | undefined)[] = [];

  for (let match = tokens.exec(text); match !== null; match = tokens.exec(text)) {
    const token = match[0];
    if (token === '{' || token === '[') {
      scopes.push(token === '{' ? null : undefined);
      continue;
    }
    if (token === '}' || token === ']') {
      scopes.pop();
      continue;
    }
    const end = endOfString(text, match.index);
    tokens.lastIndex = end;
    const names = scopes.at(-1);
    memberSeparator.lastIndex = end;
    if (names === undefined || !memberSeparator.test(text)) {
      continue;
    }
    // V8's hash of a string like "65536" is no secret, so a sender could choose names that are slow to tell apart.
    // With a point before them they are strings like all others.
    const name: string = JSON.parse(`".${text.slice(match.index + 1, end)}`);
    if (names === name || (names instanceof Set && names.has(name))) {
      return true;
    }
    if (names instanceof Set) {
      names.add(name);
    } else {
      scopes[scopes.length - 1] = names === null ? name : new Set([names, name]);
    }
  }
  return false;
}

/** An array or a record whose end is not written yet. */
type Level = { container: object; parts: Parts; next: number };

/**
 * SPEC §4.8 — serialize validated data, preserving the sign of zero. Each part is inspected once more in the same step in
 * which it is written, so a large value needs no copy that is safe from changes (ADR 0064).
 * Throws {@link NativeTextLimitError} as soon as the text is beyond the limits.
 */
export function encodeNativeText(value: unknown, limits: Partial<NativeTextLimits> = {}): string {
  if (!isJsonValue(value)) {
    throw invalid();
  }
  const { length: longest = Number.POSITIVE_INFINITY, members = Number.POSITIVE_INFINITY } = limits;
  const open: Level[] = [];
  const text: string[] = [];
  let length = 0;
  const write = (part: string, units = part.length) => {
    length += units;
    if (length > longest) {
      throw new NativeTextLimitError();
    }
    text.push(part);
  };
  /** Writes a scalar, or only the beginning of an array or a record. */
  const begin = (current: unknown) => {
    if (isScalar(current)) {
      write(Object.is(current, -0) ? '-0' : JSON.stringify(current));
      return;
    }
    const parts = typeof current === 'object' && current !== null ? partsOf(current) : undefined;
    if (parts === undefined) {
      throw invalid();
    }
    if (typeof parts !== 'number' && parts.length > members) {
      throw new NativeTextLimitError();
    }
    // Its end needs a place as well.
    write(typeof parts === 'number' ? '[' : '{', 2);
    open.push({ container: current as object, parts, next: 0 });
  };

  begin(value);
  for (let level = open.at(-1); level !== undefined; level = open.at(-1)) {
    const { container, parts, next } = level;
    if (next === countOf(parts)) {
      text.push(typeof parts === 'number' ? ']' : '}');
      open.pop();
      continue;
    }
    level.next += 1;
    const part = partOf(container, parts, next);
    if (part === undefined) {
      throw invalid();
    }
    if (next > 0) {
      write(',');
    }
    if (typeof parts !== 'number') {
      write(`${JSON.stringify(parts[next])}:`);
    }
    begin(part.value);
  }
  return text.join('');
}

const invalid = () => new TypeError('expected public JSON data');
