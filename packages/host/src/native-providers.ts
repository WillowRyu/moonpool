import {
  decodeNativeText,
  encodeNativeText,
  isJsonObject,
  type JsonValue,
  NativeTextLimitError,
  PROFILE_METHODS,
  type ProfileGetResult,
  STORAGE_METHODS,
} from '@moonpool/protocol';
import {
  type HostCapabilities,
  type HostConfig,
  type ProfileProvider,
  type StorageProvider,
  StorageRefusal,
} from './index';
import { parseManifest } from './manifest';
import type { NativeServiceOutcome, NativeServiceProvider } from './native-service';

/**
 * JSON text, and for an HTTP response its body beside that, as it is. The same goes for the body of a request. Both can
 * be long, and written as JSON once more they would need several times their memory in the host app (ADR 0063).
 */
export type NativeAnswer = string | { readonly text: string; readonly bodyText: string };

/**
 * One call of a provider that the native host implements. The arguments and the
 * answer are strings, because only text crosses into native code. A call names
 * no app: the native side takes the app from the Portal it registered (§9.1).
 */
export type NativeProviderCall = (method: string, args: readonly string[]) => Promise<NativeAnswer>;

/**
 * Reads the configuration of one Portal from the native host's JSON text and
 * checks the whole manifest in it, before a guest loads (SPEC §7).
 * Throws the shared parser's `ManifestError`, which names the refusing field.
 */
export function parseNativeHostConfig(text: string): HostConfig {
  const config = JSON.parse(text);
  return { ...config, manifest: parseManifest(JSON.stringify(config.manifest)) };
}

/**
 * The capability providers of a native host. A provider that is not named in
 * `provided` stays empty, so the kernel answers `-32001` for it (SPEC §4.4).
 */
export function createNativeProviders(
  provided: readonly string[],
  call: NativeProviderCall,
): HostCapabilities {
  const capabilities: HostCapabilities = {};
  for (const name of provided) {
    switch (name) {
      case 'profile':
        capabilities.profile = nativeProfile(call);
        break;
      case 'storage':
        capabilities.storage = nativeStorage(call);
        break;
      case 'nativeService':
        capabilities.nativeService = nativeService(call);
        break;
      default:
        throw new TypeError('unknown native provider');
    }
  }
  return capabilities;
}

function nativeProfile(call: NativeProviderCall): ProfileProvider {
  return {
    async get() {
      const profile = decodeAnswer(await call(PROFILE_METHODS.GET, []));
      if (!isJsonObject(profile)) {
        throw invalidAnswer();
      }
      const { displayName, avatarUrl } = profile;
      if (
        typeof displayName !== 'string' ||
        (avatarUrl !== undefined && typeof avatarUrl !== 'string')
      ) {
        throw invalidAnswer();
      }
      const result: ProfileGetResult = { displayName };
      if (avatarUrl !== undefined) {
        result.avatarUrl = avatarUrl;
      }
      return result;
    },
  };
}

/**
 * Stored values travel as JSON text, so the native side keeps them without reading them. None of this is `async`: such a
 * function holds its arguments until the native side has answered (ADR 0064).
 */
function nativeStorage(call: NativeProviderCall): StorageProvider {
  return {
    get(_miniAppId, key) {
      return isPossibleKey(key)
        ? call(STORAGE_METHODS.GET, [key]).then(decodeAnswer)
        : Promise.resolve(null);
    },
    /** A refusal without a call is there at once. Native code counts on it (SPEC §4.8.1). */
    set(_miniAppId, key, value) {
      return call(STORAGE_METHODS.SET, [key, encodeEntry(key, value)]).then(checkChange);
    },
    delete(_miniAppId, key) {
      return isPossibleKey(key)
        ? call(STORAGE_METHODS.DELETE, [key]).then(checkChange)
        : Promise.resolve();
    },
  };
}

/** A stored change has nothing to say, so its answer is empty. */
function checkChange(answer: NativeAnswer): void {
  if (answer === 'storageFull') {
    throw new StorageRefusal('storageFull');
  }
  if (answer !== '') {
    throw invalidAnswer();
  }
}

/** ADR 0053: a value as JSON text in UTF-8, and two octets for each unit of its key. */
const maxEntryOctets = 1024 * 1024;

/** Whether there can be an entry with this key. Its value has one octet at least. */
function isPossibleKey(key: string): boolean {
  return 2 * key.length < maxEntryOctets;
}

/** Stops as soon as the value is too long, because a request can hold four times as much. */
function encodeEntry(key: string, value: JsonValue): string {
  try {
    const text = encodeNativeText(value, { length: maxEntryOctets });
    if (isEntry(key, text)) {
      return text;
    }
  } catch (error) {
    if (!(error instanceof NativeTextLimitError)) {
      throw error;
    }
  }
  throw new StorageRefusal('entryTooLarge');
}

function isEntry(key: string, text: string): boolean {
  let octets = 2 * key.length + text.length;
  // JSON text escapes each half of a surrogate pair that stands alone.
  for (let index = 0; index < text.length && octets <= maxEntryOctets; index += 1) {
    const unit = text.charCodeAt(index);
    const isHalfOfPair = unit >= 0xd800 && unit <= 0xdfff;
    if (unit >= 0x80) {
      octets += unit < 0x800 || isHalfOfPair ? 1 : 2;
    }
  }
  return octets <= maxEntryOctets;
}

/**
 * SPEC §6.5 — the cookie and HTTP methods. The kernel has checked their
 * parameters, and it reads and projects each outcome itself. Not `async` either.
 */
function nativeService(call: NativeProviderCall): NativeServiceProvider {
  return {
    invoke(_appId, method, { body, ...params }) {
      const args = [encodeNativeText(params)];
      if (typeof body === 'string') {
        args.push(body);
      }
      return call(method, args).then(decodeOutcome);
    },
  };
}

function decodeOutcome(answer: NativeAnswer): NativeServiceOutcome {
  const outcome = typeof answer === 'string' ? decodeAnswer(answer) : decodeResponse(answer);
  return outcome as NativeServiceOutcome;
}

function decodeResponse({ text, bodyText }: Exclude<NativeAnswer, string>): JsonValue {
  const outcome = decodeAnswer(text);
  if (!isJsonObject(outcome) || !isJsonObject(outcome.result)) {
    throw invalidAnswer();
  }
  return { ...outcome, result: { ...outcome.result, bodyText } };
}

function decodeAnswer(text: NativeAnswer): JsonValue {
  const decoded = decodeNativeText(text);
  if (decoded.kind !== 'value') {
    throw invalidAnswer();
  }
  return decoded.value as JsonValue;
}

/** The answer itself may hold private data, so no message quotes it. */
function invalidAnswer(): TypeError {
  return new TypeError('invalid native provider answer');
}
