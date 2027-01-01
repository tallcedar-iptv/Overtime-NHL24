"""Static checks for the Suite tab: tabs/keys/NEEDED, slash CSS, cm- CSS, slices/calls, tokens, accessibility, docs."""
import pathlib
import re
import shutil
import subprocess

from overtime_roster import VERSION
from overtime_roster.app import about, registry, suite_ctl
from overtime_roster.app.shell import TAB_LABELS, TEAM_TABS
from overtime_roster.window import main as app_main

ROOT = pathlib.Path(__file__).resolve().parents[1]

def _pyproject_version():
    text = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    return re.search(r'^version = "([^"]+)"', text, re.M).group(1)
WEB = ROOT / 'overtime_roster' / 'web'
JS = WEB / 'js' / 'tabs'
SUITE_JS = sorted(JS.glob('suite*.js'))
SUITE_CSS = WEB / 'css' / 'tabs' / 'suite.css'
MAIN_JS = WEB / 'js' / 'main.js'
APP_CSS = WEB / 'css' / 'app.css'
TOKENS_CSS = WEB / 'css' / 'tokens.css'
APP_DIR = ROOT / 'overtime_roster' / 'app'

BASE_CALLS = {
    'suite_page', 'suite_refresh', 'suite_cancel', 'suite_open_folder', 'suite_setting',
    'suite_pick_setting', 'suite_tex_list', 'suite_tex_browse', 'suite_tex_pick', 'suite_tex_layer',
    'suite_tex_export', 'suite_tex_design', 'suite_tex_replace_pick', 'suite_tex_replace_path', 'suite_tex_clear',
    'suite_tex_add_mod', 'suite_scorebug_style', 'suite_scorebug_set', 'suite_scorebug_reset',
    'suite_scorebug_teams', 'suite_scorebug_colour', 'suite_scorebug_pack_pick',
    'suite_scorebug_pack_import', 'suite_scorebug_pack_export', 'suite_scorebug_apply',
    'suite_scorebug_read', 'suite_scorebug_preview', 'suite_db_pick', 'suite_db_open', 'suite_db_close', 'suite_db_pick_meta',
    'suite_db_table', 'suite_db_filter', 'suite_db_set', 'suite_db_revert', 'suite_db_save',
    'suite_db_export_csv', 'suite_db_import_csv', 'suite_db_copy_five', 'suite_mods_apply',
    'suite_mods_undo', 'suite_mods_restore_stock', 'suite_mods_delete', 'suite_mods_open_backup',
    'suite_pkg_pick', 'suite_pkg_build', 'suite_pkg_inspect', 'suite_pkg_open',
    'suite_centerice_slot', 'suite_centerice_link', 'suite_centerice_fetch', 'suite_centerice_pick',
    'suite_centerice_path', 'suite_centerice_build', 'suite_centerice_export', 'suite_centerice_apply',
    'suite_centerice_verify', 'suite_centerice_undo',
    'suite_jerseys_read', 'suite_jerseys_team', 'suite_jerseys_tick', 'suite_jerseys_add',
    'suite_jerseys_pick', 'suite_jerseys_give', 'suite_jerseys_remove', 'suite_jerseys_export', 'suite_jerseys_replace', 'suite_jerseys_restore',
}
UPDATE_CALLS = {'suite_update_pick', 'suite_update_check', 'suite_update_apply', 'suite_update_rollback'}
ONLINE_BANNED = re.compile('puck ?' 'peak|shad' 'net|lob' 'by|multi' 'player|face' 'off|blue' 'line|dis' 'cord|cof' 'fee', re.I)


def _code(text):
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    return '\n'.join(line for line in text.splitlines() if not line.strip().startswith('//'))


