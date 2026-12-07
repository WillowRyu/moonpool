import type { NativeTextBinding } from '@moonpool/protocol';
import { expect, it } from 'vitest';
import { createNativeHostEndpoint } from '../../host/src/native-entry';
import { createNativeClientEndpoint } from '../src/native-entry';

it('initializes over the verified native text endpoints', async () => {
  let receiveGuest: (text: string) => void = () => {};
  const host = createNativeHostEndpoint(
    {
      hostInfo: { name: 'fixture-host', version: '1.0.0', platform: 'ios' },
      manifest: {
        manifestVersion: 1,
        id: 'com.example.notes',
        name: 'Notes',
        version: '1.0.0',
        entry: 'index.html',
        protocolVersion: '0.2',
        permissions: ['storage'],
      },
      grantedScopes: ['storage'],
      environment: { locale: 'en', colorScheme: 'light' },
    },
    { documentGeneration: '1', isActive: () => true, sendText: (text) => receiveGuest(text) },
  );
  const guest = createNativeClientEndpoint({
    documentGeneration: '1',
    isActive: () => true,
    sendText: host.receiveVerifiedText,
  });
  receiveGuest = guest.receiveVerifiedText;

  await expect(guest.client.initialize()).resolves.toMatchObject({
    protocolVersion: '0.2',
    grantedScopes: ['storage'],
  });
});

it('requires a generation before creating a native client endpoint', () => {
  const incomplete = { isActive: () => true, sendText() {} } as unknown as NativeTextBinding;
  expect(() => createNativeClientEndpoint(incomplete)).toThrow(TypeError);
});
