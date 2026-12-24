export type NativeTextDecodeResult =
  | { kind: 'value'; value: unknown }
  | { kind: 'malformed' }
  | { kind: 'duplicate-member' };

/** SPEC §4.8 — decode text after the adapter verifies the document binding. */
export function decodeNativeText(text: unknown): NativeTextDecodeResult {
  if (typeof text !== 'string') {
    return { kind: 'malformed' };
  }

  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return { kind: 'malformed' };
  }
  return hasDuplicateMemberNames(text) ? { kind: 'duplicate-member' } : { kind: 'value', value };
}

/** Scan already validated syntax, decoding member names before comparing them. */
function hasDuplicateMemberNames(text: string): boolean {
  const tokens = /["{}[\]]/gu;
  const memberSeparator = /[ \t\r\n]*:/y;
  const scopes: (Set<string> | undefined)[] = [];

  for (let match = tokens.exec(text); match !== null; match = tokens.exec(text)) {
    const token = match[0];
    if (token === '{' || token === '[') {
      scopes.push(token === '{' ? new Set() : undefined);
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
    const name: string = JSON.parse(text.slice(match.index, end));
    if (names.has(name)) {
      return true;
    }
    names.add(name);
  }
  return false;
}

/**
 * The index after the string that starts at the given quote. One pattern for a whole string would
 * not do: on a long one V8 throws, and JavaScriptCore reports no match, which would end the scan.
 */
function endOfString(text: string, start: number): number {
  let quote = text.indexOf('"', start + 1);
  while (isEscaped(text, quote)) {
    quote = text.indexOf('"', quote + 1);
  }
  return quote + 1;
}

/** An odd number of backslashes before a character escapes it. */
function isEscaped(text: string, index: number): boolean {
  let first = index;
  while (text[first - 1] === '\\') {
    first -= 1;
  }
  return (index - first) % 2 === 1;
}

import { type JsonValue, snapshotJson } from './json-value';

type TextPart = { value: JsonValue } | { literal: string };

/** SPEC §4.8 — serialize a detached snapshot, preserving the sign of zero. */
export function encodeNativeText(value: unknown): string {
  const pending: TextPart[] = [{ value: snapshotJson(value) }];
  const text: string[] = [];

  for (let part = pending.pop(); part !== undefined; part = pending.pop()) {
    if ('literal' in part) {
      text.push(part.literal);
      continue;
    }
    const current = part.value;
    if (current === null || typeof current !== 'object') {
      text.push(Object.is(current, -0) ? '-0' : JSON.stringify(current));
      continue;
    }

    const array = Array.isArray(current);
    text.push(array ? '[' : '{');
    pending.push({ literal: array ? ']' : '}' });
    let hasLaterEntry = false;
    for (const [name, child] of Object.entries(current).reverse()) {
      if (hasLaterEntry) {
        pending.push({ literal: ',' });
      }
      pending.push({ value: child });
      if (!array) {
        pending.push({ literal: `${JSON.stringify(name)}:` });
      }
      hasLaterEntry = true;
    }
  }
  return text.join('');
}
