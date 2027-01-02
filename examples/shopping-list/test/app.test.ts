// @vitest-environment happy-dom
/** T56 — what the example mini app does with the capabilities of its host. */
import type { HostNotification, JsonValue } from '@moonpool/protocol';
import { afterEach, describe, expect, it, vi } from 'vitest';
// @ts-expect-error A mini app is plain JavaScript, and there is no build step that could add types.
import { start } from '../package/com.example.shopping/app.js';
import page from '../package/com.example.shopping/index.html?raw';

type Item = { name: string; done: boolean };
type Answers = Record<string, (params: Record<string, JsonValue>) => unknown>;

const BREAD = { name: 'Bread', done: false };
const MILK = { name: 'Milk', done: true };
const OFFERS = { offers: [{ name: 'Tomatoes', cents: 149 }] };

afterEach(() => {
  document.body.replaceChildren();
  document.body.removeAttribute('class');
  document.documentElement.removeAttribute('data-scheme');
});

const text = (selector: string) =>
  document.querySelector(selector)?.textContent?.replace(/\s+/g, ' ').trim();
const names = () =>
  [...document.querySelectorAll('#items li')].map((item) => item.textContent?.trim());
const control = (selector: string) => {
  const found = document.querySelector<HTMLInputElement>(selector);
  if (found === null) {
    throw new Error(`${selector} must exist`);
  }
  return found;
};
/** Lets every answer of the stand-in host arrive. */
const settled = () => new Promise((resolve) => setTimeout(resolve));

/** Opens the page with a host whose answers are given, in place of the library's bridge. */
async function open(stored: Item[] | null, answers: Answers = {}) {
  const storage = { list: stored as JsonValue };
  const host: Answers = {
    'profile.get': () => ({ displayName: 'Mina' }),
    'storage.get': () => ({ value: storage.list }),
    'storage.set': ({ value }) => {
      storage.list = value as JsonValue;
      return {};
    },
    'http.request': () => ({ status: 200, headers: {}, bodyText: JSON.stringify(OFFERS) }),
    'portal.close': () => ({}),
    ...answers,
  };
  const call = vi.fn(async (method: string, params: Record<string, JsonValue> = {}) =>
    host[method]?.(params),
  );
  let listener: (notification: HostNotification) => void = () => {};
  document.body.innerHTML = page.slice(page.indexOf('<body>') + 6, page.indexOf('</body>'));
  const client = {
    initialize: async () => ({ environment: { locale: 'en-GB', colorScheme: 'light' } }),
    call,
    onNotification: (added: typeof listener) => {
      listener = added;
    },
  };
  start({ connect: async () => client });
  await settled();
  return {
    storage,
    calls: (method: string) => call.mock.calls.filter(([name]) => name === method),
    notify: async (method: string, params: object) => {
      listener({ jsonrpc: '2.0', method, params } as HostNotification);
      await settled();
    },
    add: async (name: string) => {
      control('#item').value = name;
      control('#add button').click();
      await settled();
    },
    tick: async (index: number) => {
      const box = document.querySelectorAll<HTMLInputElement>('#items input')[index];
      box?.click();
      await settled();
    },
  };
}

