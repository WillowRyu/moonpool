/**
 * The shopping list, an example of a mini app for native host apps. It is as plain as a web page can be: no build step
 * and no library. The bridge to the host app is in the page before this script runs.
 */

/** The shop's own service. The page cannot reach it. The host app has registered it and sends the requests (SPEC §8.6). */
const SHOP = 'https://localhost:47443';
/** All items are one value, so a change is stored as a whole or not at all (SPEC §6.3). */
const KEY = 'list';
const MOST_ITEMS = 200;

const $ = (selector) => document.querySelector(selector);

function left(items) {
  const count = items.filter((item) => !item.done).length;
  return ['nothing to buy', '1 thing to buy'][count] ?? `${count} things to buy`;
}

/** @param moonpool what the library has put into the page as `window.moonpool` */
export async function start(moonpool) {
  const client = await moonpool.connect();
  const { environment } = await client.initialize();
  let name = '';
  /** Null until the stored list has been read. A change before that would replace it. */
  let items = null;
  let changes = 0;
  /** Ends once the last change is stored, or could not be. */
  let stored = Promise.resolve();
  let offers = [];
  let locale;

  function show() {
    $('h1').textContent = `Hello${name && ` ${name}`}${items ? `, ${left(items)}` : ''}`;
    const list = $('#items');
    // Rows stay, so the one that the user has just ticked off keeps the focus.
    while (list.children.length < (items?.length ?? 0)) {
      list.append(row());
    }
    for (const [index, shown] of [...list.children].entries()) {
      const item = items[index];
      if (item === undefined) {
        shown.remove();
      } else {
        shown.querySelector('input').checked = item.done;
        // Names come from people and from a service, so they are only ever text.
        shown.querySelector('span').textContent = item.name;
      }
    }
    const more = (items?.length ?? 0) - 3;
    $('#all').textContent =
      more > 0 ? `${more} more, offers and recipes` : 'Add, offers and recipes';
    for (const control of $('#add').querySelectorAll('input, button')) {
      control.disabled = items === null;
    }
  }

  function row() {
    const item = document.createElement('li');
    const label = document.createElement('label');
    const box = Object.assign(document.createElement('input'), { type: 'checkbox' });
    label.append(box, document.createElement('span'));
    item.append(label);
    box.addEventListener('change', () => {
      const index = [...$('#items').children].indexOf(item);
      change(items.map((one, at) => (at === index ? { ...one, done: box.checked } : one)));
    });
    return item;
  }

  function showOffers() {
    const price = new Intl.NumberFormat(locale, { style: 'currency', currency: 'EUR' });
    $('#offers').replaceChildren(
      ...offers.map((offer) => {
        const item = document.createElement('li');
        const text = document.createElement('span');
        text.textContent = `${offer.name} ${price.format(offer.cents / 100)}`;
        const button = Object.assign(document.createElement('button'), { type: 'button' });
        button.textContent = 'Add';
        button.setAttribute('aria-label', `Add ${offer.name} to the list`);
        button.addEventListener('click', () => add(offer.name));
        item.append(text, button);
        return item;
      }),
    );
    $('#no-offers').hidden = offers.length > 0;
  }

  const say = (problem) => {
    $('#problem').textContent = problem;
  };

  async function read() {
    const before = changes;
    try {
      const { value } = await client.call('storage.get', { key: KEY });
      // What the user has changed meanwhile is newer than this answer.
      if (before === changes) {
        items = value ?? [];
      }
      say('');
    } catch {
      say('The list cannot be read now.');
    }
    show();
  }

  /** Shows the change at once, and takes it back if it could not be stored. Returns whether it was. */
  async function change(next) {
    changes += 1;
    items = next;
    show();
    const storing = client.call('storage.set', { key: KEY, value: next });
    stored = storing.catch(() => {});
    try {
      await storing;
      say('');
      return true;
    } catch {
      await read();
      say('This could not be saved.');
      return false;
    }
  }

  async function add(added) {
    if (items === null) {
      return false;
    }
    if (items.length >= MOST_ITEMS) {
      say('The list is full.');
      return false;
    }
    return change([...items, { name: added, done: false }]);
  }

  async function readOffers() {
    try {
      const { status, bodyText } = await client.call('http.request', { url: `${SHOP}/offers` });
      offers = status === 200 ? JSON.parse(bodyText).offers : [];
    } catch {
      offers = [];
    }
    showOffers();
  }

  async function greet() {
    name = (await client.call('profile.get')).displayName;
    show();
  }

  function follow(changed) {
    locale = changed.locale ?? locale;
    document.documentElement.dataset.scheme =
      changed.colorScheme ?? document.documentElement.dataset.scheme;
  }

  $('#add').addEventListener('submit', async (event) => {
    event.preventDefault();
    const field = $('#item');
    const added = field.value.trim();
    if (added !== '') {
      field.value = '';
      if (!(await add(added))) {
        field.value = added;
      }
    }
  });
  $('#clear').addEventListener('click', () => items && change(items.filter((item) => !item.done)));
  $('#all').addEventListener('click', () => document.body.classList.add('all'));
  $('#done').addEventListener('click', async () => {
    // The host can take the page away at once.
    await stored;
    try {
      await client.call('portal.close', { reason: 'done' });
    } catch {
      // A card on a native screen cannot be closed. Then this leads back to the short form.
      document.body.classList.remove('all');
    }
  });

  client.onNotification(({ method, params }) => {
    if (method === 'portal.environmentChanged') {
      follow(params);
      showOffers();
    } else if (method === 'portal.lifecycle' && params.state === 'resumed') {
      // This mini app can be open in two places. The other one may have changed the list.
      read();
    }
  });
  follow(environment);
  await Promise.allSettled([greet(), read(), readOffers()]);
}

if (window.moonpool) {
  start(window.moonpool).catch(() => {
    $('h1').textContent = 'The shopping list cannot be opened now';
  });
}
