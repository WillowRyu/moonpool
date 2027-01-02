"""What the checks of both example host apps share: the shop's service, what the mini app shows, and how a result is judged."""
from pathlib import Path
from threading import Event
import hashlib
import sys

EXAMPLES = Path(__file__).resolve().parent
ROOT = EXAMPLES.parent
sys.path.insert(0, str(EXAMPLES / 'shop-service'))
from service import APP_PORT, PUBLIC_PORT, USERS, Shop  # noqa: E402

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

    def private(self, user):
        """What no mini app may learn of a user."""
        return [self.login(user), USERS[user]['id'], USERS[user]['email']]


# --- what the mini app shows. A line is what `read` of the device makes of one thing on the screen.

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


# --- how a result is judged, and what it belongs to

def require(fact, what, *seen):
    if not fact:
        raise SystemExit(f'not as expected: {what}' + ''.join(f'\n  {one}' for one in seen))


def same(seen, expected, what):
    require(seen == expected, what, f'seen:     {seen}', f'expected: {expected}')


def digests(files):
    return {str(file.relative_to(ROOT)): hashlib.sha256(file.read_bytes()).hexdigest() for file in sorted(files)}


def shared_files():
    """What the results of both example host apps come from."""
    folders = [EXAMPLES / 'shopping-list/package', EXAMPLES / 'shop-service']
    found = [Path(__file__).resolve(), *(file for folder in folders for file in folder.rglob('*') if file.is_file())]
    return [file for file in found if not {'local', '__pycache__'} & set(file.relative_to(EXAMPLES).parts)]
