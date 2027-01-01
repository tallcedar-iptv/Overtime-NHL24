"""Static checks for the Mods tab: registry, tabs/keys/NEFDED, the slash separators, page copy and CSS rules."""
import pathlib
import re
import shutil
import subprocess

from overtime_roster import VERSION
from overtime_roster.app import about, registry
from overtime_roster.app.shell import TAB_LABELS, TEAM_TABS
from overtime_roster.window import main as app_main

ROOT = pathlib.Path(__file__).resolve().parents[1]

def _pyproject_version():
    text = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    return re.search(r'^version = "([^"]+)"', text, re.M).group(1)
WEB = ROOT / 'overtime_roster' / 'web'
MAIN_JS = WEB / 'js' / 'main.js'
MODS_JS = WEB / 'js' / 'tabs' / 'mods.js'
MODS_CSS = WEB / 'css' / 'tabs' / 'mods.css'
APP_CSS = WEB / 'css' / 'app.css'
SHELL_JS = WEB / 'js' / 'shell.js'


def test_registry_has_mods_part_slices_and_calls():
    slices = registry.slices()
    assert slices.get('mods') == 'mods'
    assert len(slices) == len(registry.slices())          # no slice claimed twice (attach raises otherwise)
    mod_keys = {k for k, _m in registry.calls().items() if k.startswith('mods')}
    assert mod_keys == {'mods_pick', 'mods_import', 'mods_check', 'mods_apply', 'mods_revert', 'mods_cancel',
                        'mods_open_backup', 'mods_scan', 'mods_choose', 'mods_even_portraits',
                        'mods_download_start', 'mods_download_pause', 'mods_download_resume', 'mods_download_cancel',
                        'mods_download_add'}
    parts = {key: (module, name) for key, module, name in registry.PARTS}
    assert parts['mods'] == ('mods_ctl', 'ModsCtl')
    classes = dict(registry.part_classes())
    assert 'mods' in classes and classes['mods'].__name__ == 'ModsCtl'
    assert classes['mods'].TAB == 'mods'
    assert classes['mods'].SLICES == {'mods': 'view', 'mods_download': 'download_view'}


def test_tabs_order_labels_and_shortcuts():
    text = MAIN_JS.read_text(encoding='utf-8')
    ids = re.findall(r"\{ id: '(\w+)', label:", text)
    assert ids == ['home', 'setup', 'patch', 'roster', 'lines', 'strategy', 'mods', 'suite'] == list(app_main.TABS)
    mods_line = next(line for line in text.splitlines() if "id: 'mods'" in line)
    assert 'team' not in mods_line
    team_ids = re.findall(r"\{ id: '(\w+)', label: '[^']+', team: true \}", text)
    assert team_ids == ['roster', 'lines', 'strategy']
    assert 'mods' not in TEAM_TABS and TEAM_TABS == ('roster', 'lines', 'strategy')
    assert TAB_LABELS['mods'] == 'Mods' and TAB_LABELS['setup'] == 'Settings'
    needed = {pathlib.Path(p).name for p in app_main.NEEDED}
    assert {'mods.js', 'mods.css'} <= needed
    assert app_main.missing_files() == []


def test_mods_js_uses_its_slice_and_calls_and_names_no_package():
    text = MODS_JS.read_text(encoding='utf-8')
    assert "useSlice('mods')" in text
    calls = set(re.findall(r"\bcall\('(\w+)'", text))
    assert calls and all(c.startswith('mods_') for c in calls)
    assert calls <= {'mods_pick', 'mods_import', 'mods_check', 'mods_apply', 'mods_revert', 'mods_cancel',
                     'mods_open_backup', 'mods_scan', 'mods_choose', 'mods_even_portraits',
                     'mods_download_start', 'mods_download_pause', 'mods_download_resume', 'mods_download_cancel',
                     'mods_download_add'}
    code = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    code = '\n'.join(line for line in code.splitlines() if not line.strip().startswith('//'))
    assert not re.search(r'\bteam\s*[:=]', code)
    assert 'export default function Mods' in text and 'export const tip' in text
    assert 'export const enter' not in text
    assert "call('mods_scan')" in text and "call('mods_choose', t.id, on)" in text and 's.types.map' in text
    assert 'Even out player portraits' in text and "call('mods_even_portraits', on)" in text
    assert 'cannot be selected separately' not in text and '2026' not in text       # the list comes from the scan
    assert 'centre ice' not in text.lower() and 'centericemodding' not in text.lower()   # any package, no maker named
    assert 'Game checked' in text and 'Suite synced to the current game files.' in text
    assert "call('mods_check')" in text and text.count("call('mods_check')") == 1
    assert text.index('title="Installed now"') < text.index('<${Facts} u=${u}/>')        # one column, Details last
    assert 'Toggle' not in text and 'role="checkbox"' not in text                    # ui.js has the checkbox
    assert 'useSlice(\'status\')' not in text


