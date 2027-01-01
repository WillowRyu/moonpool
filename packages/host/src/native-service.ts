import {
  COOKIE_METHODS,
  ERROR_CODES,
  HTTP_METHODS,
  hasOnlyParamKeys,
  isJsonObject,
  type JsonRpcResponse,
  type JsonValue,
  snapshotJson,
} from '@moonpool/protocol';
import { isHttpsServiceTarget } from './service-target';

type JsonRecord = Record<string, JsonValue>;
export type CapabilityReply =
  | { result: JsonValue }
  | { error: NonNullable<JsonRpcResponse['error']> };

const parameters = {
  [HTTP_METHODS.REQUEST]: ['url', 'method', 'headers', 'body', 'credentials'],
  [HTTP_METHODS.RESET_SESSION]: [],
  [COOKIE_METHODS.GET]: ['url'],
  [COOKIE_METHODS.SET]: ['url', 'name', 'value', 'path', 'maxAge'],
  [COOKIE_METHODS.DELETE]: ['url', 'name', 'domain', 'path', 'hostOnly'],
} as const;

export type NativeServiceMethod = keyof typeof parameters;
type CookieMethod = (typeof COOKIE_METHODS)[keyof typeof COOKIE_METHODS];
export type NativeServiceOutcome =
  | { kind: 'result'; result: JsonValue }
  | {
      kind: 'invalidParams' | 'denied' | 'unavailable' | 'network' | 'sessionReset' | 'storageFull';
    };

/** Trusted provider: verify the prepared target against the app registry before native I/O. */
export interface NativeServiceProvider {
  invoke(
    appId: string,
    method: NativeServiceMethod,
    params: JsonRecord,
  ): Promise<NativeServiceOutcome>;
}

const methods = new Set(['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS']);
const forbiddenHeaders = new Set([
  'cookie',
  'cookie2',
  'host',
  'origin',
  'content-length',
  'transfer-encoding',
  'connection',
  'te',
  'upgrade',
  'keep-alive',
]);
const responseFields = [
  'cache-control',
  'content-type',
  'date',
  'location',
  'retry-after',
  'server',
  'www-authenticate',
];

// C04 D1: what a response cookie may have, a script cookie may have too. All of it is ASCII.
const maxCookieOctets = 4096;
const maxCookiePathOctets = 1024;

/**
 * Of all header fields of a request, each with 32 octets besides its name and value, as HTTP/2 counts them
 * (RFC 9113 §6.5.2). The native client has the other limits (ADR 0046, 0061).
 */
const maxHeaderListOctets = 64 * 1024;

