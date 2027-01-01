import { createNativeTextEndpoint } from '@moonpool/protocol';
import { expect, it } from 'vitest';

/** One document and all that it was sent. */
function setup() {
  const sent: string[] = [];
  let isActive = true;
  const endpoint = createNativeTextEndpoint(
    {
      documentGeneration: '1',
      isActive: () => isActive,
      sendText: (text) => {
        sent.push(text);
      },
    },
    'host',
  );
  const end = () => {
    isActive = false;
  };
  return { endpoint, sent, end };
}

it('SPEC §5.2: sends nothing to a document that has ended while a frame was encoded', () => {
  const { endpoint, sent, end } = setup();
  const ending = new Proxy(
    {},
    {
      ownKeys() {
        end();
        return [];
      },
    },
  );

  expect(endpoint.sendIfActive(ending)).toBe(false);
  expect(sent).toEqual([]);
});

it('SPEC §5.2: sends nothing to a document that has ended after a frame was encoded', () => {
  const { endpoint, sent, end } = setup();
  const text = endpoint.encode({ a: 1 });

  endpoint.sendText(text);
  end();

  expect(() => endpoint.sendText(text)).toThrow('inactive');
  expect(sent).toEqual(['{"a":1}']);
});
