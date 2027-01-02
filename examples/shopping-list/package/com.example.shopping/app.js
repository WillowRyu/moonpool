/**
 * The shopping list, an example of a mini app for native host apps. It is as plain as a web page can be: no build step
 * and no library. The bridge to the host app is in the page before this script runs.
 */

/** What the shop tells everybody. The page cannot ask itself. The host app has registered this origin and does it (SPEC §8.6). */
const SHOP = 'https://localhost:47444';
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
  /** What is stored, as far as this page knows. Null until it has been read. */
  let items = null;
  /** Reading and changing take turns, so nothing old replaces what is newer. This is the last turn. */
  let last = Promise.resolve();
  /** Whether the last change could not be stored, and the user has not been led to that yet. */
  let unsaved = false;
  let offers = [];
  let locale;

  function show() {
    $('h1').textContent = `Hello${name && ` ${name}`}${items ? `, ${left(items)}` : ''}`;
    const list = $('#items');
    // A row stays as long as its thing is on the list, so the one that the user has just ticked off keeps the focus. It never
    // gets another name, because Android's WebView goes on telling a screen reader the old one.
    for (const [index, item] of (items ?? []).entries()) {
      while (list.children[index] && list.children[index].textContent !== item.name) {
        list.children[index].remove();
      }
      if (!list.children[index]) {
        list.append(row(item.name));
      }
      list.children[index].querySelector('input').checked = item.done;
    }
    while (list.children.length > (items?.length ?? 0)) {
      list.lastElementChild.remove();
    }
    const more = (items?.length ?? 0) - 3;
    $('#all').textContent =
      more > 0 ? `${more} more, offers and recipes` : 'Add, offers and recipes';
    for (const control of $('#add').querySelectorAll('input, button')) {
      control.disabled = items === null;
    }
  }

  function row(name) {
    const item = document.createElement('li');
    const label = document.createElement('label');
    const box = Object.assign(document.createElement('input'), { type: 'checkbox' });
    const shown = document.createElement('span');
    // Names come from people and from a service, so they are only ever text.
    shown.textContent = name;
    label.append(box, shown);
    item.append(label);
    box.addEventListener('change', () => {
      const index = [...$('#items').children].indexOf(item);
      const ticked = { ...items[index], done: box.checked };
      change((now) => {
        // The stored list can be another one than this page shows.
        const same = (one) => one?.name === ticked.name;
        const at = same(now[index]) ? index : now.findIndex(same);
        return now.map((one, place) => (place === at ? ticked : one));
      });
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
    // The picture comes from the same service, and is only asked for once it is shown.
    $('img').hidden = offers.length === 0;
    $('#no-offers').hidden = offers.length > 0;
  }

  const say = (problem) => {
    $('#problem').textContent = problem;
  };

  function inTurn(work) {
    const turn = last.then(async () => {
      const result = await work();
      // Whoever still waits shows it. Otherwise a box that the user has just ticked would be empty for a moment.
      if (turn === last) {
        show();
      }
      return result;
    });
    last = turn;
    return turn;
  }

  const stored = async () => (await client.call('storage.get', { key: KEY })).value ?? [];

  const read = () =>
    inTurn(async () => {
      try {
        items = await stored();
        say('');
      } catch {
        say('The list cannot be read now.');
      }
    });

  /**
   * Reads what is stored, makes the change to that, and stores it. This mini app can be open in two places, and the other
   * one may have changed the list. The page shows a change once it is stored. Returns whether it is.
   */
  const change = (edit) =>
    inTurn(async () => {
      unsaved = true;
      try {
        const next = edit(await stored());
        if (next.length > MOST_ITEMS) {
          say('The list is full.');
          return false;
        }
        await client.call('storage.set', { key: KEY, value: next });
        items = next;
        unsaved = false;
        say('');
      } catch {
        say('This could not be saved.');
      }
      return !unsaved;
    });

  const add = (added) => change((now) => [...now, { name: added, done: false }]);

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
        // Unless the user has typed something else meanwhile.
        field.value ||= added;
      }
    }
  });
  $('#clear').addEventListener('click', () => change((now) => now.filter((item) => !item.done)));
  $('#all').addEventListener('click', () => {
    document.body.classList.add('all');
    // The button has gone, so the focus moves on to what has come.
    ($('#items li:nth-child(4) input') ?? $('#add')).focus();
  });
  // The keyboard makes the window low. What the user types into must stay, and the button next to it too.
  $('#item').addEventListener('focus', () => document.body.classList.add('all'));
  $('#done').addEventListener('click', async () => {
    // The host can take the page away at once, so the last change has to be stored before.
    await last;
    if (unsaved) {
      // The user has to see that first. The next tap closes.
      unsaved = false;
      $('#problem').scrollIntoView();
      return;
    }
    try {
      await client.call('portal.close', { reason: 'done' });
    } catch {
      // A card on a native screen cannot be closed. Then this leads back to the short form.
      document.body.classList.remove('all');
      document.body.classList.add('stays');
      $('h1').focus();
    }
  });

  client.onNotification(({ method, params }) => {
    if (method === 'portal.environmentChanged') {
      follow(params);
      showOffers();
    } else if (method === 'portal.lifecycle' && params.state === 'resumed') {
      read();
      if (offers.length === 0) {
        readOffers();
      }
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
