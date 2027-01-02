"""
Judges what run_t57.py has written down, by H01 to H14 of docs/host-integration-contract.md.

    python3 examples/android-host/tests/verify_t57.py
"""
import json

from packages import HERE
from run_t57 import LINK, OPEN, library, sources

POINTS = {'Mina': '120 points', 'Ben': '35 points'}
SIGNED_OUT = ['Corner', 'Sign in to see your points and your shopping list.', 'button: Sign in as Mina', 'button: Sign in as Ben']
GONE = ['Your list is not there right now.', 'button: Open again']
TWO = ['[ ] Oat milk', '[x] Bread']
THREE = [*TWO, '[ ] Salt']
MORE = '1 more, offers and recipes'
SCREENS = {'activity com.example.corner.HomeActivity': True, 'activity com.example.corner.ListActivity': False,
           'provider androidx.startup.InitializationProvider': False}


def prices(*texts):
    names = ['Tomatoes', 'Courgettes', 'Peppers']
    return [line for name, price in zip(names, texts) for line in (f'{name} {price}', f'button: Add {name} to the list')]


def home(name, *card, points=True):
    """The first screen: what the app shows itself, and what is in the card."""
    return ['Corner', f'button: {name}', *[POINTS[name]] * points, 'Shopping list', f'button: {OPEN}', *card]


def alone(*content, title='Shopping list', close='Close'):
    """The screen that shows nothing but the mini app."""
    return [title, f'button: {close}', *content]


def short(greeting, *items, more='Add, offers and recipes'):
    """The mini app in a low window."""
    return [greeting, *items, f'button: {more}']


def whole(greeting, *items, typed='', offers=prices('€1.49', '€0.99', '€2.29')):
    """The mini app in a high one."""
    return [greeting, *items, 'What else?', f'field What else?: {typed}', 'button: Add', 'button: Remove what is bought',
            'Today at the shop', "picture: Today's vegetables", *offers, 'link: Recipe of the day: tomato soup', 'button: Done']


def require(fact, what, *seen):
    if not fact:
        raise SystemExit(f'not as expected: {what}' + ''.join(f'\n  {one}' for one in seen))


def same(seen, expected, what):
    require(seen == expected, what, f'seen:     {seen}', f'expected: {expected}')


def h01(seen, build):
    same(seen['sdk'], {'compileSdkVersion': '37', 'minSdkVersion': '31', 'targetSdkVersion': '36'}, 'H01 versions')
    same(seen['permissions'], ['android.permission.INTERNET'], 'H01 permissions')
    same(seen['components'], SCREENS, 'H01 two screens and one provider')
    same(seen['files of the library'], [f'assets/moonpool/{name}' for name in [
        'client.js', 'guest-adapter.js', 'host-adapter.js', 'host.js', 'public_suffix_list.dat']], 'H01 files')
    same(seen['names of the library'], build == 'debug', 'H01 only the release build is shrunk')
    same(seen['changed outside'], [], 'H01 the libraries are those of master')


def h02(seen):
    same(seen['signed out'], SIGNED_OUT, 'H02 before anybody has signed in')
    same(seen['processes'], {'engine': 0, 'page': 0}, 'H02 nothing of a mini app runs then')
    same(seen['while the engine starts'], home('Mina', 'Your list is opening…'), "H02 the app's own part comes first")
    same(seen['the first list'], home('Mina', *short('Hello Mina, nothing to buy')), 'H02 the mini app knows the name')


def h03(seen):
    added = ['Hello Mina, 2 things to buy', '[ ] Oat milk', '[ ] Bread']
    same(seen['added in the full screen'], alone(*whole(*added)), 'H03 added')
    same(seen['the card afterwards'], home('Mina', *short(*added)), 'H03 the card shows it')
    for name in ['ticked off in the card', 'the full screen of a new process']:
        same(seen[name], alone(*whole('Hello Mina, 1 thing to buy', *TWO)), f'H03 {name}')
    same(seen['the card of a new process'], home('Mina', *short('Hello Mina, 1 thing to buy', *TWO)), 'H03 a new process')


def h04(seen):
    # The card has room for the first lines. The rest is below.
    opened = home('Mina', *whole('Hello Mina, 1 thing to buy', *TWO, typed='unsent')[:7])
    for name in ['before', 'Done', 'Close', 'Back']:
        same(seen[name], opened, f'H04 {name}: the same document is in the card')
    same(seen['Done in the card'], home('Mina', *short('Hello Mina, 1 thing to buy', *TWO)), 'H04 the card cannot be closed')


