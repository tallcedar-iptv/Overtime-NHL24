"""The controller wired into the page: one install, marked groups and lists, a dialog that holds focus, a loud focus ring."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
JS = WEB / 'js'
TABS = JS / 'tabs'
CONTRACT = ROOT / 'docs' / 'CONTRACT.md'


def test_pad_module_is_served_and_installed():
    from overtime_roster.window import main as app_main
    needed = {pathlib.Path(p).name for p in app_main.NEEDED}
    assert 'pad.js' in needed
    main = (JS / 'main.js').read_text(encoding='utf-8')
    assert "from './pad.js'" in main
    assert 'installPad' in main and '.start()' in main and '.destroy()' in main
    assert '.setRunning(' in main
    assert 'getRunning' in main and 'getTab' in main
    pad = (JS / 'pad.js').read_text(encoding='utf-8')
    assert 'setInterval' not in pad
    assert 'navigator.getGamepads' not in pad.replace('nav.getGamepads', '')


def test_focus_is_a_teal_block_only_for_pad_or_keyboard():
    look = (WEB / 'css' / 'look.css').read_text(encoding='utf-8')
    assert 'input-pad' in look and 'input-key' in look
    assert re.search(r'html\.input-pad :focus[^}]*background:\s*var\(--teal\)', look, re.S)
    assert not re.search(r'outline:\s*3px solid var\(--accent\)', look)
    pad = (JS / 'pad.js').read_text(encoding='utf-8')
    for token in ("'input-pad'", "'input-key'", "'pointer'", 'pointerdown', 'keydown'):
        assert token in pad, token


def test_shell_marks_groups_and_listens_for_the_toast():
    shell = (JS / 'shell.js').read_text(encoding='utf-8')
    for group in ("data-pad-group=\"top\"", "data-pad-group=\"shelf\"",
                  "data-pad-group=\"help\"", "data-pad-group=\"details\""):
        assert group in shell, group
    assert 'data-pad-group="stage"' in (JS / 'main.js').read_text(encoding='utf-8')
    assert 'ot-toast' in shell
    assert 'Use the Windows touch keyboard to type.' in (JS / 'pad.js').read_text(encoding='utf-8')
    assert 'overtime24.pad.touchnote' in (JS / 'pad.js').read_text(encoding='utf-8')


def test_dialog_holds_focus_and_restores_it():
    ui = (JS / 'ui.js').read_text(encoding='utf-8')
    start = ui.index('export function Modal(')
    end = ui.index('\n// --- tables', start)
    modal = ui[start:end]
    for needle in ('role="dialog"', 'aria-modal="true"', 'opener', 'activeElement', 'focusin', 'Tab'):
        assert needle in modal, needle
    assert 'data-pad-group' in modal
    assert "key === 'Escape'" in modal


def test_every_page_marks_a_group_and_its_lists():
    for name in ('home.js', 'setup.js', 'patch.js', 'roster.js', 'lines.js', 'strategy.js', 'mods.js', 'suite.js'):
        text = (TABS / name).read_text(encoding='utf-8')
        assert 'data-pad-group' in text, name
    for name in ('home.js', 'setup.js', 'roster-table.js', 'lines.js', 'strategy.js', 'suite-tuner.js',
                 'suite-jerseys.js', 'suite-textures.js', 'mods.js'):
        text = (TABS / name).read_text(encoding='utf-8')
        assert 'data-pad-list' in text, name
    ui = (JS / 'ui.js').read_text(encoding='utf-8')
    assert 'data-pad-list' in ui
    contract = CONTRACT.read_text(encoding='utf-8')
    assert '## The pad' in contract
    assert 'data-pad-group' in contract and 'data-pad-list' in contract
    assert 'input-pad' in contract and 'input-key' in contract
    assert 'touch keyboard' in contract


def test_dialogs_franchise_emulator_and_parts_mark_their_groups_and_lists():
    ui = (JS / 'ui.js').read_text(encoding='utf-8')
    assert 'data-pad-list="dialog-body"' in ui
    emu = (TABS / 'emusettings.js').read_text(encoding='utf-8')
    assert 'data-pad-list="emu-groups"' in emu
    assert emu.count('data-pad-group="emu-columns"') == 2
    fr = (TABS / 'roster-franchise.js').read_text(encoding='utf-8')
    for needle in ('data-pad-group="franchise"', 'data-pad-list="franchise-changes"',
                   'data-pad-list="franchise-save-list"', 'data-pad-group="franchise-edit"',
                   'data-pad-group="franchise-table"'):
        assert needle in fr, needle
    sheets = (TABS / 'roster-sheets.js').read_text(encoding='utf-8')
    assert 'data-pad-list="refused"' in sheets and 'data-pad-list="sheet-changes"' in sheets
    dialogs = (TABS / 'roster-dialogs.js').read_text(encoding='utf-8')
    assert 'data-pad-group="trade-grid"' in dialogs and 'data-pad-group="new-player"' in dialogs
    assert 'data-pad-group="jersey-view"' in (TABS / 'jersey-view.js').read_text(encoding='utf-8')
    assert 'data-pad-group="roster-card"' in (TABS / 'roster-card.js').read_text(encoding='utf-8')
    assert 'data-pad-group="table"' in (TABS / 'roster-table.js').read_text(encoding='utf-8')
    assert 'data-pad-group="scorebug-cols"' in (TABS / 'suite-scorebug.js').read_text(encoding='utf-8')
    assert 'data-pad-list="presets"' in (TABS / 'suite-tuner.js').read_text(encoding='utf-8')
    pad = (JS / 'pad.js').read_text(encoding='utf-8')
    assert "matches('textarea')" in pad and 'isContentEditable' in pad
    look = (WEB / 'css' / 'look.css').read_text(encoding='utf-8')
    assert 'tbl-body:focus .tbl-row.sel' in look
    assert ':has(.teamstage:not([hidden])) .toasts' in look
    assert '.toasts { left: 50%' in look
    assert '.btn.pick, .btn.primary' in look and 'background: #fff; color: var(--ink-dark)' in look
    assert 'backdrop-filter: none' in look
    shell = (JS / 'shell.js').read_text(encoding='utf-8')
    assert "const order = { plain: 0, primary: 1, danger: 1 };" in shell


def test_suite_right_stick_steps_pages_and_tuner_marks_search_and_apply():
    suite = (TABS / 'suite.js').read_text(encoding='utf-8')
    assert 'export const subStep' in suite and "call('suite_page'" in suite
    tuner = (TABS / 'suite-tuner.js').read_text(encoding='utf-8')
    assert 'data-pad-search' in tuner
    start = tuner.index("call('suite_tuner_apply')")
    line = tuner[tuner.rfind('<${Button}', 0, start):start]
    assert 'data-pad-square' in line or 'data-pad-square' in tuner[start:start + 120]
    mods = (TABS / 'mods.js').read_text(encoding='utf-8')
    assert 'data-pad-group="mods"' in mods
