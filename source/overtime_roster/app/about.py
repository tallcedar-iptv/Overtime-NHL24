"""The About window's text: whose work this is built on. The page gets it in `meta`; shell.open_link opens the links."""
CREDITS = (
    {'id': 'overtime', 'name': 'Overtime, by MatusRiedl / Iksperial', 'licence': 'MIT',
     'text': 'The NHL 19 app this one is made from: its window, its look and its way of editing rosters.',
     'url': 'https://github.com/MatusRiedl/nhl19-pc-online-overtime'},
    {'id': 'hilals', 'name': 'NHL24 PC, by hilals', 'licence': 'GPL-2.0-or-later',
     'text': 'The DLSS build of NHL 24 on PC. You install it yourself; this app starts it and updates it.',
     'url': 'https://github.com/hilals/nhl24pc'},
    {'id': 'hajdeo', 'name': 'NHL24 PC, by HajDEO', 'licence': 'GPL-2.0-or-later',
     'text': 'The original NHL 24 port to PC.', 'url': 'https://github.com/HajDEO/nhl24pc'},
    {'id': 'rostertool', 'name': 'NHL 24 Roster Tool, by hilals', 'licence': 'no licence file',
     'text': "How NHL 24's roster saves are read and written.", 'url': 'https://github.com/hilals/nhl24-roster-tool'},
    {'id': 'shadps4', 'name': 'shadPS4', 'licence': 'GPL-2.0-or-later',
     'text': 'The emulator both builds are made from.', 'url': 'https://github.com/shadps4-emu/shadPS4'},
)
NOTE = ('Not connected to or endorsed by EA SPORTS, the NHL or Sony. You need your own copy of NHL 24. '
        'It holds no game files.')


def link(ident):
    """The address behind a credit, or None."""
    return next((c['url'] for c in CREDITS if c['id'] == ident), None)
