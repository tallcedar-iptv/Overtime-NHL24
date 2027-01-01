"""The second look's frame and shared controls: puck header, page bar Tools, bottom tabs, app colour and row shapes."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
JS = WEB / 'js'
CSS = WEB / 'css'


def test_header_has_original_puck_wordmark_build_roster_and_play():
    shell = (JS / 'shell.js').read_text(encoding='utf-8')
    assert 'brand/puck.png' in shell and 'OVERTIME' in shell
    assert 'data-pad-group="top"' in shell
    assert 'setup_play' in shell and 'Play NHL 24' in shell
    assert 'setup_build' not in shell  # clicking build opens Settings, no call
    assert "go('setup')" in shell
    assert 'brand/tallcedar-wide.png' not in shell  # Home shows the wide art, the header keeps the puck


def test_page_bar_has_one_tools_dropdown_and_the_tabs_have_glyphs():
    shell = (JS / 'shell.js').read_text(encoding='utf-8')
    assert 'export function PageBar' in shell
    assert 'which="tools"' in shell and 'glyph="OPTIONS"' in shell
    assert 'id="pagebar"' in shell
    for item in ('Logs', 'About', 'Error log', 'Open backups folder'):
        assert item in shell, item
    assert 'k="L1"' in shell and 'k="R1"' in shell
    main = (JS / 'main.js').read_text(encoding='utf-8')
    assert '<${PageBar} tab=${tab}' in main
    assert "id: 'home', label: 'Home'" in main and "id: 'setup', label: 'Settings'" in main


def test_app_colour_is_read_from_local_storage_and_applied_to_body():
    shell = (JS / 'shell.js').read_text(encoding='utf-8')
    main = (JS / 'main.js').read_text(encoding='utf-8')
    assert "APP_COLOUR_KEY = 'overtime24.app.colour'" in shell
    assert "APP_COLOURS = ['purple', 'blue', 'teal', 'slate', 'plum']" in shell
    assert 'document.body.dataset.c = String(i)' in shell
    assert 'setAppColour(readAppColour(), false)' in main
    tokens = (CSS / 'tokens.css').read_text(encoding='utf-8')
    for theme in ('body, body[data-c="0"]', *(f'body[data-c="{n}"]' for n in range(1, 5))):
        assert theme in tokens, theme


def _light(rgb):
    part = [c / 255 for c in rgb]
    r, g, b = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in part]
    return .2126 * r + .7152 * g + .0722 * b


def test_slate_and_plum_keep_white_text_readable_and_differ_from_purple():
    tokens = (CSS / 'tokens.css').read_text(encoding='utf-8')
    themes = {}
    for n in (0, 3, 4):
        block = re.search(r'body\[data-c="%d"\] \{([^}]*)\}' % n, tokens).group(1)
        themes[n] = {k: [int(v[i:i + 2], 16) for i in (0, 2, 4)] for k, v in re.findall(r'--(g1|g2|g3|head|deep): #([0-9A-Fa-f]{6})', block)}
    for n in (3, 4):
        assert set(themes[n]) == {'g1', 'g2', 'g3', 'head', 'deep'}
        for name, rgb in themes[n].items():
            for over in (0, .07):                # the ground itself, and under a filled block's white wash
                shade = [c + (255 - c) * over for c in rgb]
                assert 1.05 / (_light(shade) + .05) >= 4.5, (n, name)
        assert sum((a - b) ** 2 for a, b in zip(themes[n]['head'], themes[0]['head'])) ** .5 > 45, n
    colours = (JS / 'tabs' / 'setup.js').read_text(encoding='utf-8')
    assert "label: 'Slate'" in colours and "label: 'Plum'" in colours


def test_share_and_both_sticks_work_from_any_page_and_tools_opens_the_terminal():
    shell, main, pad = [(JS / n).read_text(encoding='utf-8') for n in ('shell.js', 'main.js', 'pad.js')]
    assert 'UpdateButton' not in shell and 'Check for updates' in shell and "k=\"L3R3\"" in shell
    assert "call('setup_play')" in shell and 'play && play.can' in shell      # L3+R3 goes through the Play button's gate
    assert 'onShare: checkUpdates' in main and 'onPlay:' in main
    assert "if ((modal || getBusy() || typing) && (action === 'share' || action === 'play')) continue;" in pad
    assert "label: 'Assistant setup'" in shell and 'openTerminal(terminal)' in shell
    term = (JS / 'terminal.js').read_text(encoding='utf-8')
    assert "'TallCedar Terminal' : 'Get TallCedar Terminal'" in term and 'export function TerminalButton' in term


def test_game_builds_are_in_settings_with_every_call_patch_had():
    builds = (JS / 'tabs' / 'setup-builds.js').read_text(encoding='utf-8')
    for name in ('patch_check', 'patch_auto', 'patch_update', 'patch_cancel', 'patch_rollback', 'patch_repair',
                 'patch_notes', 'patch_versions'):
        assert f"call('{name}'" in builds, name
    assert '<${BuildsCard}/>' in (JS / 'tabs' / 'setup.js').read_text(encoding='utf-8')


def test_suite_bar_has_three_headings_over_every_page():
    suite = (JS / 'tabs' / 'suite.js').read_text(encoding='utf-8')
    for name in ('Create', 'Gameplay', 'Manage', 'textures', 'jerseys', 'centerice', 'scorebug', 'teams', 'tuner', 'game',
                 'settings', 'mods', 'package'):
        assert f"'{name}'" in suite, name


def test_shared_controls_have_the_mockup_shapes():
    ui = (JS / 'ui.js').read_text(encoding='utf-8')
    for name in ('Glyph', 'Dropdown', 'StepRow', 'SliderRow', 'SwitchRow', 'SearchField', 'Fold', 'Section'):
        assert f'export function {name}' in ui, name
    assert "data-drop=${which}" in ui
    assert "which === 'tools' && 'ts-more-menu'" in ui
    assert "e.key === 'Escape'" in ui
    assert "role=\"switch\"" in ui and 'aria-checked' in ui
    assert 'data-pad-search' in ui and 'data-step' in ui and 'data-slider' in ui
    assert 'fold-mark' in ui
    # the glyph pair carries PlayStation and Xbox signs, chosen by pad kind
    assert "L2: ['L2', 'LT']" in ui and "OPTIONS: ['OPTIONS', 'MENU']" in ui and "TRIANGLE: ['△', 'Y']" in ui
    look = (CSS / 'look.css').read_text(encoding='utf-8')
    assert 'background: var(--teal) !important' in look
    assert 'outline: none !important' in look
    assert '.r.sw[data-at="1"]' in look and '.fold.open > button' in look
    assert 'min-width: 8.4em' in look


def test_pad_reads_the_new_buttons_and_right_stick():
    pad = (JS / 'pad.js').read_text(encoding='utf-8')
    for token in ('square: b(SQUARE)', 'triangle: b(TRIANGLE)', 'options: b(OPTIONS)',
                  'rleft: rh && rx < 0', 'rright: rh && rx > 0', 'rup: rv && ry < 0', 'rdown: rv && ry > 0'):
        assert token in pad, token
    assert "openDrop('main')" in pad and "openDrop('second')" in pad and "openDrop('tools')" in pad
    assert 'focusSearch()' in pad and 'squareAct()' in pad
    assert 'export function padKind' in pad


def test_look_has_no_old_outline_ring_or_blur():
    look = (CSS / 'look.css').read_text(encoding='utf-8')
    assert 'backdrop-filter: none' in look
    assert not re.search(r'outline:\s*3px', look)
    assert 'border-radius: 8px' in look  # dropdowns and dialogs
    assert re.search(r'\.cta, \.btn\.pick, \.btn\.primary', look)
