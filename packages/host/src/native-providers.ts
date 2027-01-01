import {
  decodeNativeText,
  encodeNativeText,
  isJsonObject,
  type JsonValue,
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
 * One call of a provider that the native host implements. The arguments and the
 * answer are strings, because only text crosses into native code. A call names
 * no app: the native side takes the app from the Portal it registered (§9.1).
 */
export type NativeProviderCall = (method: string, args: readonly string[]) => Promise<string>;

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

/** Stored values travel as JSON text, so the native side keeps them without reading them. */
function nativeStorage(call: NativeProviderCall): StorageProvider {
  return {
    async get(_miniAppId, key) {
      return decodeAnswer(await call(STORAGE_METHODS.GET, [key]));
    },
    /** Not `async`, so that a refusal without a call is there at once. Native code counts on it (SPEC §4.8.1). */
    set(_miniAppId, key, value) {
      const text = encodeNativeText(value);
      if (!isEntry(key, text)) {
        throw new StorageRefusal('entryTooLarge');
      }
      return call(STORAGE_METHODS.SET, [key, text]).then(checkChange);
    },
    async delete(_miniAppId, key) {
      checkChange(await call(STORAGE_METHODS.DELETE, [key]));
    },
  };
}

/** A stored change has nothing to say, so its answer is empty. */
function checkChange(answer: string): void {
  if (answer === 'storageFull') {
    throw new StorageRefusal('storageFull');
  }
  if (answer !== '') {
    throw invalidAnswer();
  }
}

/** ADR 0053: a value as JSON text in UTF-8, and two octets for each unit of its key. */
const maxEntryOctets = 1024 * 1024;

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
 * parameters, and it reads and projects each outcome itself.
 */
function nativeService(call: NativeProviderCall): NativeServiceProvider {
  return {
    async invoke(_appId, method, params) {
      return decodeAnswer(await call(method, [encodeNativeText(params)])) as NativeServiceOutcome;
    },
  };
}

function decodeAnswer(text: string): JsonValue {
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