def test_home_css_has_the_bottom_tab_shelf():
    look = (WEB / 'css' / 'look.css').read_text(encoding='utf-8')
    app_css = APP_CSS.read_text(encoding='utf-8')
    assert 'nth-of-type(3)' not in app_css
    assert '.tabshelf' in look and '.shelf-tab' in look and '.shelf-tab.on' in look
    assert '.bottomshelf' in look and '.topstrip' in look
    assert '.tabset button.tab-roster' not in look and '.tabset button.tab-roster' not in app_css


def test_mods_css_is_scoped_tokens_only_and_no_blur():
    text = MODS_CSS.read_text(encoding='utf-8')
    assert 'backdrop-filter' not in text
    assert 'style=' not in text
    assert '.tab-mods' in text and '.md-types' in text and '.md-status' in text and '.md-buttons' in text
    assert not re.search(r'#[0-9a-fA-F]{3,8}\b', text)
    assert re.search(r'rgba?\(', text) is None
    # every selector piece is under .tab-mods (or the .compact wrapper around .tab-mods)
    clean = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    for m in re.finditer(r'([^{}]+)\{[^{}]*\}', clean):
        sel = m.group(1).strip()
        if sel.startswith('@'):
            continue
        for piece in sel.split(','):
            piece = piece.strip()
            if not piece:
                continue
            assert '.tab-mods' in piece, piece


def test_about_credit_and_about_window_url_guard():
    credits = {c['id']: c for c in about.CREDITS}
    assert 'centre_ice_mods' in credits
    c = credits['centre_ice_mods']
    assert c['name'] == 'Centre Ice Mods' and c['licence'] and c['url'] == ''
    shell = SHELL_JS.read_text(encoding='utf-8')
    assert "c.url && html`<${Button} small onClick=${() => call('open_link', c.id)}" in shell


def test_docs_version_and_mods_sections():
    assert VERSION == _pyproject_version()
    contract = (ROOT / 'docs' / 'CONTRACT.md').read_text(encoding='utf-8')
    assert '**Mods**' in contract and 'mods_ctl.py' in contract and 'mods_pkg.py' in contract
    assert "Settings key `mods`" in contract and 'backups/mods' in contract and 'Centre Ice Mods' in contract
    setup = (ROOT / 'docs' / 'SETUP.md').read_text(encoding='utf-8')
    assert '## Mods' in setup and 'cimspkg' in setup and 'cims_mod_backup' in setup
    changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    assert changelog.startswith(f'# Changelog\n\n## {_pyproject_version()}')
    assert 'Mods' in changelog and 'Centre Ice Mods' in changelog


def test_node_syntax_check_if_available():
    node = shutil.which('node')
    if not node:
        return
    # Use the module goal explicitly: node --check <file> does not validate ES module syntax on all Node versions,
    # and a syntax error in one tab file leaves that tab blank at runtime even though the rest of the app loads.
    for path in sorted((WEB / 'js').rglob('*.js')):
        if 'vendor' in path.parts:
            continue
        done = subprocess.run([node, '--input-type=module', '--check'],
                              input=path.read_text(encoding='utf-8'), capture_output=True, text=True,
                              encoding='utf-8', timeout=30)
        assert done.returncode == 0, f'{path.name}: {done.stderr}'


def test_stage04_mods_typed_path_enter_uses_ref():
    text = MODS_JS.read_text(encoding='utf-8')
    assert 'useRef' in text and 'typedRef.current' in text
