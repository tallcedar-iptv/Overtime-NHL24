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
    assert "APP_COLOURS = ['purple', 'blue', 'teal']" in shell
    assert 'document.body.dataset.c = String(i)' in shell
    assert 'setAppColour(readAppColour(), false)' in main
    tokens = (CSS / 'tokens.css').read_text(encoding='utf-8')
    for theme in ('body, body[data-c="0"]', 'body[data-c="1"]', 'body[data-c="2"]'):
        assert theme in tokens, theme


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