def h05(seen):
    same(seen['offers'], alone(*whole('Hello Mina, 1 thing to buy', *TWO)), 'H05 offers')
    same(seen['colors of the picture'], ['#f3e6c8', '#c8a76c', '#d2402e', '#4d8b43', '#e9a21b'], 'H05 the picture is drawn')
    offers = [line for line in seen['received'] if line.startswith('/offers')]
    require(offers[0] == '/offers' and set(offers[1:]) == {'/offers, visitor 1'} and len(offers) > 5, 'H05 cookie', offers)
    require('/images/today.png' in seen['received'], 'H05 the picture comes from the service')
    same(seen['the card without the service'], home('Mina', *short('Hello Mina, 1 thing to buy', *TWO), points=False), 'H05 card')
    same(seen['the full screen without the service'],
         alone(*whole('Hello Mina, 2 things to buy', *THREE, offers=['No offers right now.'])), 'H05 the list works without it')


def h06(seen):
    same(seen['who gets it otherwise'][0], f'com.example.claimer got {LINK}', 'H06 another app has claimed the address')
    same(seen['who gets it'][0], f'com.example.browser got {LINK}', 'H06 the browser gets it, and nothing but the address')
    same(seen['back again'], alone(*whole('Hello Mina, 2 things to buy', *THREE, typed='unsent')), 'H06 the same document')


def h07(seen):
    mina, ben = home('Mina', *short('Hello Mina, 2 things to buy', *THREE)), home('Ben', *short('Hello Ben, 1 thing to buy', '[ ] Green tea'))
    same([seen['processes before'], seen['processes after']], [{'engine': 1, 'page': 1}, {'engine': 1, 'page': 0}], 'H07 the page ends')
    for name, screen in {
        'signed out': SIGNED_OUT, 'the next user': home('Ben', *short('Hello Ben, nothing to buy')), 'the first user again': mina,
        'another user while it opens': home('Ben', 'Your list is opening…'), 'and then': ben, 'it cannot be deleted': ben,
        'deleted': SIGNED_OUT, 'the other user still has a list': mina,
    }.items():
        same(seen[name], screen, f'H07 {name}')
    same([line for line in seen['received'] if line.startswith('/offers')], ['/offers', '/offers, visitor 2', '/offers'],
         'H07 whoever comes next is somebody new for the service')
    (ben_before, mina_before), (ben_after, mina_after) = seen['files before'], seen['files after']
    require(len(ben_before) == 1 and ben_before[0].startswith('no_backup/moonpool/values/'), 'H07 one file had the word', ben_before)
    same(ben_after, [], 'H07 nothing has it after the deletion')
    require(mina_after == mina_before and len(mina_after) == 1 and mina_after != ben_before, 'H07 the other one is there', mina_after)


def h08(seen):
    page = whole('Hello Mina, 2 things to buy', *THREE, typed='unsent')
    german = whole('Hello Mina, 2 things to buy', *THREE, typed='unsent', offers=prices('1,49\u00a0€', '0,99\u00a0€', '2,29\u00a0€'))
    for name, screen, paper, turned in [
        ('before', alone(*page), '#fffdf8', False),
        # The window is low then, and the page follows.
        ('turned', alone(*short('Hello Mina, 2 things to buy', *THREE)), '#fffdf8', True),
        ('dark', alone(*page), '#18201c', False),
        ('German', alone(*german, title='Einkaufsliste', close='Schließen'), '#fffdf8', False),
    ]:
        same(seen[name]['screen'], screen, f'H08 {name}')
        same([seen[name]['paper'], seen[name]['turned']], [paper, turned], f'H08 {name}')
    large = seen['the largest letters']
    require(large['letters'] >= 2 * seen['before']['letters'], 'H08 the letters are larger', large['letters'])
    same(large['screen'][:9], alone(*page)[:9], 'H08 and the document is the same')
    same(seen['reached in the smallest window'], [
        'field What else?: unsent', 'button: Add', 'button: Remove what is bought', "picture: Today's vegetables",
        'button: Add Peppers to the list', 'link: Recipe of the day: tomato soup', 'button: Done', '[ ] Oat milk', 'button: Close',
    ], 'H08 everything can be reached')
    same(seen['and in the card'], ['[ ] Peppers', 'button: Done', f'button: {OPEN}', 'button: Mina'], 'H08 also in the card')
    same(seen['afterwards'], home('Mina', *short('Hello Mina, 3 things to buy', *THREE, more=MORE)), 'H08 afterwards')


def h09(seen):
    page = whole('Hello Mina, 3 things to buy', *THREE, '[ ] Peppers', typed='unsent')
    # The keyboard can be back, and cover the end.
    same(seen['back again'][:8], alone(*page)[:8], 'H09 the same document')
    same(seen['the process is gone'], True, 'H09 its process was ended')
    same(seen['after its process was killed'][:8], [line.replace('unsent', '') for line in alone(*page)[:8]], 'H09 the same screen')
    same(seen['and the screen below'], home('Mina', *short('Hello Mina, 3 things to buy', *THREE, more=MORE)), 'H09 below')


