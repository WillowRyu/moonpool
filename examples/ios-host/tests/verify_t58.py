"""
Judges what run_t58.py has written down, by IH01 to IH14 of docs/host-integration-contract.md.

    python3 examples/ios-host/tests/verify_t58.py
"""
import json
import re

from run_t58 import BACK, FIELD, HERE, LIBRARY, LINK, OPEN, RECIPE, library, sources
from checks import GONE, SEVEN, SIGNED_OUT, SIX, THERE, THREE, TWO, belongs, home, prices, require, same, short, whole


def alone(*content, title='Shopping list'):
    """The screen that shows nothing but the mini app."""
    return [f'button: {BACK}', title, *content]


def part(seen, page, line, what):
    """The page can be higher than the screen, and iOS moves it for the keyboard. So what can be read is a run of its lines, with [line] in it."""
    first = page.index(seen[0]) if seen and seen[0] in page else 0
    require(seen == page[first:first + len(seen)] and line in seen, what, f'seen:    {seen}', f'of these: {page}')


def ih01(seen):
    same(seen['versions']['MinimumOSVersion'], '17.0', 'IH01 the oldest iOS')
    same(seen['asks the user for'], [], 'IH01 the library needs no permission')
    same(seen['files of the library'], [f'MoonpoolGuestBridge_MoonpoolGuestBridge.bundle/moonpool/{name}' for name in [
        'client.js', 'guest-adapter.js', 'guest-relay.js']] + [f'MoonpoolHostRuntime_MoonpoolHostRuntime.bundle/moonpool/{name}' for name in [
            'host-adapter.js', 'host.js']] + ['MoonpoolNativeHTTP_MoonpoolNativeHTTP.bundle/moonpool/public_suffix_list.dat'], 'IH01 files')
    same(seen['frameworks and extensions'], [], 'IH01 the libraries are in the program itself')
    same(seen['changed outside'], [], 'IH01 the libraries are those of master')


def ih02(seen):
    same(seen['signed out'], SIGNED_OUT, 'IH02 before anybody has signed in')
    same(seen['processes'], {'page': 0, 'stores': 0}, 'IH02 nothing of a mini app runs then')
    same(seen['while it opens'], home('Mina', 'Your list is opening…'), "IH02 the app's own part comes first")
    same(seen['the first list'], home('Mina', *short('Hello Mina, nothing to buy')), 'IH02 the mini app knows the name')


def ih03(seen):
    added = ['Hello Mina, 2 things to buy', '[ ] Oat milk', '[ ] Bread']
    same(seen['added in the full screen'], alone(*whole(*added)), 'IH03 added')
    same(seen['the card afterwards'], home('Mina', *short(*added)), 'IH03 the card shows it')
    for name in ['ticked off in the card', 'the full screen of a new process']:
        same(seen[name], alone(*whole('Hello Mina, 1 thing to buy', *TWO)), f'IH03 {name}')
    same(seen['the card of a new process'], home('Mina', *short('Hello Mina, 1 thing to buy', *TWO)), 'IH03 a new process')


def ih04(seen):
    around, page = home('Mina'), whole('Hello Mina, 1 thing to buy', *TWO, typed='unsent')
    for name in ['before', 'Done', BACK, 'a finger from the edge']:
        same(seen[name][:len(around)], around, f'IH04 {name}')
        part(seen[name][len(around):], page, f'field {FIELD}: unsent', f'IH04 {name}: the same document is in the card')
    same(seen['Done in the card'], home('Mina', *short('Hello Mina, 1 thing to buy', *TWO)), 'IH04 the card cannot be closed')


