function isPort(port: string | undefined): boolean {
  return port === undefined || (Number(port) >= 1 && Number(port) <= 65535);
}

function isCanonicalHost(host: string): boolean {
  const trailingDot = host.endsWith('.');
  const labels = (trailingDot ? host.slice(0, -1) : host).split('.');
  if (labels.some((label) => !/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/u.test(label))) {
    return false;
  }

  const last = labels.at(-1);
  if (last !== undefined && /^(?:[0-9]+|0x[0-9a-f]+)$/u.test(last)) {
    return (
      !trailingDot &&
      labels.length === 4 &&
      labels.every((label) => /^(?:0|[1-9][0-9]{0,2})$/u.test(label) && Number(label) <= 255)
    );
  }
  return true;
}

function isIpv6(address: string): boolean {
  const [left = '', right, extra] = address.split('::');
  if (extra !== undefined) {
    return false;
  }
  const leading = left === '' ? [] : left.split(':');
  const trailing = right === undefined || right === '' ? [] : right.split(':');
  const parts = [...leading, ...trailing];
  if (parts.some((part) => !/^[0-9a-f]{1,4}$/u.test(part))) {
    return false;
  }
  if (right === undefined ? parts.length !== 8 : parts.length >= 8) {
    return false;
  }

  const expanded = [...leading, ...Array<string>(8 - parts.length).fill('0'), ...trailing];
  // The native service profile excludes IPv4-mapped literals.
  return (
    !expanded.slice(0, 5).every((part) => Number.parseInt(part, 16) === 0) ||
    Number.parseInt(expanded[5] ?? '', 16) !== 0xffff
  );
}

/**
 * Provisional like the limits of the native client (ADR 0046). OkHttp takes ten seconds to read some URLs of a
 * million characters, and it has to read a URL before anybody can tell whether it is approved.
 */
const maxUrlLength = 8192;

/** Lexical parameter check only. The native provider prepares and authorizes the target once. */
export function isHttpsServiceTarget(url: unknown): url is string {
  if (
    typeof url !== 'string' ||
    url.length > maxUrlLength ||
    url.slice(0, 8).toLowerCase() !== 'https://' ||
    // `Cs` is half of a surrogate pair: it has no UTF-8 form, so a client would send another URL.
    /[\s\p{Cc}\p{Cs}\\#]|%(?![0-9a-fA-F]{2})/u.test(url)
  ) {
    return false;
  }

  const authority = url.slice(8).split(/[/?]/u, 1)[0] ?? '';
  const literal = /^\[([0-9a-f:]+)\](?::([0-9]+))?$/u.exec(authority);
  if (literal?.[1] !== undefined) {
    return isIpv6(literal[1]) && isPort(literal[2]);
  }
  const named = /^([a-z0-9.-]+)(?::([0-9]+))?$/u.exec(authority);
  return named?.[1] !== undefined && isCanonicalHost(named[1]) && isPort(named[2]);
}
