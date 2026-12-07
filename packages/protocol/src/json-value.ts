/** Any value representable in JSON. The bridge carries nothing else. */
export type JsonValue =
  | null
  | boolean
  | number
  | string
  | JsonValue[]
  | { [key: string]: JsonValue };

type JsonValueTask = { kind: 'visit'; value: unknown } | { kind: 'complete'; value: object };

/**
 * SPEC §6.3 / §9.6 / ADR 0008 — inspect JSON data without conversion.
 * Accept finite scalars, dense arrays, and ordinary records.
 * Do not mutate input, evaluate getters, or invoke toJSON.
 * An explicit stack supports deep data; completed objects may be shared.
 * This check does not impose size limits or prevent Proxy trap side effects.
 */
export function isJsonValue(value: unknown): value is JsonValue {
  const tasks: JsonValueTask[] = [{ kind: 'visit', value }];
  const states = new Map<object, 'visiting' | 'valid'>();

  try {
    while (tasks.length > 0) {
      const task = tasks.pop();
      // pop() can return undefined in its TypeScript signature.
      if (task === undefined) {
        return false;
      }

      if (task.kind === 'complete') {
        states.set(task.value, 'valid');
        continue;
      }

      const current = task.value;

      // null is valid JSON; storage's top-level null rule is separate.
      if (current === null || typeof current === 'string' || typeof current === 'boolean') {
        continue;
      }

      if (typeof current === 'number') {
        if (!Number.isFinite(current)) {
          return false;
        }
        continue;
      }

      // Reject undefined, functions, symbols, and bigint.
      if (typeof current !== 'object') {
        return false;
      }

      const state = states.get(current);
      if (state === 'visiting') {
        return false;
      }

      if (state === 'valid') {
        continue;
      }

      const array = Array.isArray(current);
      const keys = Reflect.ownKeys(current);
      let arrayLength = 0;

      if (array) {
        const length: unknown = Object.getOwnPropertyDescriptor(current, 'length')?.value;
        // Dense arrays own every index plus their bookkeeping length.
        if (typeof length !== 'number' || keys.length !== length + 1) {
          return false;
        }
        arrayLength = length;
      } else {
        const prototype = Object.getPrototypeOf(current);
        if (prototype !== Object.prototype && prototype !== null) {
          return false;
        }
      }

      states.set(current, 'visiting');
      // The stack processes children before this completion task.
      tasks.push({ kind: 'complete', value: current });

      for (const key of keys) {
        if (typeof key !== 'string') {
          return false;
        }
        if (array && key === 'length') {
          continue;
        }

        if (array) {
          const index = Number(key);
          // Reject named members and non-canonical index spellings.
          if (
            !Number.isInteger(index) ||
            index < 0 ||
            index >= arrayLength ||
            String(index) !== key
          ) {
            return false;
          }
        }

        const descriptor = Object.getOwnPropertyDescriptor(current, key);
        // Inspect stored data without executing an accessor.
        if (
          descriptor === undefined ||
          !descriptor.enumerable ||
          !Object.hasOwn(descriptor, 'value')
        ) {
          return false;
        }

        tasks.push({ kind: 'visit', value: descriptor.value });
      }
    }

    return true;
  } catch {
    // Failed structural inspection cannot establish valid JSON data.
    return false;
  }
}

const invalid = () => new TypeError('expected public JSON data');

export function snapshotJson(value: unknown): JsonValue {
  if (!isJsonValue(value)) {
    throw invalid();
  }

  const copies = new Map<object, JsonValue>();
  const work: Array<{ source: object; target: object }> = [];
  const copy = (current: unknown): JsonValue => {
    if (current === null || typeof current === 'string' || typeof current === 'boolean') {
      return current;
    }
    if (typeof current === 'number' && Number.isFinite(current)) {
      return current;
    }
    if (typeof current !== 'object' || current === null) {
      throw invalid();
    }
    const known = copies.get(current);
    if (known !== undefined) {
      return known;
    }
    const target: JsonValue = Array.isArray(current) ? [] : {};
    // Remove inherited toJSON, including on arrays, before using JSON.stringify.
    Object.setPrototypeOf(target, null);
    copies.set(current, target);
    work.push({ source: current, target });
    return target;
  };

  const snapshot = copy(value);
  while (work.length > 0) {
    const next = work.pop();
    if (next === undefined) {
      throw invalid();
    }
    for (const key of Reflect.ownKeys(next.source)) {
      if (Array.isArray(next.source) && key === 'length') {
        continue;
      }
      const descriptor = Object.getOwnPropertyDescriptor(next.source, key);
      if (
        typeof key !== 'string' ||
        descriptor === undefined ||
        !descriptor.enumerable ||
        !('value' in descriptor)
      ) {
        throw invalid();
      }
      Object.defineProperty(next.target, key, {
        value: copy(descriptor.value),
        enumerable: true,
        writable: true,
        configurable: true,
      });
    }
  }
  // Recheck the detached snapshot; reflective source data must not bypass validation.
  if (!isJsonValue(snapshot)) {
    throw invalid();
  }
  return snapshot;
}