def ih05(seen):
    same(seen['offers'], alone(*whole('Hello Mina, 1 thing to buy', *TWO)), 'IH05 offers')
    same(seen['colors of the picture'], ['#f3e6c8', '#c8a76c', '#d2402e', '#4d8b43', '#e9a21b'], 'IH05 the picture is drawn')
    offers = [line for line in seen['received'] if line.startswith('/offers')]
    require(offers[0] == '/offers' and set(offers[1:]) == {'/offers, visitor 1'} and len(offers) > 5, 'IH05 cookie', offers)
    require('/images/today.png' in seen['received'], 'IH05 the picture comes from the service')
    for name in ['the card if something else answers', 'the card without the service']:
        same(seen[name], home('Mina', *short('Hello Mina, 1 thing to buy', *TWO), points=False), f'IH05 {name}')
    for name, offers in {'the full screen without the service': ['No offers right now.'],
                         'the service is there again when the user comes back': prices('€1.49', '€0.99', '€2.29')}.items():
        page = whole('Hello Mina, 2 things to buy', *THREE, offers=offers)
        same(seen[name][:2], alone(), f'IH05 {name}')
        part(seen[name][2:], page, f'link: {RECIPE}', f'IH05 {name}')
        require(offers[0] in seen[name], f'IH05 {name}', seen[name])


def ih06(seen):
    page = whole('Hello Mina, 2 things to buy', *THREE, typed='unsent')
    same([seen['the browser'], seen['what was copied']], ['corner.example', f'unsent {LINK}'], 'IH06 the browser has got the address')
    same(seen['back again'][:2], alone(), 'IH06 back again')
    part(seen['back again'][2:], page, f'field {FIELD}: unsent', 'IH06 the same document')
    late = seen['a link that comes late']
    same(late[:3], alone('Hello Mina, 2 things to buy'), 'IH06 nothing opens over another screen')
    part(late[2:], whole('Hello Mina, 2 things to buy', *THREE), f'field {FIELD}: ', 'IH06 nothing opens over another screen')
    same(seen['and the page that it came from'], home('Mina', *GONE), 'IH06 a page that leads nowhere ends')


def ih07(seen):
    mina, ben = home('Mina', *short('Hello Mina, 2 things to buy', *THREE)), home('Ben', *short('Hello Ben, 1 thing to buy', '[ ] Green tea'))
    same([seen['processes before'], seen['processes after']], [{'page': 1, 'stores': 1}, {'page': 0, 'stores': 0}], 'IH07 the page ends')
    for name, screen in {
        'signed out': SIGNED_OUT, 'something else answers': ['The shop does not answer. Try again later.', *SIGNED_OUT],
        'the next user': home('Ben', *short('Hello Ben, nothing to buy')), 'the first user again': mina,
        'the login ends over the first screen': {'the full screen was there': True, 'then': SIGNED_OUT},
        'the login ends while nobody looks': {'the full screen was there': True, 'then': SIGNED_OUT},
        'the login ends right before the process does': {'the full screen was there': True, 'then': SIGNED_OUT},
        'another user while it opens': home('Ben', 'Your list is opening…'), 'and then': ben,
        'it cannot be deleted': ['Not everything could be deleted. Try again later.', *ben],
        'deleted': ['Your list is deleted.', *SIGNED_OUT], 'the other user still has a list': mina,
    }.items():
        same(seen[name], screen, f'IH07 {name}')
    same([state for state in seen['on the way to the next user'] if (set(mina) - set(ben)) & set(state)], [], 'IH07 nothing of the last user is seen')
    same([line for line in seen['received'] if line.startswith('/offers')], ['/offers', '/offers, visitor 2', '/offers'],
         'IH07 whoever comes next is somebody new for the service')
    before, after = seen['files before'], seen['files after']
    for name, folder in {'of Ben': 'values', 'cookie of Ben': 'cookies', 'of Mina': 'values'}.items():
        require(len(before[name]) == 1 and before[name][0].startswith(f'{LIBRARY}/{folder}/'), f'IH07 a file {name}', before[name])
    same(after, {'of Ben': [], 'cookie of Ben': [], 'of Mina': before['of Mina']}, 'IH07 his files are gone, and hers is there')


