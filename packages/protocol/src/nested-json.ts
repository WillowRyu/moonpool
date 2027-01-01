import { endOfString } from './json-string';

/**
 * No engine has trouble with this many levels. `JSON.parse` of V8 calls itself for each one, and where the
 * stack of its thread is smaller than V8 believes, a deep text ends the whole process (ADR 0057).
 */
const PLAIN_LEVELS = 100;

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

/** Keeps the open levels in lists. The engine still reads each name and each value without parts. */
function parseLevels(text: string): unknown {
  const next = tokensOf(text);
  // All that the open levels have so far, one after the other. In an object each value comes after its name. An array
  // for each level instead would be larger than what it holds, and a text can have a million of them (ADR 0064).
  const parts: unknown[] = [];
  const starts: number[] = [];
  const ends: string[] = [];
  let token = next();
  for (;;) {
    let value: unknown;
    if (token === '[' || token === '{') {
      const end = token === '[' ? ']' : '}';
      token = next();
      if (token !== end) {
        starts.push(parts.length);
        ends.push(end);
        if (end === '}') {
          parts.push(nameOf(token, next));
          token = next();
        }
        continue;
      }
      value = end === ']' ? [] : {};
    } else {
      value = JSON.parse(token);
    }

    // The value is complete, and with it perhaps the one that it belongs to.
    for (;;) {
      const end = ends.at(-1);
      token = next();
      if (end === undefined) {
        if (token !== '') {
          throw new SyntaxError('text after the value');
        }
        return value;
      }
      parts.push(value);
      if (token === ',') {
        if (end === '}') {
          parts.push(nameOf(next(), next));
        }
        token = next();
        break;
      }
      if (token !== end) {
        throw new SyntaxError('neither another part nor the end');
      }
      ends.pop();
      const own = parts.splice(starts.pop() ?? 0);
      value = end === ']' ? own : recordOf(own);
    }
  }
}

function nameOf(token: string, next: () => string): string {
  if (!token.startsWith('"') || next() !== ':') {
    throw new SyntaxError('no name');
  }
  return JSON.parse(token);
}

function recordOf(namesAndValues: readonly unknown[]): object {
  const record = {};
  for (let at = 0; at < namesAndValues.length; at += 2) {
    // An assignment to `__proto__` would not make a member.
    Object.defineProperty(record, namesAndValues[at] as string, {
      value: namesAndValues[at + 1],
      configurable: true,
      enumerable: true,
      writable: true,
    });
  }
  return record;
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
