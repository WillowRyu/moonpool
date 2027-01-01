/** Any value representable in JSON. The bridge carries nothing else. */
export type JsonValue =
  | null
  | boolean
  | number
  | string
  | JsonValue[]
  | { [key: string]: JsonValue };

/** JSON data without parts. */
export function isScalar(value: unknown): value is null | boolean | number | string {
  return (
    value === null ||
    typeof value === 'string' ||
    typeof value === 'boolean' ||
    (typeof value === 'number' && Number.isFinite(value))
  );
}

/** What an array or a record holds: how many parts, or their names. */
export type Parts = number | readonly string[];

export const countOf = (parts: Parts) => (typeof parts === 'number' ? parts : parts.length);

/**
 * `undefined` if this is no ordinary record or array, or if it has something that JSON would lose: a symbol, or a named
 * member of an array.
 */
export function partsOf(container: object): Parts | undefined {
  if (Array.isArray(container)) {
    const length: unknown = Object.getOwnPropertyDescriptor(container, 'length')?.value;
    // Dense arrays own every index plus their bookkeeping length. `partOf` finds a hole.
    return typeof length === 'number' && Reflect.ownKeys(container).length === length + 1
      ? length
      : undefined;
  }
  const prototype = Object.getPrototypeOf(container);
  const names = Reflect.ownKeys(container);
  return (prototype === Object.prototype || prototype === null) &&
    names.every((name) => typeof name === 'string')
    ? names
    : undefined;
}

/** `undefined` for a hole, for a hidden member, and for a getter, which is not evaluated. */
export function partOf(
  container: object,
  parts: Parts,
  at: number,
): { readonly value?: unknown } | undefined {
  const name = typeof parts === 'number' ? at : parts[at];
  const descriptor =
    name === undefined ? undefined : Object.getOwnPropertyDescriptor(container, name);
  return descriptor?.enumerable && Object.hasOwn(descriptor, 'value') ? descriptor : undefined;
}

/**
 * SPEC §6.3 / §9.6 / ADR 0008 — inspect JSON data without conversion.
 * Accept finite scalars, dense arrays, and ordinary records.
 * Do not mutate input, evaluate getters, or invoke toJSON.
 * This check does not impose size limits or prevent Proxy trap side effects.
 *
 * One text of a mini app can have a million arrays and records, so each of them costs no more here than its place in one
 * set (ADR 0064).
 */
export function isJsonValue(value: unknown): value is JsonValue {
  const containers = new Set<object>();
  let isTree = true;
  const accept = (part: unknown) => {
    if (typeof part !== 'object' || part === null) {
      return isScalar(part);
    }
    isTree = isTree && !containers.has(part);
    containers.add(part);
    return true;
  };

  try {
    if (!accept(value)) {
      return false;
    }
    // The loop also reaches what it adds itself.
    for (const container of containers) {
      const parts = partsOf(container);
      if (parts === undefined) {
        return false;
      }
      for (let at = 0; at < countOf(parts); at += 1) {
        const part = partOf(container, parts, at);
        if (part === undefined || !accept(part.value)) {
          return false;
        }
      }
    }
    // Completed objects may be shared. That is no cycle.
    return isTree || !hasCycle(containers);
  } catch {
    // Failed structural inspection cannot establish valid JSON data.
    return false;
  }
}

/** Takes away what has no place in any other, again and again. What is left in the end is inside of itself. */
function hasCycle(containers: ReadonlySet<object>): boolean {
  const inside = (container: object): object[] =>
    Object.values(container).filter((part) => typeof part === 'object' && part !== null);
  const places = new Map<object, number>();
  for (const container of containers) {
    for (const part of inside(container)) {
      places.set(part, (places.get(part) ?? 0) + 1);
    }
  }
  const removed = [...containers].filter((container) => !places.has(container));
  for (const container of removed) {
    for (const part of inside(container)) {
      const left = (places.get(part) ?? 0) - 1;
      places.set(part, left);
      if (left === 0) {
        removed.push(part);
      }
    }
  }
  return removed.length < containers.size;
}