def ih08(seen):
    card = home('Mina', *short('Hello Mina, 2 things to buy', *THREE))
    page = whole('Hello Mina, 2 things to buy', *THREE, typed='Rice')
    light, dark = '#fffdf8', '#18201c'
    for name, paper in {'dark before the card was open': dark, 'the card in the light': light}.items():
        same([seen[name]['screen'], seen[name]['paper']], [card, paper], f'IH08 {name}')
    for name, paper, turned in [('before', light, False), ('turned', light, True), ('dark', dark, False), ('the largest letters', light, False)]:
        same([seen[name]['paper'], seen[name]['turned']], [paper, turned], f'IH08 {name}')
        same(seen[name]['screen'][:2], alone(), f'IH08 {name}')
        part(seen[name]['screen'][2:], page, f'field {FIELD}: Rice', f'IH08 {name}: the same document')
    normal, largest = seen['before']['letters'], seen['the largest letters']['letters']
    same([seen[name]['letters'] for name in ['turned', 'dark']], [normal, normal], 'IH08 the letters')
    require(2.5 < largest / normal < 3.3, 'IH08 the letters are larger', normal, largest)
    same(seen['reached in the smallest window'], [
        f'field {FIELD}: Rice', 'button: Add', 'button: Remove what is bought', "picture: Today's vegetables",
        'button: Add Peppers to the list', f'link: {RECIPE}', 'button: Done', '[ ] Oat milk', f'button: {BACK}',
    ], 'IH08 everything can be reached')
    for name, thing in [('added over the keyboard', 'Soap'), ('added over the keyboard in the card', 'Yeast')]:
        # The field and the button are 48 points high, or higher.
        require(min(seen[name]['points in sight']) >= 40, f'IH08 {name}: what is typed can be seen', seen[name])
        same(seen[name]['then'], f'[ ] {thing}', f'IH08 {name}: one tap adds it')
    same(seen['reached in the card'], ['[ ] Peppers', f'link: {RECIPE}', 'button: Done', f'button: {OPEN}', 'button: Mina'],
         'IH08 everything can be reached in the card')
    same(seen['a finger on the card'], {'moves the screen': True, 'and back': True, 'percent of the window': 60}, 'IH08 a finger')
    german = short(SIX, *THREE, more='4 more, offers and recipes')
    same(seen['German'], ['Corner', 'button: Mina', '120 Punkte', 'Einkaufsliste', 'button: Einkaufsliste öffnen', *german], 'IH08 German')
    german = whole(SIX, *SEVEN, offers=prices('1,49\u00a0€', '0,99\u00a0€', '2,29\u00a0€'))
    same(seen['German, in the full screen'][:2], alone(title='Einkaufsliste'), 'IH08 German, in the full screen')
    part(seen['German, in the full screen'][2:], german, 'Tomatoes 1,49\u00a0€', 'IH08 German, in the full screen')
    same(seen['afterwards'], THERE, 'IH08 afterwards')


def ih09(seen):
    for name, typed in {'back again': 'unsent', 'after its process was ended': ''}.items():
        same(seen[name][:3], alone(SIX), f'IH09 {name}')
        part(seen[name][2:], whole(SIX, *SEVEN, typed=typed), f'field {FIELD}: {typed}', f'IH09 {name}')
    same(seen['and the screen below'], THERE, 'IH09 below')


def ih10(seen):
    same(seen['the page ends'], home('Mina', *GONE), 'IH10 the page ends')
    same(seen['the page ends, and opens again'], THERE, 'IH10 the page ends, and opens again')
    same(seen['in both places'], alone(*GONE), 'IH10 in both places')
    same(seen['the card comes back by itself'], THERE, 'IH10 the card comes back by itself')
    for name in ['the page', 'the page, after a while']:
        back = seen[f'{name} in the background']
        same(back['then'], THERE, f'IH10 {name}')
        same([state for state in back['on the way'] if GONE[0] in state], [], f'IH10 {name}: the user hears nothing of it')
    same(seen['a page that hangs'], {'it did': [True], 'the native way out': THERE, 'pages': 1}, 'IH10 a page that hangs')
    last = seen['a page that stores until its end']
    same(last['in the card'], last['after a restart'], 'IH10 the card shows what was stored last')
    number = int(re.fullmatch(r'\[ ] change (\d+)', last['in the card'][6])[1])
    same(last['in the card'], home('Mina', *short('Hello Mina, 1 thing to buy', f'[ ] change {number}')), 'IH10 and nothing else')
    require(number > 20, 'IH10 it has stored many', number)


