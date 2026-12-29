import { endOfString } from './json-string';
import { type JsonValue, snapshotJson } from './json-value';
import { parseJson } from './nested-json';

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
    value = parseJson(text);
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
    // V8's hash of a string like "65536" is no secret, so a sender could choose names that are slow to tell apart.
    // With a point before them they are strings like all others.
    const name: string = JSON.parse(`".${text.slice(match.index + 1, end)}`);
    if (names.has(name)) {
      return true;
    }
    names.add(name);
  }
  return false;
}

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