def test_tab_order_labels_and_shortcuts():
    ids = re.findall(r"\{ id: '(\w+)', label:", MAIN_JS.read_text(encoding='utf-8'))
    classes = dict(registry.part_classes())
    part_tabs = [cls.TAB for _key, cls in registry.part_classes() if cls.TAB]
    assert ids == ['home', 'setup', 'patch', 'roster', 'lines', 'strategy', 'mods', 'suite'] == list(app_main.TABS)
    assert ids[1:] == part_tabs == [i for i in TAB_LABELS if i != 'home']
    assert list(TAB_LABELS) == ids
    assert ids[-1] == 'suite' and ids[-2] == 'mods'
    assert TAB_LABELS['suite'] == 'Suite'
    assert 'suite' not in TEAM_TABS and TEAM_TABS == ('roster', 'lines', 'strategy')
    main_text = MAIN_JS.read_text(encoding='utf-8')
    suite_line = next(line for line in main_text.splitlines() if "id: 'suite'" in line)
    assert 'team' not in suite_line
    team_ids = re.findall(r"\{ id: '(\w+)', label: '[^']+', team: true \}", main_text)
    assert team_ids == ['roster', 'lines', 'strategy']


def test_needed_lists_all_suite_files_and_they_exist():
    needed = {pathlib.Path(p).name for p in app_main.NEEDED}
    assert {'suite.js', 'suite.css', 'suite-textures.js', 'suite-texbrowse.js', 'suite-centerice.js', 'suite-scorebug.js',
            'suite-teams.js', 'suite-team.js', 'suite-tuner.js', 'echo.js', 'suite-mods.js', 'suite-package.js', 'suite-jerseys.js', 'suite-picture.js', 'jersey-view.js', 'score_clock_espn.gfx',
            'score_clock_prime.gfx', 'preview.html', 'espn.swf', 'prime.swf', 'ruffle.js'} <= needed
    assert app_main.missing_files() == []
    assert len(SUITE_JS) == 12


def test_registry_part_slices_and_calls():
    parts = {key: (module, name) for key, module, name in registry.PARTS}
    assert parts['suite'] == ('suite_ctl', 'SuiteCtl')
    classes = dict(registry.part_classes())
    cls = classes['suite']
    assert cls.__name__ == 'SuiteCtl' and cls.TAB == 'suite'
    slices = registry.slices()
    assert set(cls.SLICES) == {'suite', 'suite_textures', 'suite_centerice', 'suite_scorebug',
                               'suite_teams', 'suite_mods', 'suite_package', 'suite_jerseys'}
    assert all(name.startswith('suite') for name in cls.SLICES)
    assert all(slices.get(name) == 'suite' for name in cls.SLICES)
    assert set(cls.CALLS) == BASE_CALLS | UPDATE_CALLS
    assert all(name.startswith('suite_') for name in cls.CALLS)
    assert len(cls.CALLS) == 72
    assert 'suite_pkg_install' not in cls.CALLS and 'suite_pkg_revert' not in cls.CALLS
    pages = {p['id']: p['slice'] for p in suite_ctl.PAGES}
    assert pages == {'game': 'suite', 'settings': 'suite', 'textures': 'suite_textures',
                     'jerseys': 'suite_jerseys', 'centerice': 'suite_centerice', 'scorebug': 'suite_scorebug',
                     'teams': 'suite_teams', 'tuner': 'suite_tuner', 'mods': 'suite_mods',
                     'package': 'suite_package'}
    assert set(pages.values()) - {'suite_tuner'} <= set(cls.SLICES) and slices['suite_tuner'] == 'tuner'


def test_frame_tab_shelf_has_every_tab():
    text = APP_CSS.read_text(encoding='utf-8')
    look = (WEB / 'css' / 'look.css').read_text(encoding='utf-8')
    assert 'nth-of-type(3)' not in text
    assert '.tabset button.tab-roster' not in text
    assert '.shelf-tab' in look and '.shelf-tab.on' in look
    main = MAIN_JS.read_text(encoding='utf-8')
    assert "{ id: 'home', label: 'Home' }" in main and "{ id: 'setup', label: 'Settings' }" in main


