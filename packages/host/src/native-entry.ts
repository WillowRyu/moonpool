import { createNativeTextEndpoint, ERROR_CODES, type NativeTextBinding } from '@moonpool/protocol';
import { createHost, type HostConfig, type HostConnectionOptions } from './index';

export { NATIVE_PROTOCOL_VERSION } from '@moonpool/protocol';
export {
  createNativeProviders,
  type NativeAnswer,
  type NativeProviderCall,
  parseNativeHostConfig,
} from './native-providers';

/** Host-only: the caller owns and verifies the native document binding. */
export function createNativeHostEndpoint(
  config: HostConfig,
  binding: NativeTextBinding,
  onCloseRequested?: HostConnectionOptions['onCloseRequested'],
) {
  const { documentGeneration } = binding;
  const endpoint = createNativeTextEndpoint(binding, 'host');
  const connection = createHost(config).connect(endpoint.transport, {
    documentBinding: {
      documentGeneration,
      isActive: endpoint.isActive,
    },
    onCloseRequested,
  });
  return {
    ...connection,
    receiveVerifiedText(text: unknown) {
      if (endpoint.receiveVerifiedText(text) === 'malformed') {
        endpoint.sendIfActive({
          jsonrpc: '2.0',
          id: null,
          documentGeneration,
          error: { code: ERROR_CODES.PARSE_ERROR, message: 'Parse error' },
        });
      }
    },
    close: endpoint.transport.close,
  };
}
