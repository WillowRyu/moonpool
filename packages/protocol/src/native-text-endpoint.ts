import type { JsonValue, Transport } from './index';
import { decodeNativeText, encodeNativeText } from './native-text';

/** Trusted native adapter controls for one admitted document. */
export interface NativeTextBinding {
  readonly documentGeneration: string;
  isActive(): boolean;
  sendText(text: string): void;
}

export function createNativeTextEndpoint(binding: NativeTextBinding) {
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

  function sendIfActive(frame: JsonValue): boolean {
    if (!isActive()) {
      return false;
    }
    const text = encodeNativeText(frame);
    if (!isActive()) {
      return false;
    }
    binding.sendText(text);
    return true;
  }

  const transport: Transport = {
    send(frame) {
      if (!sendIfActive(frame)) {
        throw new Error('native document endpoint is inactive');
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
    const decoded = decodeNativeText(text);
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

  return { transport, isActive, receiveVerifiedText, sendIfActive };
}
