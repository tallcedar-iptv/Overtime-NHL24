"""07_mods-and-suite: Mods and Suite in the second look, shared picture change, PutBack only on Mods, Tuner default."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
JS = WEB / 'js' / 'tabs'
CSS = WEB / 'css' / 'tabs'
APP = ROOT / 'overtime_roster' / 'app'


def read(p):
    return p.read_text(encoding='utf-8')


def test_mods_scan_view_sends_picture_and_new_counts():
    py = read(APP / 'mods_ctl.py')
    start = py.index('def _scan_view(')
    end = py.index('\n    def ', start + 10)
    body = py[start:end]
    assert "'pictures': t['pictures']" in body
    assert "'new': t['new']" in body


def test_shared_picture_change_is_used_on_every_picture_page():
    comp = read(JS / 'suite-picture.js')
    assert 'export function PictureChange' in comp
    assert 'export function BeforeAfter' in comp
    for name in ('suite-jerseys.js', 'suite-team.js', 'suite-centerice.js', 'suite-textures.js'):
        text = read(JS / name)
        assert "from './suite-picture.js'" in text, name
        assert 'PictureChange' in text, name
        assert 'PictureChange' in text, name
    from overtime_roster.window import main as app_main
    assert any(pathlib.Path(p).name == 'suite-picture.js' for p in app_main.NEEDED)


def test_putback_is_mounted_only_on_mods():
    mods = read(JS / 'mods.js')
    assert "from '../putback.js'" in mods and '<${PutBack}' in mods
    for p in sorted(JS.glob('suite*.js')):
        assert 'PutBack' not in read(p), p.name


def test_mods_page_has_choose_types_with_pictures_time_line_and_install():
    mods = read(JS / 'mods.js')
    assert "call('mods_pick')" in mods
    assert 't.pictures' in mods
    assert 's.expected' in mods
    assert 'call(mods_scan)' not in mods and "call('mods_scan')" in mods
    assert 'Install' in mods and 'mods_apply' in mods
    code = re.sub(r'/\*.*?\*/', '', mods, flags=re.S)
    code = '\n'.join(l for l in code.splitlines() if not l.strip().startswith('//'))
    assert 'Centre Ice' not in code and 'centericemodding' not in code.lower()
    assert 'data-pad-list="suite-nav"' in read(JS / 'suite.js')


def test_both_picture_pages_show_the_terminal_button():
    pic = read(JS / 'suite-picture.js')
    assert "import { TerminalButton } from '../terminal.js';" in pic
    slot = pic[pic.index('export function TerminalSlot()'):]
    slot = slot[:slot.index('\n}')]
    assert '<${TerminalButton} className="cm-main"/>' in slot
    for name in ('suite-jerseys.js', 'suite-textures.js'):
        text = read(JS / name)
        assert 'TerminalSlot' in text and '<${TerminalSlot}/>' in text, name


    tuner = read(JS / 'suite-tuner.js')
    assert "known" in tuner and 'All settings' in tuner
    assert 'cm-tunedetail' in tuner
    assert 'data-pad-square' in tuner
    assert 'call(\'suite_tuner_apply\')' in tuner
    # the default filter is the plain-name group, not the whole list
    assert re.search(r"group:\s*['\"]known['\"]", tuner)


def test_suite_and_mods_css_keep_the_second_look_shapes():
    suite = read(CSS / 'suite.css')
    mods = read(CSS / 'mods.css')
    assert re.search(r'\.tab-suite \.cm-subpage\.on\s*\{[^}]*background:\s*var\(--white\)', suite, re.S)
    assert re.search(r'\.tab-suite \.cm-subpage\.on\s*\{[^}]*color:\s*var\(--ink-dark\)', suite, re.S)
    assert 'border-radius: 999px' not in suite
    for text, name in ((suite, 'suite.css'), (mods, 'mods.css')):
        assert re.search(r'#[0-9a-fA-F]{3,8}\b', text) is None, name
        assert re.search(r'rgba?\(', text) is None, name
        assert 'backdrop-filter' not in text, name
        assert not re.search(r'font-size:\s*(?:[0-9]|1[0-3](?:\.\d+)?)px', text), name