describe('T56 — the shopping list', () => {
  it('greets the user by name and counts what is left to buy', async () => {
    await open([BREAD, MILK]);
    expect(text('h1')).toBe('Hello Mina, 1 thing to buy');
    expect(names()).toEqual(['Bread', 'Milk']);
    expect(control('#items li:nth-child(2) input').checked).toBe(true);
  });

  it('says so if there is nothing to buy', async () => {
    await open(null);
    expect(text('h1')).toBe('Hello Mina, nothing to buy');
    expect(names()).toEqual([]);
  });

  it('stores the whole list with every change', async () => {
    const mina = await open([BREAD]);
    await mina.add('  Milk ');
    expect(mina.calls('storage.set').at(-1)?.[1]).toEqual({
      key: 'list',
      value: [BREAD, { name: 'Milk', done: false }],
    });
    expect(control('#item').value).toBe('');
    await mina.tick(0);
    expect(mina.storage.list).toEqual([
      { name: 'Bread', done: true },
      { name: 'Milk', done: false },
    ]);
    control('#clear').click();
    await settled();
    expect(mina.storage.list).toEqual([{ name: 'Milk', done: false }]);
    expect(names()).toEqual(['Milk']);
  });

  it('adds nothing without a name', async () => {
    const mina = await open([BREAD]);
    await mina.add('   ');
    expect(mina.calls('storage.set')).toEqual([]);
  });

  it('goes back to what is stored if a change could not be stored', async () => {
    const mina = await open([BREAD], {
      'storage.set': () => Promise.reject(new Error('no room')),
    });
    await mina.tick(0);
    expect(text('#problem')).toBe('This could not be saved.');
    expect(control('#items input').checked).toBe(false);
  });

  it('takes no change before it has read the list, because that would replace it', async () => {
    await open([BREAD], { 'storage.get': () => Promise.reject(new Error('not now')) });
    expect(text('h1')).toBe('Hello Mina');
    expect(text('#problem')).toBe('The list cannot be read now.');
    expect(control('#item').disabled).toBe(true);
    expect(control('#add button').disabled).toBe(true);
  });

  it('reads the list again when it is seen again, and nothing else', async () => {
    const mina = await open([BREAD]);
    mina.storage.list = [BREAD, MILK];
    await mina.notify('portal.lifecycle', { state: 'paused' });
    expect(names()).toEqual(['Bread']);
    await mina.notify('portal.lifecycle', { state: 'resumed' });
    expect(names()).toEqual(['Bread', 'Milk']);
    expect(mina.calls('http.request')).toHaveLength(1);
  });

  it('asks for the offers again when it is seen again without any', async () => {
    let online = false;
    const mina = await open([], {
      'http.request': () =>
        online
          ? { status: 200, headers: {}, bodyText: JSON.stringify(OFFERS) }
          : Promise.reject(new Error('network')),
    });
    expect(control('#no-offers').hidden).toBe(false);
    // Its service is the same one, so there would be nothing but a broken picture.
    expect(control('img').hidden).toBe(true);
    online = true;
    await mina.notify('portal.lifecycle', { state: 'resumed' });
    expect(control('#no-offers').hidden).toBe(true);
    expect(control('img').hidden).toBe(false);
    expect(text('#offers li span')).toBe('Tomatoes €1.49');
  });

  it('does not let a slow answer replace a change that came later', async () => {
    let answer: (value: unknown) => void = () => {};
    const mina = await open([BREAD]);
    const first = mina.storage.list;
    const slow = new Promise((resolve) => {
      answer = resolve;
    });
    const again = await open([BREAD], {
      'storage.get': (() => {
        let asked = 0;
        return () => (asked++ === 0 ? { value: first } : slow);
      })(),
    });
    await again.notify('portal.lifecycle', { state: 'resumed' });
    await again.tick(0);
    answer({ value: first });
    await settled();
    expect(control('#items input').checked).toBe(true);
  });

  it('follows the colors and the language of its host', async () => {
    const mina = await open([]);
    expect(document.documentElement.dataset.scheme).toBe('light');
    expect(text('#offers li span')).toBe('Tomatoes €1.49');
    await mina.notify('portal.environmentChanged', { colorScheme: 'dark' });
    expect(document.documentElement.dataset.scheme).toBe('dark');
    await mina.notify('portal.environmentChanged', { locale: 'de-DE' });
    expect(document.documentElement.dataset.scheme).toBe('dark');
    expect(text('#offers li span')).toBe('Tomatoes 1,49 €');
  });

  it('asks its own service for the offers and puts one on the list', async () => {
    const mina = await open([]);
    expect(control('#no-offers').hidden).toBe(true);
    expect(mina.calls('http.request')).toEqual([
      ['http.request', { url: 'https://localhost:47444/offers' }],
    ]);
    control('#offers button').click();
    await settled();
    expect(mina.storage.list).toEqual([{ name: 'Tomatoes', done: false }]);
  });

  it.each([
    ['does not answer', () => Promise.reject(new Error('network'))],
    ['answers with an error', () => ({ status: 503, headers: {}, bodyText: '' })],
    ['answers with something else', () => ({ status: 200, headers: {}, bodyText: '<html>' })],
  ])('works if its service %s', async (_, answer) => {
    const mina = await open([BREAD], { 'http.request': answer });
    expect(control('#no-offers').hidden).toBe(false);
    await mina.add('Milk');
    expect(names()).toEqual(['Bread', 'Milk']);
  });

  it('makes a change to what is stored now, not to what was on the screen', async () => {
    let answer: () => void = () => {};
    const slow = new Promise<void>((resolve) => {
      answer = resolve;
    });
    let asked = 0;
    const mina = await open([BREAD], {
      'storage.get': async () => {
        if (asked++ === 0) {
          return { value: [BREAD] };
        }
        await slow;
        return { value: mina.storage.list };
      },
    });
    // Another place has changed the list, and the user is faster than the answer.
    mina.storage.list = [MILK, BREAD];
    await mina.notify('portal.lifecycle', { state: 'resumed' });
    await mina.tick(0);
    expect(mina.calls('storage.set')).toEqual([]);
    answer();
    await settled();
    expect(mina.storage.list).toEqual([MILK, { name: 'Bread', done: true }]);
    expect(names()).toEqual(['Milk', 'Bread']);
  });

  it('never empties a box that the user has just ticked', async () => {
    const emptied = vi.fn();
    const mina = await open([BREAD, { name: 'Salt', done: false }]);
    const second = control('#items li:nth-child(2) input');
    Object.defineProperty(second, 'checked', {
      get: () => true,
      set: (ticked) => ticked || emptied(),
    });
    control('#items li:nth-child(1) input').click();
    second.dispatchEvent(new Event('change'));
    await settled();
    expect(mina.storage.list).toEqual([
      { name: 'Bread', done: true },
      { name: 'Salt', done: true },
    ]);
    expect(emptied).not.toHaveBeenCalled();
  });

  it('never gives a row another name, because Android goes on telling a screen reader the old one', async () => {
    const mina = await open([MILK, BREAD, MILK, { name: 'Salt', done: false }]);
    const rows = () => [...document.querySelectorAll('#items li')];
    const [, bread, , salt] = rows();
    control('#clear').click();
    await settled();
    expect(names()).toEqual(['Bread', 'Salt']);
    expect(rows()[0]).toBe(bread);
    expect(rows()[1]).toBe(salt);
    // The other place has made a list that has nothing to do with this one.
    mina.storage.list = [{ name: 'Salt', done: true }, MILK, MILK, BREAD];
    await mina.notify('portal.lifecycle', { state: 'resumed' });
    expect(names()).toEqual(['Salt', 'Milk', 'Milk', 'Bread']);
    expect(rows()[0]).toBe(salt);
    expect(salt?.textContent).toBe('Salt');
    expect(bread?.textContent).toBe('Bread');
  });

  it('shows names as text and never as markup', async () => {
    const name = '<img src=x onerror=alert(1)>';
    await open([{ name, done: false }], {
      'profile.get': () => ({ displayName: name }),
      'http.request': () => ({
        status: 200,
        headers: {},
        bodyText: JSON.stringify({ offers: [{ name, cents: 1 }] }),
      }),
    });
    expect(names()).toEqual([name]);
    expect(text('h1')).toContain(name);
    expect(document.querySelector('[onerror]')).toBeNull();
  });

  it('shows the rest when the user asks for it', async () => {
    await open([BREAD, MILK, BREAD, BREAD, BREAD]);
    expect(text('#all')).toBe('2 more, offers and recipes');
    control('#all').click();
    expect(document.body.classList.contains('all')).toBe(true);
  });

  it('puts the focus on what has come, because the button has gone', async () => {
    await open([BREAD, MILK, BREAD, BREAD]);
    control('#all').click();
    expect(document.activeElement).toBe(control('#items li:nth-child(4) input'));
    await open([BREAD]);
    control('#all').click();
    expect(document.activeElement).toBe(control('#add'));
  });

  it('shows the rest to whoever types, because the keyboard makes the window low', async () => {
    await open([BREAD]);
    control('#item').focus();
    expect(document.body.classList.contains('all')).toBe(true);
    control('#add button').focus();
    expect(document.body.classList.contains('all')).toBe(true);
  });

  it('has room for 200 things', async () => {
    const mina = await open(Array.from({ length: 200 }, () => BREAD));
    await mina.add('Milk');
    expect(text('#problem')).toBe('The list is full.');
    expect(control('#item').value).toBe('Milk');
    expect(mina.calls('storage.set')).toEqual([]);
  });

  it('asks its host to close it', async () => {
    const mina = await open([]);
    control('#done').click();
    await settled();
    expect(mina.calls('portal.close')).toEqual([['portal.close', { reason: 'done' }]]);
  });

  it('asks that only when the last change is stored, because the end comes at once', async () => {
    let stored: (value: unknown) => void = () => {};
    const mina = await open([BREAD], {
      'storage.set': () =>
        new Promise((resolve) => {
          stored = resolve;
        }),
    });
    await mina.tick(0);
    control('#done').click();
    await settled();
    expect(mina.calls('portal.close')).toEqual([]);
    stored({});
    await settled();
    expect(mina.calls('portal.close')).toHaveLength(1);
  });

  it('says first that the last change is not stored', async () => {
    const mina = await open([BREAD], {
      'storage.set': () => Promise.reject(new Error('no room')),
    });
    await mina.tick(0);
    control('#done').click();
    await settled();
    expect(mina.calls('portal.close')).toEqual([]);
    expect(text('#problem')).toBe('This could not be saved.');
    control('#done').click();
    await settled();
    expect(mina.calls('portal.close')).toHaveLength(1);
  });

  it('goes back to the short form if its host cannot close it', async () => {
    await open([], { 'portal.close': () => Promise.reject(new Error('unavailable')) });
    control('#all').click();
    control('#done').click();
    await settled();
    expect(document.body.classList.contains('all')).toBe(false);
    // In a high window there is no short form, so the button has nothing to do there.
    expect(document.body.classList.contains('stays')).toBe(true);
    expect(document.activeElement).toBe(control('h1'));
  });
});