def test_suite_js_uses_only_declared_slices_and_calls():
    registered_slices = set(registry.slices())
    registered_calls = set(registry.calls())
    for path in SUITE_JS:
        text = _code(path.read_text(encoding='utf-8'))
        for name in re.findall(r"\buseSlice\('(\w+)'", text):
            assert name in registered_slices, f'{path.name}: {name}'
            assert name.startswith('suite'), f'{path.name}: {name}'
        for name in re.findall(r"\bcall\('(\w+)'", text):
            assert name in registered_calls, f'{path.name}: {name}'
            assert name.startswith('suite_'), f'{path.name}: {name}'
        assert 'suite_pkg_install' not in text and 'suite_pkg_revert' not in text
        assert 'mods_engine' not in text
        assert 'suite_game' not in text and 'suite_settings' not in text
    mods = (JS / 'suite-mods.js').read_text(encoding='utf-8')
    assert "useSlice('suite_mods')" in mods
    assert not re.search(r"useSlice\('(?!suite_mods)", mods)
    assert 'install on the Mods tab' in mods and 'busy' in mods and 'u.state' in mods
    assert 'match' not in mods.lower() or 'matching' not in mods.lower()
    suite_js = (JS / 'suite.js').read_text(encoding='utf-8')
    assert 'export default function Suite' in suite_js and 'export const tip' in suite_js
    assert 'export const enter' not in suite_js and 'onKey' not in suite_js and 'Modals' not in suite_js
    for name in ('suite-textures.js', 'suite-centerice.js', 'suite-scorebug.js', 'suite-teams.js',
                 'suite-mods.js', 'suite-package.js', 'suite-jerseys.js'):
        assert f"import {name[:-3].replace('-', ' ').title().replace(' ', '')}" in suite_js or name in suite_js
        assert re.search(rf"from './{re.escape(name)}'", suite_js)


def test_suite_pages_match_the_slice_mapping():
    suite_js = (JS / 'suite.js').read_text(encoding='utf-8')
    for pid in ('game', 'settings', 'textures', 'jerseys', 'centerice', 'scorebug', 'teams', 'tuner', 'mods', 'package'):
        assert f"page === '{pid}'" in suite_js
    assert "call('suite_page'" in suite_js
    assert 'pages' in suite_js and 'u.pages' in suite_js


def test_suite_css_scoped_prefixed_tokens_only_and_no_blur():
    text = SUITE_CSS.read_text(encoding='utf-8')
    assert 'backdrop-filter' not in text
    assert 'style=' not in text
    assert 'http://' not in text and 'https://' not in text
    assert re.search(r'#[0-9a-fA-F]{3,8}\b', text) is None
    assert re.search(r'rgba?\(', text) is None
    assert '.tab-suite' in text and '.cm-subnav' in text and '.cm-fold' in text and '.cm-row' in text
    clean = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    for match in re.finditer(r'([^{}]+)\{[^{}]*\}', clean):
        sel = match.group(1).strip()
        if not sel or sel.startswith('@'):
            continue
        for piece in sel.split(','):
            piece = piece.strip()
            if piece:
                assert '.tab-suite' in piece, piece
    # every referenced token is defined and the old undefined names are absent
    defined = set(re.findall(r'(--[\w-]+)\s*:', TOKENS_CSS.read_text(encoding='utf-8') + '\n' + text))
    refs = set(re.findall(r'var\((--[\w-]+)\)', text))
    assert refs, 'suite.css should reference tokens'
    assert refs <= defined, f'undefined tokens: {sorted(refs - defined)}'
    assert 'var(--bg)' not in text and 'var(--card)' not in text
    # suite JS style object values: any var(--x) must also be defined
    for path in SUITE_JS:
        js_text = path.read_text(encoding='utf-8')
        for name in re.findall(r'var\((--[\w-]+)\)', js_text):
            assert name in defined, f'{path.name}: {name}'
    # no other tab's class prefix is introduced in the Suite files
    for path in (*SUITE_JS, SUITE_CSS):
        text = path.read_text(encoding='utf-8')
        assert not re.search(r'\b(?:su|gp|md)-[A-Za-z][\w-]*', text), path.name
    # narrow and compact rules present
    assert 'max-width: 1100px' in text and 'grid-template-columns: 1fr' in text
    assert '.compact .tab-suite .columns.cm' in text


