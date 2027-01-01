import { endOfString } from './json-string';

/**
 * No engine has trouble with this many levels. `JSON.parse` of V8 calls itself for each one, and where the
 * stack of its thread is smaller than V8 believes, a deep text ends the whole process (ADR 0057).
 */
const PLAIN_LEVELS = 100;

type Container = { end: string; value: unknown; name?: string };

/** What the brackets, colons and strings of a text say about it, before anything is built from it. */
export type JsonOutline = {
  /** How many levels are open at the same time. */
  levels: number;
  /** How many members its largest object has. */
  members: number;
  /** Whether each level and each string has its end. If not, the text is no JSON. */
  ends: boolean;
};

/** Unit by unit, because a pattern takes twice as long for a text of brackets in an engine without a JIT. */
export function outlineJson(text: string): JsonOutline {
  /** The members so far of each open object. An array has none, and adding to NaN changes nothing. */
  const open: number[] = [];
  let levels = 0;
  let members = 0;
  let ends = true;
  for (let at = 0; at < text.length; at += 1) {
    const unit = text.charCodeAt(at);
    switch (unit) {
      case 0x22: // "
        at = endOfString(text, at) - 1;
        if (at < 0) {
          return { levels, members, ends: false };
        }
        break;
      case 0x3a: {
        // :
        const sofar = open.pop();
        if (sofar !== undefined) {
          open.push(sofar + 1);
          members = sofar + 1 > members ? sofar + 1 : members;
        }
        break;
      }
      case 0x7b: // {
      case 0x5b: // [
        open.push(unit === 0x7b ? 0 : Number.NaN);
        levels = Math.max(levels, open.length);
        break;
      case 0x7d: // }
      case 0x5d: // ]
        ends = open.pop() !== undefined && ends;
    }
  }
  return { levels, members, ends: ends && open.length === 0 };
}

/** `JSON.parse`, with any number of levels. */
export function parseJson(text: string, outline = outlineJson(text)): unknown {
  if (!outline.ends) {
    throw new SyntaxError('a level or a string without its end');
  }
  return outline.levels > PLAIN_LEVELS ? parseLevels(text) : JSON.parse(text);
}

/** Keeps the open levels in a list. The engine still reads each name and each value without parts. */
function parseLevels(text: string): unknown {
  const next = tokensOf(text);
  const open: Container[] = [];
  let token = next();
  for (;;) {
    let value: unknown;
    if (token === '[' || token === '{') {
      const container: Container =
        token === '[' ? { end: ']', value: [] } : { end: '}', value: {} };
      const isObject = token === '{';
      token = next();
      if (token !== container.end) {
        if (isObject) {
          container.name = nameOf(token, next);
          token = next();
        }
        open.push(container);
        continue;
      }
      value = container.value;
    } else {
      value = JSON.parse(token);
    }

    // The value is complete, and with it perhaps the one that it belongs to.
    for (;;) {
      const container = open.at(-1);
      token = next();
      if (container === undefined) {
        if (token !== '') {
          throw new SyntaxError('text after the value');
        }
        return value;
      }
      add(container, value);
      if (token === ',') {
        if (container.name !== undefined) {
          container.name = nameOf(next(), next);
        }
        token = next();
        break;
      }
      if (token !== container.end) {
        throw new SyntaxError('neither another part nor the end');
      }
      // The first part of an array makes V8 set aside room for 17. A copy has only the room that it needs.
      value = Array.isArray(container.value) ? container.value.slice() : container.value;
      open.pop();
    }
  }
}

function nameOf(token: string, next: () => string): string {
  if (!token.startsWith('"') || next() !== ':') {
    throw new SyntaxError('no name');
  }
  return JSON.parse(token);
}

function add({ value: container, name }: Container, value: unknown) {
  if (name === undefined) {
    (container as unknown[]).push(value);
  } else {
    // An assignment to `__proto__` would not make a member.
    Object.defineProperty(container, name, {
      value,
      configurable: true,
      enumerable: true,
      writable: true,
    });
  }
}

/** Each call gives the next bracket, comma, colon, string or other word, and an empty text at the end. */
function tokensOf(text: string): () => string {
  // Each finds one character. A pattern for many of them can fail on a long text.
  const visible = /[^ \t\r\n]/gu;
  const delimiter = /[ \t\r\n{}[\]:,"]/gu;
  let at = 0;
  const seek = (pattern: RegExp, start: number) => {
    pattern.lastIndex = start;
    return pattern.exec(text)?.index ?? text.length;
  };
  return () => {
    const start = seek(visible, at);
    const first = text.charAt(start);
    if (first === '"') {
      at = endOfString(text, start);
      if (at === 0) {
        throw new SyntaxError('a string without its end');
      }
    } else {
      at = '{}[]:,'.includes(first) ? start + 1 : seek(delimiter, start);
    }
    return text.slice(start, at);
  };
}
