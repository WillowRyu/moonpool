import { createClient } from '@moonpool/client';
import type { JsonValue } from '@moonpool/protocol';
import { expect, it } from 'vitest';
import { createLinkedTransports, flush } from '../../../test-support/memory-transport';

const initialized = {
  protocolVersion: '0.2',
  miniApp: { id: 'com.example.notes', version: '1.0.0' },
  host: { name: 'test-host', version: '1.0.0', platform: 'ios' },
  grantedScopes: ['storage'],
  environment: { locale: 'en', colorScheme: 'light' },
};

it('initializes native 0.2 with the generation supplied by bootstrap', async () => {
  const { a: guest, b: host } = createLinkedTransports();
  const requests: JsonValue[] = [];
  host.onMessage((message) => {
    requests.push(message);
    host.send({ jsonrpc: '2.0', id: 1, documentGeneration: '3', result: initialized });
  });
  const client = createClient({ transport: guest, documentGeneration: '3' });

  await expect(client.initialize()).resolves.toEqual(initialized);
  expect(requests).toEqual([
    {
      jsonrpc: '2.0',
      id: 1,
      method: 'portal.initialize',
      documentGeneration: '3',
      params: { protocolVersion: '0.2' },
    },
  ]);
});

it('settles initialization only from the bound document generation', async () => {
  const { a: guest, b: host } = createLinkedTransports();
  host.onMessage(() => {
    host.send({ jsonrpc: '2.0', id: 1, documentGeneration: '4', result: { ignored: true } });
    host.send({
      jsonrpc: '2.0',
      id: 1,
      documentGeneration: '4',
      error: { code: -32007, message: 'fixture failure' },
    });
    host.send({ jsonrpc: '2.0', id: 1, documentGeneration: '3', result: initialized });
  });
  const client = createClient({ transport: guest, documentGeneration: '3' });

  await expect(client.initialize()).resolves.toEqual(initialized);
});

it('delivers notifications only from the bound document generation', async () => {
  const { a: guest, b: host } = createLinkedTransports();
  const client = createClient({ transport: guest, documentGeneration: '3' });
  const received: string[] = [];
  client.onNotification((notification) => {
    if (notification.method === 'portal.lifecycle') {
      received.push(notification.params.state);
    }
  });
  host.send({
    jsonrpc: '2.0',
    method: 'portal.lifecycle',
    documentGeneration: '4',
    params: { state: 'paused' },
  });
  host.send({
    jsonrpc: '2.0',
    method: 'portal.lifecycle',
    documentGeneration: '3',
    params: { state: 'resumed' },
  });
  await flush();

  expect(received).toEqual(['resumed']);
});

it('keeps the document connected when a native session request is refused', async () => {
  const { a: guest, b: host } = createLinkedTransports();
  const client = createClient({ transport: guest, documentGeneration: '3' });
  const ready = client.initialize();
  host.send({ jsonrpc: '2.0', id: 1, documentGeneration: '3', result: initialized });
  await ready;

  const refusal = expect(
    client.call('http.request', { url: 'https://fixture.invalid/read' }),
  ).rejects.toMatchObject({ code: -32007, data: { reason: 'sessionReset' } });
  const independent = client.call('portal.ping');
  host.send({
    jsonrpc: '2.0',
    id: 2,
    documentGeneration: '3',
    error: { code: -32007, message: 'Host unavailable', data: { reason: 'sessionReset' } },
  });
  host.send({ jsonrpc: '2.0', id: 3, documentGeneration: '3', result: { pong: true } });

  await refusal;
  await expect(independent).resolves.toEqual({ pong: true });
});