def test_suite_js_no_string_styles_no_urls_and_no_banned_words():
    banned = ('cims_mod_backup', 'CIMS-Mod-Installer', 'CenterIceMods',
              'nhl27_bridge', 'pickle', 'subprocess', 'os.system', 'socket', 'urllib', 'requests',
              'mods_engine', 'suite_pkg_install', 'suite_pkg_revert', '%APPDATA%')
    for path in SUITE_JS + [SUITE_CSS]:
        text = path.read_text(encoding='utf-8')
        assert 'http://' not in text and 'https://' not in text, path.name
        assert re.search(r'style=\$\{\s*[`\'"]|style="', text) is None, path.name
        for word in banned:
            assert word not in text, f'{path.name}: {word}'
        checked = text
        if path.name == 'suite-centerice.js':
            # The user-triggered Center Ice fetch names its allow-listed site; every other online word stays banned.
            checked = re.sub(r'TheFaceoff\.net|thefaceoff\.net', '', text)
        assert not ONLINE_BANNED.search(checked), path.name


def test_suite_subnav_selected_state_is_strong_and_accessible():
    text = SUITE_CSS.read_text(encoding='utf-8')
    on = re.search(r'\.tab-suite \.cm-subpage\.on\s*\{([^}]*)\}', text)
    assert on, '.cm-subpage.on rule missing'
    body = on.group(1)
    assert 'background: var(--white)' in body
    assert 'color: var(--ink-dark)' in body
    assert 'box-shadow: none' in body
    assert re.search(r'\.tab-suite \.cm-subpage:hover\s*\{[^}]*var\(--white\)', text)
    assert re.search(r'\.tab-suite \.cm-subpage:focus-visible\s*\{[^}]*outline:\s*none', text)
    narrow = text.split('@media (max-width: 1100px)', 1)[1].split('\n}', 1)[0]
    assert '.tab-suite .cm-subpage' in narrow and 'padding:' in narrow


def test_suite_ui_update_checked_synced_and_scorebug_wording():
    suite_js = (JS / 'suite.js').read_text(encoding='utf-8')
    assert 'US 1.60 already installed in game-UPDATE.' in suite_js
    assert 'Game checked' in suite_js and 'Suite synced' in suite_js
    assert 'Mod package installed' in suite_js
    assert 'Style movie folder (optional override)' in suite_js
    assert 'bundled ESPN+ and NHL on Prime Video style movies' in suite_js
    assert 'Nothing is downloaded' in suite_js
    assert 'score_clock_espn.gfx' not in suite_js and 'score_clock_prime.gfx' not in suite_js
    assert '${updInstalled\n          ? canRollback' in suite_js
    assert '${updInstalled\n            ? html`<div class="cm-status cm-confirm"' in suite_js
    scorebug = (JS / 'suite-scorebug.js').read_text(encoding='utf-8')
    assert 'style movies are included with Overtime' in scorebug
    assert 'no mod package is needed' in scorebug
    assert 'Nothing is downloaded' in scorebug
    assert 'score_clock_espn.gfx' not in scorebug and 'score_clock_prime.gfx' not in scorebug
    assert 'u.template.source' in scorebug
    assert "if (text === 'bundled') return 'Bundled with Overtime';" in scorebug
    assert 'Style movie ready' in scorebug
    assert 'suite_scorebug_preview' in scorebug
    assert 'Power play' in scorebug and 'Penalty kill' in scorebug and 'Whole screen' in scorebug
    assert 'Dark background' in scorebug


def test_suite_python_has_only_allowed_source_helpers():
    banned = ('CIMS-Mod-Installer', 'nhl27_bridge', 'pickle', 'socket', 'urllib', 'requests', 'os.system',
              'mods_engine', 'suite_pkg_install', 'suite_pkg_revert')
    found = {word: [] for word in banned}
    helper_sites = {'CenterIceModdingSuite': [], 'cims_mod_backup': [], 'subprocess': []}
    for path in sorted(APP_DIR.glob('suite_*.py')):
        text = path.read_text(encoding='utf-8')
        for word in banned:
            if word in text:
                found[word].append(path.name)
        for word in helper_sites:
            if word in text:
                helper_sites[word].append(path.name)
        assert not ONLINE_BANNED.search(text), path.name
    assert all(not names for names in found.values()), found
    # The user's own style movie source helper lives only in suite_scorebug; the read-only backup presence check only
    # in suite_engine; the bundled emulator runner only in suite_update.
    assert helper_sites['CenterIceModdingSuite'] == ['suite_scorebug.py']
    assert helper_sites['cims_mod_backup'] == ['suite_engine.py']
    assert helper_sites['subprocess'] == ['suite_update.py']
    engine = (APP_DIR / 'suite_engine.py').read_text(encoding='utf-8')
    line = next(l for l in engine.splitlines() if 'cims_mod_backup' in l)
    assert 'os.path.isfile' in line
    assert not (APP_DIR / 'suite_mods.py').exists()