def h10(seen):
    there = home('Mina', *short('Hello Mina, 3 things to buy', *THREE, more=MORE))
    for name in ['the page ends', 'the engine ends', 'a page that hangs']:
        same(seen[name], home('Mina', *GONE), f'H10 {name}')
        same(seen[f'{name}, and opens again'], there, f'H10 {name}, and opens again')
    same(seen['in both places'], alone(*GONE), 'H10 in both places')
    for name in ['the card comes back by itself', 'after an end in the background']:
        same(seen[name], there, f'H10 {name}')


def h11(seen):
    same(seen['without a manifest'], home('Mina', *GONE), 'H11 without a manifest')
    same(seen['without a manifest, in the full screen'], alone(*GONE), 'H11 without a manifest')
    # Nobody tells the host app. What is there is WebView's own page, with the address that the mini app has inside.
    for name, around in [('without its page', home('Mina')), ('without its page, in the full screen', alone())]:
        page = seen[name][len(around):]
        same(seen[name][:len(around)], around, f'H11 {name}')
        require('net::ERR_HTTP_RESPONSE_CODE_FAILURE' in page and any('.invalid/index.html' in line for line in page), f'H11 {name}', page)
    same(seen['a store without a record'], home(
        'Mina', 'Your list cannot be opened on this device any more.', 'button: Delete it and start anew'), 'H11 refused store')
    same(seen['the question'], ['Delete every shopping list on this device, also those of other people who have signed in here?',
                                'button: Cancel', 'button: Delete'], 'H11 the question')
    same(seen['started anew'], home('Mina', *short('Hello Mina, nothing to buy')), 'H11 started anew')
    same(seen['without a WebView'], home('Mina', *GONE), 'H11 without a WebView')


def h12(seen):
    # The login goes with the app's own requests, and the cookie with those of the mini app.
    for path, asks in {'/me': {'authorization'}, '/offers': {'cookie'}, '/images/today.png': set(), '/login': set()}.items():
        private = {'authorization', 'cookie', 'proxy-authorization', 'referer', 'origin'} & set(seen['headers'][path])
        same(private, asks, f'H12 headers of {path}')
    require(all((', login of ' in line) == line.startswith('/me') for line in seen['received']), 'H12 logins', seen['received'])
    same(seen['requests that say more'], [], 'H12 nothing else says who it is')
    same(seen['files'], {name: ['shared_prefs/login.xml'] for name in ['login', 'id', 'address']}, "H12 only the app's own file has it")
    same(seen['log'], {'whole': True, 'says more': []}, "H12 the device's log")


def h13(seen):
    others = {owner: calls for owner, calls in seen['calls'].items() if not owner.startswith(('org.moonpool.', 'androidx.webkit.'))}
    same(others, {
        # It looks for addresses in a text, and has no WebView.
        'androidx.core.text.util.LinkifyCompat': ['WebView.findAddress'],
        # The engine of the library is a service of this package.
        'androidx.javascriptengine.JavaScriptSandbox': ['WebView.getCurrentWebViewPackage'],
        'com.example.corner.MiniAppView': ['WebSettings.setTextZoom', 'WebView.<init>', 'WebView.destroy', 'WebView.setWebViewRenderProcessClient'],
    }, 'H13 who calls WebView and its stores')
    same(seen['what the source names'], [f'android.webkit.{name}' for name in [
        'WebView', 'WebViewRenderProcess', 'WebViewRenderProcessClient']], 'H13 what the source names')
    require('org.moonpool.android.portal.PortalWeb' in seen['calls'], 'H13 the search finds what is there')


def h14(seen):
    for name in ['to the cloud', 'to a new phone']:
        same(seen[name], {'result': ['Success'], 'files': [
            '_manifest', 'f/control.txt', 'r/app_textures', 'sp/AwOriginVisitLoggerPrefs.xml', 'sp/WebViewChromiumPrefs.xml',
        ]}, f'H14 a backup {name}')
    for file in ['shared_prefs/login.xml', 'shared_prefs/moonpool-portal-registrations.xml', 'app_webview/Default']:
        require(file in seen['on the device meanwhile'], f'H14 {file} was there', seen['on the device meanwhile'])
    same(seen['components'], SCREENS, 'H14 other apps can start the first screen, and nothing else')


CASES = [h01, h02, h03, h04, h05, h06, h07, h08, h09, h10, h11, h12, h13, h14]


def main():
    for build in ['debug', 'release']:
        report = json.loads((HERE / f'results/{build}.json').read_text())
        same(report['build'], build, 'the build')
        same(report['sources'], sources(), 'the results belong to other sources of the example')
        same(report['library'], library(), 'the results belong to another state of the libraries')
        for case in CASES:
            seen = report['seen'][case.__name__.upper()]
            case(seen, build) if case is h01 else case(seen)
        place = report['environment']
        print(f'{build}: H01 to H14 hold (Android {place["android"]}, WebView {place["webview"]}, {report["seconds"]} seconds)')


if __name__ == '__main__':
    main()
