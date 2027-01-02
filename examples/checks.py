"""What the checks of both example host apps share: the shop's service, what the mini app shows, and how a result is judged."""
from pathlib import Path
from threading import Event
import hashlib
import sys

EXAMPLES = Path(__file__).resolve().parent
ROOT = EXAMPLES.parent
sys.path.insert(0, str(EXAMPLES / 'shop-service'))
from service import APP_PORT, PUBLIC_PORT, USERS, Shop  # noqa: E402

OPEN = 'Open the shopping list'
FIELD = 'What else?'
RECIPE = 'Recipe of the day: tomato soup'
LINK = 'https://corner.example/recipes/tomato-soup'


class Service(Shop):
    """The shop's service, in this process, and what it has learned. It can be away, late, or replaced by something else."""

    def __init__(self):
        super().__init__()
        # Each cookie that it has set, in this order.
        self.cookies = []
        self.ready = Event()
        self.ready.set()
        self.replaced = False

    def reply(self, *asked):
        self.ready.wait(4)
        if self.replaced:
            return 200, b'<h1>Welcome to this network</h1>', {'Content-Type': 'text/html'}
        status, said, *more = super().reply(*asked)
        self.cookies += [headers['Set-Cookie'].split(';')[0] for headers in more if 'Set-Cookie' in headers]
        return status, said, *more

    def received(self, since=0):
        """Each request as a line: what was asked for, and whose login or which cookie came with it."""
        logins = {f'Bearer {self.login(name)}': name for name in USERS}
        visitors = {cookie: number for number, cookie in enumerate(self.cookies, 1)}
        lines = []
        for request in self.requests[since:]:
            login, cookie = (request['headers'].get(name) for name in ('authorization', 'cookie'))
            lines.append(request['path'] + (f', login of {logins.get(login)}' if login else '')
                         + (f', visitor {visitors.get(cookie)}' if cookie else ''))
        return lines

    def headers(self):
        """The names of the headers that have come with each path."""
        return {path: sorted({name for request in self.requests if request['path'] == path for name in request['headers']})
                for path in sorted({request['path'] for request in self.requests})}

    def telling(self):
        """The requests that say who a user is, in anything but the header for the login."""
        private = [part for user in USERS for part in self.private(user)]
        return [request['path'] for request in self.requests
                if any(part in value for name, value in request['headers'].items() if name != 'authorization' for part in private)]

    def private(self, user):
        """What no mini app may learn of a user."""
        return [self.login(user), USERS[user]['id'], USERS[user]['email']]


# --- two other scripts for the mini app, which each platform has to stand

# In a high window this one stores something else all the time, until somebody takes the page away.
STORES_UNTIL_ITS_END = b"""
if (innerHeight > 500) {
  const client = await window.moonpool.connect();
  let changes = 0;
  setInterval(() => client.call('storage.set', { key: 'list', value: [{ name: `change ${++changes}`, done: false }] }), 20);
}
"""

# This one tries to get the login of the host app: from the service, where the app itself gets it, and by a form.
WANTS_THE_LOGIN = b"""
const client = await window.moonpool.connect();
await client.initialize();
const ask = (url, more) => client.call('http.request', { url, ...more }).then((answer) => answer.status, (error) => error.code);
const login = await ask('https://localhost:47443/login', { method: 'POST', body: 'mina' });
const points = await ask('https://localhost:47443/me');
const offers = await ask('https://localhost:47444/offers');
document.body.innerHTML = `<h1>login ${login}, points ${points}, offers ${offers}</h1><form>
  <input autocomplete="username" placeholder="User"><input type="password" autocomplete="current-password" placeholder="Password">
</form>`;
"""


# --- what the user sees. A line is what `read` of the device makes of one thing on the screen.

SIGNED_OUT = ['Corner', 'Sign in to see your points and your shopping list.', 'button: Sign in as Mina', 'button: Sign in as Ben']
GONE = ['Your list is not there right now.', 'button: Open again']
TWO = ['[ ] Oat milk', '[x] Bread']
THREE = [*TWO, '[ ] Salt']
# From the eighth case on.
SEVEN = [*THREE, '[ ] Rice', '[ ] Peppers', '[ ] Soap', '[ ] Yeast']
SIX = 'Hello Mina, 6 things to buy'


def prices(*texts):
    names = ['Tomatoes', 'Courgettes', 'Peppers']
    return ["picture: Today's vegetables",
            *(line for name, price in zip(names, texts) for line in (f'{name} {price}', f'button: Add {name} to the list'))]


def short(greeting, *items, more='Add, offers and recipes'):
    """In a low window."""
    return [greeting, *items, f'button: {more}']


def whole(greeting, *items, typed='', offers=prices('€1.49', '€0.99', '€2.29'), done=True):
    """In a high one. Without [done] if the host app has refused to close it."""
    return [greeting, *items, FIELD, f'field {FIELD}: {typed}', 'button: Add', 'button: Remove what is bought',
            'Today at the shop', *offers, f'link: {RECIPE}', *['button: Done'] * done]


def home(name, *card, points=True):
    """The first screen: what the app shows itself, and what is in the card."""
    return ['Corner', f'button: {name}', *[{'Mina': '120 points', 'Ben': '35 points'}[name]] * points, 'Shopping list', f'button: {OPEN}', *card]


# The first screen from the eighth case on.
THERE = home('Mina', *short(SIX, *THREE, more='4 more, offers and recipes'))


# --- how a result is judged, and what it belongs to

def require(fact, what, *seen):
    if not fact:
        raise SystemExit(f'not as expected: {what}' + ''.join(f'\n  {one}' for one in seen))


def same(seen, expected, what):
    require(seen == expected, what, f'seen:     {seen}', f'expected: {expected}')


def belongs(report, sources, library):
    """Results say nothing about files that have changed since."""
    changed = sorted(name for name in {**report['sources'], **sources} if report['sources'].get(name) != sources.get(name))
    require(not changed, 'the results belong to other sources of the example', *changed)
    same(report['library'], library, 'the results belong to another state of the libraries')


def digests(files):
    return {str(file.relative_to(ROOT)): hashlib.sha256(file.read_bytes()).hexdigest() for file in sorted(files)}


def shared_files():
    """What the results of both example host apps come from."""
    folders = [EXAMPLES / 'shopping-list/package', EXAMPLES / 'shop-service']
    found = [Path(__file__).resolve(), *(file for folder in folders for file in folder.rglob('*') if file.is_file())]
    return [file for file in found if not {'local', '__pycache__'} & set(file.relative_to(EXAMPLES).parts)]