def test_update_helper_ui_calls_present():
    text = '\n'.join(p.read_text(encoding='utf-8') for p in SUITE_JS)
    for name in ('suite_update_pick', 'suite_update_check', 'suite_update_apply', 'suite_update_rollback'):
        assert f"call('{name}'" in text, name
    assert 'US 1.60 update' in text


def test_accessibility_markers():
    suite_js = (JS / 'suite.js').read_text(encoding='utf-8')
    assert 'aria-label="Suite pages"' in suite_js
    assert 'aria-current' in suite_js
    assert 'role="status"' in suite_js
    for path in SUITE_JS:
        text = path.read_text(encoding='utf-8')
        assert 'role="status"' in text, path.name
    textures = (JS / 'suite-textures.js').read_text(encoding='utf-8')
    scorebug = (JS / 'suite-scorebug.js').read_text(encoding='utf-8')
    assert 'alt="Texture preview"' in textures
    assert 'alt="Rough scorebug preview"' in scorebug
    assert 'aria-hidden="true"' in scorebug


def test_about_credits_and_empty_url_link():
    credits = {c['id']: c for c in about.CREDITS}
    assert credits['centre_ice_mods']['name'] == 'Centre Ice Mods'
    assert credits['moneypuck']['name'] == 'MoneyPuck.com'
    for ident in ('centre_ice_mods', 'moneypuck'):
        assert credits[ident]['url'] == ''
        assert about.link(ident) is None


def test_docs_mention_suite_update_helper_and_credits():
    assert VERSION == _pyproject_version()
    contract = (ROOT / 'docs' / 'CONTRACT.md').read_text(encoding='utf-8')
    assert '## Suite' in contract and 'Centre Ice Mods' in contract and 'suite_update_pick' in contract
    setup = (ROOT / 'docs' / 'SETUP.md').read_text(encoding='utf-8')
    assert '## Suite' in setup and 'US 01.00' in setup and 'EU' in setup and 'Centre Ice Mods' in setup
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert 'Suite tab' in readme and 'Centre Ice Mods' in readme and 'MoneyPuck.com' in readme
    changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    assert changelog.startswith(f'# Changelog\n\n## {_pyproject_version()}')
    assert 'Suite' in changelog and 'US 1.60 update helper' in changelog and 'Centre Ice Mods' in changelog


def test_node_syntax_check_if_available():
    node = shutil.which('node')
    if not node:
        return
    # Explicit module goal so every ES module is parsed the way the browser loads it.
    for path in sorted((WEB / 'js').rglob('*.js')):
        if 'vendor' in path.parts:
            continue
        done = subprocess.run([node, '--input-type=module', '--check'],
                              input=path.read_text(encoding='utf-8'), capture_output=True, text=True,
                              encoding='utf-8', timeout=30)
        assert done.returncode == 0, f'{path.name}: {done.stderr}'


def test_stage04_typed_path_enter_uses_refs_and_ui_fixes_are_present():
    for name in ('mods.js', 'suite.js', 'suite-picture.js', 'suite-scorebug.js',
                 'suite-teams.js', 'suite-package.js'):     # the other pages type paths in PathAsk
        path = JS / name if name != 'mods.js' else WEB / 'js' / 'tabs' / 'mods.js'
        text = path.read_text(encoding='utf-8')
        assert 'useRef' in text, name
        assert re.search(r"\b\w*Ref\.current\b", text), f'{name}: typed path ref missing'
        assert not re.search(r"const\s+use\w*Path\s*=\s*\(\)\s*=>\s*\{[^}]*\b(?!.*Ref)\w*Path\.trim\(\)", text)
    textures = (JS / 'suite-textures.js').read_text(encoding='utf-8')
    assert "Try scanning again" in textures and "Scan again" in textures
    assert "suite_tex_list" in textures and "scan.state === 'ready'" in textures
    teams = (JS / 'suite-teams.js').read_text(encoding='utf-8')
    assert "call('suite_db_pick_meta', v)" in teams and 'metaTyping' in teams
    scorebug = (JS / 'suite-scorebug.js').read_text(encoding='utf-8')
    assert 'aria-label=${item.label}' in scorebug and 'ariaLabel=${item.label}' in scorebug
    suite = (JS / 'suite.js').read_text(encoding='utf-8')
    assert 'Backups are in the Suite backups folder' in suite
    patch = ''.join(p.read_text(encoding='utf-8') for p in sorted((WEB / 'js' / 'tabs').glob('patch*.js')))
    assert "Ratings Model" in patch and "Centre Ice" not in patch
    assert "ratings file" not in patch and "ratings.json" not in patch


