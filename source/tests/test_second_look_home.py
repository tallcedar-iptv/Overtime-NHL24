"""Home in the second look: big Play row, check row, the original puck or TallCedar wide art, all old facts kept."""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOME = (ROOT / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'home.js').read_text(encoding='utf-8')
CSS = (ROOT / 'overtime_roster' / 'web' / 'css' / 'tabs' / 'home.css').read_text(encoding='utf-8')


def test_home_has_the_two_big_rows_and_the_original_art():
    assert "brand/puck.png" in HOME and "brand/tallcedar-wide.png" in HOME
    assert "hajdeo-vram" in HOME
    assert 'hm-row-play' in HOME and 'data-pad-play' in HOME
    assert "call('setup_play')" in HOME
    assert "call('appupdate_check')" in HOME and "call('appupdate_install')" in HOME
    assert 'Check for updates' in HOME
    assert HOME.index('data-pad-play') < HOME.index('<${CheckRow}')  # Play is the first big row
    assert 'Everything is ready.' in HOME and 'None yet' in HOME
    assert 'version ${appupdate.version}' not in HOME


def test_home_keeps_prompts_steps_glance_and_every_page_fold():
    for needle in ('Worth doing now', 'Start here', 'Beside Play', 'Everything else', 'MENU.map',
                   'homePrompts(facts)', 'firstSteps(facts, skipped)', 'data-pad-list="home"',
                   'RosterChoices', 'Not now'):
        assert needle in HOME, needle
    assert 'localStorage' in HOME
    assert CSS.count('var(--teal)') >= 1 and 'var(--head)' in CSS
    assert '.hm-brand { display: flex; order: 2;' in CSS and 'margin-top: auto' in CSS
    assert '.hm-all { grid-column: 1 / -1; grid-row: 2;' in CSS
    assert 'min-height: clamp(38px, 2.9vw, 42px);' in CSS
    assert '.hm-grid:has(.hm-all[open]) .hm-brand { display: none; }' in CSS
    assert 'grid-template-columns: repeat(5, minmax(0, 1fr))' in CSS
    assert 'padding-bottom: 14px;' in CSS
    assert 'outline:' not in CSS and 'backdrop-filter' not in CSS
