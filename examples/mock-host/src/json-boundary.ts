/** Host-only realm boundary, SPEC §8.1.1. Never apply this to inbound guest frames. */
import { isJsonValue, type JsonValue, snapshotJson } from '@moonpool/protocol';

const invalid = () => new TypeError('expected public JSON data');

export function encodeJson(value: unknown): string {
  const text = JSON.stringify(snapshotJson(value));
  if (typeof text !== 'string') {
    throw invalid();
  }
  return text;
}

export function decodeJson(text: unknown): JsonValue {
  if (typeof text !== 'string') {
    throw invalid();
  }
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    throw invalid();
  }
  if (!isJsonValue(value)) {
    throw invalid();
  }
  return value;
}