def test_docs_describe_two_modes_raw_stat_model_and_calibration_only_ratings_json():
    core24 = (ROOT / 'docs' / 'CORE24.md').read_text(encoding='utf-8')
    contract = (ROOT / 'docs' / 'CONTRACT.md').read_text(encoding='utf-8')
    setup = (ROOT / 'docs' / 'SETUP.md').read_text(encoding='utf-8')
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    root_readme = (ROOT.parent / 'README.md').read_text(encoding='utf-8')
    for text in (core24, contract, setup, readme, changelog):
        assert 'Roster + ratings' in text and 'Roster update' in text
        assert 'MoneyPuck.com' in text and 'AHL' in text
    # a player sees one button since 0.2.1, not the two modes inside
    assert 'Update all' in root_readme and 'MoneyPuck.com' in root_readme and 'AHL' in root_readme
    # the public root README no longer carries the developer note about ratings.json
    for text in (core24, contract, setup, readme, changelog):
        assert 'ratings.json' in text
        assert 'calibration-only' in text or 'calibration only' in text or 'calibration/validation' in text
        assert 'never reads' in text or 'never read' in text
    assert 'two modes' in contract and 'two modes' in setup
    assert 'centre_ice' in contract and 'ratings_total' in core24 and 'ratings_outside' in core24
    assert 'attribute-based rating refresh' not in root_readme
    assert 'attribute-based rating refresh' not in core24 and 'attribute-based rating refresh' not in setup


def test_stage04_packaged_notice_and_root_readme_credit_and_version():
    root = ROOT.parent
    packaged = (ROOT / 'NOTICE.md').read_text(encoding='utf-8')
    root_notice = (root / 'NOTICE.md').read_text(encoding='utf-8')
    for text in (packaged, root_notice):
        assert 'Centre Ice Mods' in text and 'MoneyPuck.com' in text
        assert 'no raw data redistributed' in text
    assert 'optional user-triggered Centre Ice ratings' not in root_notice
    readme = (root / 'README.md').read_text(encoding='utf-8')
    assert f'Current version: **{_pyproject_version()}**' in readme
    assert f"What's new in {_pyproject_version()}" in readme
    assert 'Ratings Model' in readme and 'Suite' in readme and 'MoneyPuck.com' in readme


def test_scorebug_preview_uses_one_frame_and_messages():
    page = (JS / 'suite-scorebug.js').read_text(encoding='utf-8')
    assert 'postMessage' in page and 'ot24-preview' in page and 'setTimeout(() => setFrameSrc' not in page
    assert 'ot24-preview-idle' in page and 'ot24-preview-shown' in page
    # the overlay waits for the first picture (not the frame's load) and turns into a plain-words note on failure
    assert 'ot24-preview-failed' in page and 'firstShown' in page and 'could not start' in page
    assert "}, '*')" not in page and 'previewOrigin' in page
    # local-first: the 2 s expiry starts at the reply and a refused call drops the local value at once
    assert 'LOCAL_HOLD_MS' in page and 'reply.error) dropLocal(key)' in page and 'setTimeout(() => setLocal' not in page
    frame = (ROOT / 'overtime_roster' / 'assets' / 'scorebug' / 'preview' / 'preview.html').read_text(encoding='utf-8')
    assert 'addEventListener("message"' in frame and 'e.source !== window.parent' in frame
    assert 'Date.now()' not in frame


def test_scorebug_previewer_note_is_shown_once():
    page = (JS / 'suite-scorebug.js').read_text(encoding='utf-8')
    assert page.count('previewer.note') == 1      # only the Live preview card's Empty shows it