def ih11(seen):
    same(seen['without a manifest'], home('Mina', *GONE), 'IH11 without a manifest')
    same(seen['without a manifest, in the full screen'], alone(*GONE), 'IH11 without a manifest')
    # Nobody tells the host app, and the page is empty.
    same([seen['without its page'], seen['without its page, in the full screen']], [home('Mina'), alone()], 'IH11 without its page')
    same(seen['a store without a record'], home(
        'Mina', 'Your list cannot be opened on this device any more.', 'button: Delete it and start anew'), 'IH11 refused store')
    same(seen['the question'], ['Delete every shopping list on this device, also those of other people who have signed in here?',
                                'button: Cancel', 'button: Delete'], 'IH11 the question')
    same(seen['started anew in the full screen'], alone(*whole('Hello Mina, nothing to buy')), 'IH11 started anew')
    same(seen['and the card'], home('Mina', *short('Hello Mina, 1 thing to buy', '[ ] Milk')), 'IH11 the card does not ask again')


def ih12(seen):
    # The login goes with the app's own requests, and the cookie with those of the mini app.
    for path, asks in {'/me': {'authorization'}, '/offers': {'cookie'}, '/images/today.png': set(), '/login': set()}.items():
        private = {'authorization', 'cookie', 'proxy-authorization', 'referer', 'origin'} & set(seen['headers'][path])
        same(private, asks, f'IH12 headers of {path}')
    require(all((', login of ' in line) == line.startswith('/me') for line in seen['received']), 'IH12 logins', seen['received'])
    same(seen['requests that say more'], [], 'IH12 nothing else says who it is')
    same(seen['files'], {name: [] for name in ['login', 'id', 'address']}, 'IH12 no file of the app has it, because it is in the keychain')
    same(seen['log'], {'of the app': True, 'says more': []}, "IH12 the device's log")
    same(seen['what it gets'], alone('login -32000, points -32000, offers 200', 'field User: ', 'field Password: '), 'IH12 a refusal')
    heard = {line.partition(', visitor')[0] for line in seen['what the service has heard']}
    same(heard, {'/me, login of mina', '/offers'}, 'IH12 and the service hears nothing of it')
    # iOS does this for every page, and nothing public keeps it from that. Only the user can open what is behind the button.
    same(seen['the keyboard offers passwords'], True, 'IH12 a button for passwords')


def ih13(seen):
    same(set(seen['messages']), {'MoonpoolGuestBridge', 'MoonpoolPortalWeb'}, 'IH13 who reaches a page or a store')
    for name in ['dataStoreForIdentifier:', 'removeDataStoreForIdentifier:completionHandler:', 'setNavigationDelegate:']:
        require(name in seen['messages']['MoonpoolPortalWeb'], f'IH13 the search finds {name}')
    modules = ['MoonpoolGuestBridge', 'MoonpoolHostRuntime', 'MoonpoolPortalWeb']
    same(seen['what the source brings in'], ['Foundation', *modules, 'SafariServices', 'Security', 'UIKit', 'os'], 'IH13 no WebKit')


def ih14(seen):
    same(seen['open to others'], {}, 'IH14 nothing is open to other apps')
    same(seen['marked by the library'], [f'{LIBRARY}/cookies', f'{LIBRARY}/values'], 'IH14 left out of backups')
    # It belongs to the browser store, which WebKit leaves in backups.
    same(seen['the record of the store'], 'in a backup', 'IH14 the record')
    found = seen['files with']
    same([found[name] for name in ['login', 'id', 'address']], [{}, {}, {}], 'IH14 nothing of the login')
    for name in ['cookie', 'list']:
        same(set(found[name].values()), {'left out'}, f'IH14 the {name} is there, and in no backup')


CASES = [ih01, ih02, ih03, ih04, ih05, ih06, ih07, ih08, ih09, ih10, ih11, ih12, ih13, ih14]


def main():
    for build in ['debug', 'release']:
        report = json.loads((HERE / f'results/{build}.json').read_text())
        same(report['build'], build, 'the build')
        belongs(report, sources(), library())
        for case in CASES:
            case(report['seen'][case.__name__.upper()])
        place = report['environment']
        print(f'{build}: IH01 to IH14 hold ({place["runtime"]}, {place["model"]}, Xcode {place["xcode"]}, {report["seconds"]} seconds)')


if __name__ == '__main__':
    main()
