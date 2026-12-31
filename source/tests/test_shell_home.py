"""The new 0.2.0 frame and Home start page: tab order, Settings, saved tab_name and facts from existing slices."""
import pathlib
import re
import threading
import time
import types

from overtime_roster.app import registry, save_ctl, shell
from overtime_roster.window import main as app_main

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
MAIN_JS = WEB / 'js' / 'main.js'
HOME_JS = WEB / 'js' / 'tabs' / 'home.js'
HOME_RULES = WEB / 'js' / 'home-rules.js'
TAB_IDS = ('home', 'setup', 'patch', 'roster', 'lines', 'strategy', 'mods', 'suite')


def test_tabs_order_labels_and_files():
    ids = re.findall(r"\{ id: '(\w+)', label: '([^']+)'", MAIN_JS.read_text(encoding='utf-8'))
    assert ids == [('home', 'Home'), ('setup', 'Settings'), ('patch', 'Patch'), ('roster', 'Roster'),
                   ('lines', 'Lines'), ('strategy', 'Strategy'), ('mods', 'Mods'), ('suite', 'Suite')]
    assert [i for i, _label in ids] == list(app_main.TABS) == list(shell.TAB_LABELS)
    assert shell.TAB_LABELS['home'] == 'Home' and shell.TAB_LABELS['setup'] == 'Settings'
    part_tabs = [cls.TAB for _key, cls in registry.part_classes() if cls.TAB]
    assert part_tabs == [i for i in TAB_IDS if i != 'home']
    assert HOME_JS.is_file()
    assert (WEB / 'css' / 'tabs' / 'home.css').is_file()
    needed = {pathlib.Path(p).name for p in app_main.NEEDED}
    assert {'home.js', 'home.css', 'pagemore.js'} <= needed
    index = (WEB / 'index.html').read_text(encoding='utf-8')
    assert 'css/tabs/home.css' in index


def test_start_is_home_and_old_tab_names_fall_back():
    _host, ctl, api = app_main.build(reopen=False)
    assert ctl.tab_name == 'home'
    assert ctl.parts['shell'].app()['start'] == 'home'
    api.tab('roster')
    assert ctl.tab_name == 'roster' and ctl.prefs.get('tab_name') == 'roster'
    assert ctl.parts['shell'].app()['start'] == 'roster'
    ctl.remember(tab_name='old-removed-tab')
    assert ctl.parts['shell'].app()['start'] == 'home'
    assert api.tab('home') == {'ok': True} and ctl.tab_name == 'home'
    assert ctl.prefs.get('tab_name') == 'home'


def test_old_keys_still_reach_and_run_every_tab():
    text = MAIN_JS.read_text(encoding='utf-8')
    for needle in ("k === 'q' || k === 'e'", "e.key === 'PageUp'", "e.key === 'PageDown'",
                   "Number(e.key) - 1", "e.key.toLowerCase() === 's'", "e.key === 'ArrowUp'",
                   "k === 'd'", "e.key === 'Enter'"):
        assert needle in text, needle
    for tab in TAB_IDS:
        assert re.search(rf"id: '{tab}', label: '[^']+'", text)
    for tab in TAB_IDS:
        assert (WEB / 'js' / 'tabs' / f'{tab}.js').is_file()


def test_home_uses_existing_slices_and_calls_and_no_network():
    text = HOME_JS.read_text(encoding='utf-8') + '\n' + HOME_RULES.read_text(encoding='utf-8')
    calls = set(re.findall(r"\bcall\('(\w+)'", text))
    assert calls and calls <= set(registry.calls())
    slices = set(re.findall(r"\buseSlice\('(\w+)'", text))
    assert slices and slices <= set(registry.slices())
    assert 'home-rules.js' in HOME_JS.read_text(encoding='utf-8')
    for bad in ('fetch(', 'XMLHttpRequest', 'http://', 'https://'):
        assert bad not in text
    assert "localStorage" in HOME_JS.read_text(encoding='utf-8')


def test_rosters_rows_carry_their_age(monkeypatch):
    now = time.time()
    monkeypatch.setattr(save_ctl.core, 'list_slots', lambda _d: [
        {'slot': 'RosterCustom0', 'label': 'Slot 0', 'name': 'Made-up', 'folder': 'x',
         'problem': '', 'modified': now - 12 * 86400}])
    build = types.SimpleNamespace(save_dir='x', id='hilals', label='Tallcedar-native')
    ctl = types.SimpleNamespace(lock=threading.RLock(), builds=types.SimpleNamespace(current=build),
                                session=None, busy=False)
    row = save_ctl.SaveCtl(ctl).rosters()['rows'][0]
    assert row['age_days'] == 12 and row['saved']
    assert shell.age_days(now - 12 * 86400, now) == 12
    assert shell.age_days(now + 500, now) == 0 and shell.age_days(0, now) == 0
