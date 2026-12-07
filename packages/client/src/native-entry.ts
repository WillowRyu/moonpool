import {
  createNativeTextEndpoint,
  isDocumentGeneration,
  type NativeTextBinding,
} from '@moonpool/protocol';
import { createClient } from './index';

export { NATIVE_PROTOCOL_VERSION } from '@moonpool/protocol';

/** The native caller gives the mini app only the returned Client. */
export function createNativeClientEndpoint(binding: NativeTextBinding, timeoutMs?: number) {
  const { documentGeneration } = binding;
  if (!isDocumentGeneration(documentGeneration)) {
    throw new TypeError('native client requires a document generation');
  }
  const endpoint = createNativeTextEndpoint(binding);
  const client = createClient({
    transport: endpoint.transport,
    documentGeneration,
    timeoutMs,
  });
  return {
    client,
    receiveVerifiedText(text: unknown) {
      endpoint.receiveVerifiedText(text);
    },
  };
}
