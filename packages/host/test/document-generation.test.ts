import { createHost, type HostConfig } from '@moonpool/host';
import type { JsonValue } from '@moonpool/protocol';
import { expect, it } from 'vitest';
import { createLinkedTransports, flush } from '../../../test-support/memory-transport';

const config: HostConfig = {
  hostInfo: { name: 'test-host', version: '1.0.0', platform: 'ios' },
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
};

function connectDocument(host = createHost(config), documentGeneration = '1') {
  const { a: guest, b: endpoint } = createLinkedTransports();
  const received: JsonValue[] = [];
  let active = true;
  guest.onMessage((message) => received.push(message));
  const connection = host.connect(endpoint, {
    documentBinding: { documentGeneration, isActive: () => active },
  });
  return {
    guest,
    received,
    connection,
    retire() {
      active = false;
    },
    markAvailable() {
      active = true;
    },
  };
}

function initialize(id: number, protocolVersion = '0.2'): JsonValue {
  return {
    jsonrpc: '2.0',
    id,
    method: 'portal.initialize',
    documentGeneration: '1',
    params: { protocolVersion },
  };
}

it('negotiates native 0.2 on the admitted document binding', async () => {
  const { guest, received } = connectDocument();
  guest.send(initialize(1));
  await flush();

  expect(received).toMatchObject([
    { id: 1, documentGeneration: '1', result: { protocolVersion: '0.2' } },
  ]);
});

it('checks the document generation before consuming request ids', async () => {
  const { guest, received } = connectDocument();
  guest.send(initialize(1));
  guest.send({ jsonrpc: '2.0', id: 3, method: 'portal.ping', documentGeneration: '2' });
  guest.send({ jsonrpc: '2.0', id: 2, method: 'portal.ping', documentGeneration: '1' });
  await flush();

  expect(received).toMatchObject([
    { id: 1, documentGeneration: '1', result: { protocolVersion: '0.2' } },
    { id: 2, documentGeneration: '1', result: { pong: true } },
  ]);
});

it('keeps the request sequence and initialization across a same-document retry', async () => {
  const { guest, received } = connectDocument();
  guest.send(initialize(1));
  guest.send({ jsonrpc: '2.0', id: 3, method: 'portal.ping', documentGeneration: '1' });
  guest.send(initialize(2));
  guest.send(initialize(4, '0.1'));
  guest.send({ jsonrpc: '2.0', id: 5, method: 'portal.ping', documentGeneration: '1' });
  await flush();

  expect(received).toMatchObject([
    { id: 1, result: { protocolVersion: '0.2' } },
    { id: 3, result: { pong: true } },
    { id: null, error: { code: -32600 } },
    { id: 4, error: { code: -32004 } },
    { id: 5, result: { pong: true } },
  ]);
});

it('delivers notifications only to the active initialized document', async () => {
  const { guest, received, connection, retire } = connectDocument();
  await connection.notifyLifecycle('paused');
  guest.send(initialize(1));
  await flush();
  await connection.notifyLifecycle('resumed');
  retire();
  await connection.notifyEnvironmentChanged({ locale: 'en-GB' });
  await flush();

  expect(received).toMatchObject([
    { id: 1, documentGeneration: '1', result: { protocolVersion: '0.2' } },
    { method: 'portal.lifecycle', documentGeneration: '1', params: { state: 'resumed' } },
  ]);
});

it('rechecks admission before dispatching a selected provider', async () => {
  let retireDocument = () => {};
  let providerCalls = 0;
  const host = createHost({
    ...config,
    manifest: { ...config.manifest, permissions: ['profile'] },
    grantedScopes: ['profile'],
    capabilities: {
      get profile() {
        retireDocument();
        return {
          async get() {
            providerCalls++;
            return { displayName: 'Sam' };
          },
        };
      },
    },
  });
  const { guest, received, retire } = connectDocument(host);
  retireDocument = retire;
  guest.send(initialize(1));
  guest.send({ jsonrpc: '2.0', id: 2, method: 'profile.get', documentGeneration: '1' });
  await flush();

  expect(providerCalls).toBe(0);
  expect(received).toHaveLength(1);
});

it('does not reactivate a retired document connection', async () => {
  const { guest, received, connection, retire, markAvailable } = connectDocument();
  guest.send(initialize(1));
  await flush();
  retire();
  await connection.notifyLifecycle('paused');
  markAvailable();
  guest.send({ jsonrpc: '2.0', id: 2, method: 'portal.ping', documentGeneration: '1' });
  await flush();

  expect(received).toMatchObject([{ id: 1, result: { protocolVersion: '0.2' } }]);
});

it('preserves an accepted storage write after the document retires', async () => {
  const values = new Map<string, JsonValue>();
  let finishWrite = () => {};
  const write = new Promise<void>((resolve) => {
    finishWrite = resolve;
  });
  const host = createHost({
    ...config,
    capabilities: {
      storage: {
        async set(app, key, value) {
          await write;
          values.set(`${app}/${key}`, value);
        },
        async get(app, key) {
          return values.get(`${app}/${key}`) ?? null;
        },
        async delete(app, key) {
          values.delete(`${app}/${key}`);
        },
      },
    },
  });
  const first = connectDocument(host);
  first.guest.send(initialize(1));
  first.guest.send({
    jsonrpc: '2.0',
    id: 2,
    method: 'storage.set',
    documentGeneration: '1',
    params: { key: 'draft', value: 'saved' },
  });
  await flush();
  first.retire();
  finishWrite();
  await flush();

  const next = connectDocument(host, '2');
  next.guest.send({
    jsonrpc: '2.0',
    id: 1,
    method: 'portal.initialize',
    documentGeneration: '2',
    params: { protocolVersion: '0.2' },
  });
  next.guest.send({
    jsonrpc: '2.0',
    id: 2,
    method: 'storage.get',
    documentGeneration: '2',
    params: { key: 'draft' },
  });
  await flush();

  expect(first.received).toMatchObject([{ id: 1, documentGeneration: '1' }]);
  expect(next.received).toMatchObject([
    { id: 1, documentGeneration: '2', result: { grantedScopes: ['storage'] } },
    { id: 2, documentGeneration: '2', result: { value: 'saved' } },
  ]);
});
