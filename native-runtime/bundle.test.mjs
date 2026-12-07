import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

async function load(role) {
  const source = await readFile(new URL(`./dist/${role}/${role}.js`, import.meta.url), 'utf8');
  const realm = vm.createContext({ setTimeout, clearTimeout, queueMicrotask });
  vm.runInContext(source, realm);
  return realm;
}

test('the separate native bundles complete a bound JSON text handshake', async () => {
  const [hostRealm, guestRealm] = await Promise.all([load('host'), load('client')]);
  assert.equal(guestRealm.MoonpoolNativeHost, undefined);
  assert.equal(hostRealm.MoonpoolNativeClient, undefined);
  assert.equal(hostRealm.MoonpoolNativeHost.NATIVE_PROTOCOL_VERSION, '0.2');
  assert.equal(guestRealm.MoonpoolNativeClient.NATIVE_PROTOCOL_VERSION, '0.2');

  let receiveGuest = () => {};
  const host = hostRealm.MoonpoolNativeHost.createNativeHostEndpoint(
    {
      hostInfo: { name: 'fixture-host', version: '1.0.0', platform: 'ios' },
      manifest: {
        manifestVersion: 1,
        id: 'com.example.notes',
        name: 'Notes',
        version: '1.0.0',
        entry: 'index.html',
        protocolVersion: '0.2',
        permissions: ['storage', 'http'],
      },
      grantedScopes: ['storage', 'http'],
      environment: { locale: 'en', colorScheme: 'light' },
      capabilities: {
        nativeService: {
          async invoke() {
            return Object.assign(Object.create(null), { kind: 'network' });
          },
        },
      },
    },
    { documentGeneration: '1', isActive: () => true, sendText: (text) => receiveGuest(text) },
  );
  const guest = guestRealm.MoonpoolNativeClient.createNativeClientEndpoint({
    documentGeneration: '1',
    isActive: () => true,
    sendText: host.receiveVerifiedText,
  });
  receiveGuest = guest.receiveVerifiedText;

  try {
    assert.equal((await guest.client.initialize()).protocolVersion, '0.2');
    assert.equal((await guest.client.call('portal.ping')).pong, true);
    guestRealm.client = guest.client;
    await assert.rejects(
      vm.runInContext(
        "client.call('http.request', { url: 'https://fixture.invalid/read' })",
        guestRealm,
      ),
      (error) => error.code === -32007 && error.data.reason === 'network',
    );
  } finally {
    guest.client.close();
    host.close();
  }
});
