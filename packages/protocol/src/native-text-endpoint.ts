import type { JsonValue, Transport } from './index';
import {
  decodeGuestText,
  decodeNativeText,
  encodeNativeText,
  NATIVE_TEXT_LIMITS,
} from './native-text';

/** Trusted native adapter controls for one admitted document. */
export interface NativeTextBinding {
  readonly documentGeneration: string;
  isActive(): boolean;
  sendText(text: string): void;
}

/**
 * `side` is the one that this endpoint belongs to. The host reads the texts of a guest, which have limits, and
 * each side keeps to its own limits when it writes (SPEC §4.8.1).
 */
export function createNativeTextEndpoint(binding: NativeTextBinding, side: 'host' | 'guest') {
  const listeners = new Set<(message: JsonValue) => void>();
  let closed = false;

  function close(): void {
    closed = true;
    listeners.clear();
  }

  function isActive(): boolean {
    if (closed) {
      return false;
    }
    try {
      if (binding.isActive() === true) {
        return !closed;
      }
    } catch {
      // Failed verification retires this endpoint.
    }
    close();
    return false;
  }

  /** Throws a `NativeTextLimitError` for a frame that is beyond the limits of this side. */
  function encode(frame: JsonValue): string {
    return encodeNativeText(frame, NATIVE_TEXT_LIMITS[side]);
  }

  function sendIfActive(frame: JsonValue): boolean {
    if (!isActive()) {
      return false;
    }
    const text = encode(frame);
    if (!isActive()) {
      return false;
    }
    binding.sendText(text);
    return true;
  }

  /** For a text that this endpoint has encoded before. */
  function sendText(text: string): void {
    if (!isActive()) {
      throw inactive();
    }
    binding.sendText(text);
  }

  const transport: Transport = {
    send(frame) {
      if (!sendIfActive(frame)) {
        throw inactive();
      }
    },
    onMessage(handler) {
      if (isActive()) {
        listeners.add(handler);
      }
      return () => {
        listeners.delete(handler);
      };
    },
    close,
  };

  /** The native caller verifies the actual sender before calling this entry. */
  function receiveVerifiedText(text: unknown) {
    if (!isActive()) {
      return 'inactive';
    }
    const decoded = side === 'host' ? decodeGuestText(text) : decodeNativeText(text);
    if (decoded.kind === 'value') {
      for (const handler of listeners) {
        if (!isActive()) {
          break;
        }
        // The kernel still owns staged validation of a decoded candidate.
        handler(decoded.value as JsonValue);
      }
    }
    return decoded.kind;
  }

  return { transport, isActive, receiveVerifiedText, sendIfActive, encode, sendText };
}

const inactive = () => new Error('native document endpoint is inactive');
