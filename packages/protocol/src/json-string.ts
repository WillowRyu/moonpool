/**
 * The index after the string that starts at the given quote. One pattern for a whole string would
 * not do: on a long one V8 throws, and JavaScriptCore reports no match, which would end the scan.
 * The answer is 0 if the text ends before the string does.
 */
export function endOfString(text: string, start: number): number {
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