function isToken(value: JsonValue | undefined): value is string {
  return (
    typeof value === 'string' && /^[!#$%&'*+.^_\x60|~0-9A-Za-z-]+$/u.exec(value)?.[0] === value
  );
}

export function isNativeServiceMethod(method: string): method is NativeServiceMethod {
  return Object.hasOwn(parameters, method);
}

function isUtf8Text(text: string): boolean {
  for (let index = 0; index < text.length; index += 1) {
    const unit = text.charCodeAt(index);
    if (unit >= 0xd800 && unit <= 0xdbff) {
      const low = text.charCodeAt(index + 1);
      if (!(low >= 0xdc00 && low <= 0xdfff)) {
        return false;
      }
      index += 1;
    } else if (unit >= 0xdc00 && unit <= 0xdfff) {
      return false;
    }
  }
  return true;
}

function normalizeHeaders(value: JsonValue | undefined): JsonRecord | undefined {
  if (!isJsonObject(value)) {
    return undefined;
  }

  const headers: JsonRecord = Object.create(null);
  let octets = 0;
  for (const [name, field] of Object.entries(value)) {
    if (typeof field !== 'string') {
      return undefined;
    }
    octets += name.length + field.length + 32;
    const lower = name.toLowerCase();
    if (
      octets > maxHeaderListOctets ||
      !isToken(name) ||
      /[^\t\x20-\x7e]/u.test(field) ||
      Object.hasOwn(headers, lower) ||
      forbiddenHeaders.has(lower) ||
      lower.startsWith('sec-') ||
      lower.startsWith('proxy-')
    ) {
      return undefined;
    }
    // Spaces and tabs are the only white space that is left.
    headers[lower] = field.trim();
  }
  return headers;
}

function prepareCookieParams(
  method: CookieMethod,
  url: string,
  params: JsonRecord,
): JsonRecord | undefined {
  if (method === COOKIE_METHODS.GET) {
    return { url };
  }
  const { name } = params;
  const path = params.path === undefined && method === COOKIE_METHODS.SET ? '/' : params.path;
  if (
    !isToken(name) ||
    typeof path !== 'string' ||
    /^\/[\x20-\x3a\x3c-\x7e]*$/u.exec(path)?.[0] !== path
  ) {
    return undefined;
  }
  if (method === COOKIE_METHODS.DELETE) {
    const { domain, hostOnly } = params;
    if (
      typeof domain !== 'string' ||
      /^[a-z0-9.:[\]-]+$/u.exec(domain)?.[0] !== domain ||
      typeof hostOnly !== 'boolean'
    ) {
      return undefined;
    }
    return { url, name, domain, path, hostOnly };
  }
  const { value, maxAge } = params;
  if (
    /^__(secure|host)-/i.test(name) ||
    typeof value !== 'string' ||
    /^[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]*$/u.exec(value)?.[0] !== value ||
    name.length + value.length > maxCookieOctets ||
    path.length > maxCookiePathOctets ||
    (maxAge !== undefined && !Number.isSafeInteger(maxAge))
  ) {
    return undefined;
  }
  return maxAge === undefined ? { url, name, path, value } : { url, name, path, value, maxAge };
}

/** Called after the common JSON and scope gates. Native URL authorization follows this shape check. */
export function prepareNativeServiceParams(
  method: NativeServiceMethod,
  input: JsonRecord | undefined,
): JsonRecord | undefined {
  let params: JsonValue | undefined;
  try {
    params = input === undefined ? undefined : snapshotJson(input);
  } catch {
    return undefined;
  }
  if (params !== undefined && !isJsonObject(params)) {
    return undefined;
  }
  if (!hasOnlyParamKeys(params, parameters[method])) {
    return undefined;
  }
  if (method === HTTP_METHODS.RESET_SESSION) {
    return {};
  }
  if (params === undefined || !isHttpsServiceTarget(params.url)) {
    return undefined;
  }
  if (method !== HTTP_METHODS.REQUEST) {
    return prepareCookieParams(method, params.url, params);
  }
  const { url, method: verb = 'GET', credentials = 'include', body, headers } = params;
  if (
    typeof verb !== 'string' ||
    !methods.has(verb) ||
    (credentials !== 'include' && credentials !== 'omit')
  ) {
    return undefined;
  }
  const request: JsonRecord = { url, method: verb, credentials };
  if (body !== undefined) {
    if (typeof body !== 'string' || verb === 'GET' || verb === 'HEAD' || !isUtf8Text(body)) {
      return undefined;
    }
    request.body = body;
  }
  if (headers !== undefined) {
    const normalized = normalizeHeaders(headers);
    if (normalized === undefined) {
      return undefined;
    }
    request.headers = normalized;
  }
  return request;
}

function projectResult(method: NativeServiceMethod, result: JsonValue | undefined): JsonValue {
  if (method !== HTTP_METHODS.REQUEST && method !== COOKIE_METHODS.GET) {
    return {};
  }
  if (!isJsonObject(result)) {
    throw new TypeError('invalid native service result');
  }
  if (method === COOKIE_METHODS.GET) {
    if (!Array.isArray(result.cookies)) {
      throw new TypeError('invalid native cookies result');
    }
    return { cookies: Object.values(result.cookies).map(projectCookie) };
  }
  const { status, headers, bodyText } = result;
  if (
    typeof status !== 'number' ||
    !Number.isInteger(status) ||
    status < 200 ||
    status > 599 ||
    typeof bodyText !== 'string' ||
    !isUtf8Text(bodyText) ||
    !isJsonObject(headers)
  ) {
    throw new TypeError('invalid native HTTP result');
  }
  const projected: JsonRecord = {};
  for (const field of responseFields) {
    if (!Object.hasOwn(headers, field)) {
      continue;
    }
    const value = headers[field];
    if (typeof value !== 'string' || /[\r\n\0]/u.test(value)) {
      throw new TypeError('invalid native HTTP header result');
    }
    projected[field] = value;
  }
  return { status, headers: projected, bodyText };
}

function projectCookie(cookie: JsonValue): JsonValue {
  if (
    !isJsonObject(cookie) ||
    !hasOnlyParamKeys(cookie, ['name', 'value', 'domain', 'path', 'hostOnly'])
  ) {
    throw new TypeError('invalid native cookie result');
  }
  const { name, value, domain, path, hostOnly } = cookie;
  if (
    typeof name !== 'string' ||
    typeof value !== 'string' ||
    typeof domain !== 'string' ||
    typeof path !== 'string' ||
    typeof hostOnly !== 'boolean'
  ) {
    throw new TypeError('invalid native cookie fields');
  }
  return { name, value, domain, path, hostOnly };
}

export function projectNativeServiceOutcome(
  method: NativeServiceMethod,
  value: unknown,
): CapabilityReply {
  const outcome = snapshotJson(value);
  if (!isJsonObject(outcome) || !Object.hasOwn(outcome, 'kind')) {
    throw new TypeError('invalid native service outcome');
  }
  switch (outcome.kind) {
    case 'result':
      return { result: projectResult(method, outcome.result) };
    case 'invalidParams':
      return { error: { code: ERROR_CODES.INVALID_PARAMS, message: 'Invalid params' } };
    case 'denied':
      return { error: { code: ERROR_CODES.PERMISSION_DENIED, message: 'Permission denied' } };
    case 'unavailable':
      return {
        error: { code: ERROR_CODES.CAPABILITY_UNAVAILABLE, message: 'Capability unavailable' },
      };
    case 'network':
    case 'sessionReset':
    case 'storageFull':
      return {
        error: {
          code: ERROR_CODES.HOST_UNAVAILABLE,
          message: 'Host unavailable',
          data: { reason: outcome.kind },
        },
      };
    default:
      throw new TypeError('invalid native service outcome');
  }
}
