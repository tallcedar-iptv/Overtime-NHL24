"""Lines and Strategy take the second look: the L2 Team dropdown replaces the rail (an R2 Lines picker on Lines), a
two-column unit grid with dark slot blocks beside the players list, three columns of strategy sections with arrow
boxes and sliders, Apply pinned under the scrolling content, and every dropped note still gone."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
TABS = WEB / 'js' / 'tabs'
CSS = WEB / 'css' / 'tabs'
LOOK = WEB / 'css' / 'look.css'
JS = WEB / 'js'


def read(p):
    return p.read_text(encoding='utf-8')


def test_lines_page_uses_the_page_bar_pickers_and_hides_the_rail():
    js = read(TABS / 'lines.js')
    assert "useRegisterBar('lines', { main: teamMain, second: linesSecond })" in js
    assert "useRegisterMore('lines', more)" in js
    assert 'glyph="L2"' in js and 'glyph="R2"' in js and 'label="Lines"' in js
    assert 'label="League"' in js and 'rail_league' in js and 'rail_team' in js
    assert "call('lines_page', v)" in js
    assert 'data-pad-group="lines"' in js and 'data-pad-list="lines"' in js
    assert 'data-pad-list="players"' in js and 'data-pad-list="letters"' in js
    assert 'ln-hint' not in js and 'ln-foot-note' not in js and 'page-title' not in js
    assert 'ln-broken note caution' in js and 'ln-warn-mark' in js and 'These lines are mixed up' in js
    assert js.index('ln-left-scroll') < js.index('ln-foot')
    assert 'LETTER_OPTIONS' in js and "value: ''" in js and "call('lines_letter'" in js
    main = read(JS / 'main.js')
    assert "(tab === 'lines' || tab === 'strategy'" in main and "'rail-off'" in main


def test_strategy_page_uses_the_team_picker_and_keeps_its_controls():
    js = read(TABS / 'strategy.js')
    assert "useRegisterBar('strategy', { main: teamMain, second: groupDrop })" in js
    assert "useRegisterMore('strategy', more)" in js
    assert 'glyph="L2"' in js and 'label="League"' in js and 'rail_team' in js
    assert 'data-pad-group="strategy"' in js and 'data-pad-list="strategy"' in js
    assert 'st-foot-note' not in js and 'st-hidden-box' not in js and 'page-title' not in js
    assert js.index('class="st-body scroll"') < js.index('class="st-foot"')
    assert 'glyph="R2"' in js and 'label="Group"' in js and 'Forward lines' in js and 'Defence pairs' in js and 'Team strategies' in js
    assert 'type="range"' in js and 'class="st-words"' in js and 'differ' in js
    assert 'st-problems' in js and 'st-sec' in js and 'st-step' in js and 'st-slider' in js
    assert "call('strategy_set'" in js and "call('strategy_apply'" in js
    assert 'Show the ${s.hidden_count} hidden values' in js and "call('strategy_hidden'" in js
    assert 'not a game value' in js and 'Units differ' in js


def test_lines_styles_are_the_second_look():
    css = read(CSS / 'lines.css')
    assert re.search(r'\.tab-lines\s+\.ln-main\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*2\.1fr\)\s+minmax\(250px,\s*1fr\)', css, re.S)
    assert 'gap: clamp(22px, 3vw, 48px);' in css
    assert re.search(r'\.tab-lines\s+\.ln-units\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)', css, re.S)
    assert '.tab-lines .ln-unit.n4' in css and '.tab-lines .ln-unit.n5' in css
    assert '.tab-lines .ln-slots { display: grid; grid-auto-flow: column;' in css
    assert '.tab-lines .ln-slot.on' in css and 'background: var(--teal); color: var(--ink);' in css
    assert '.tab-lines .ln-foot { flex: none;' in css and 'padding: 0;' in css
    assert '.tab-lines .ln-main.letters { grid-template-columns: minmax(0, 1fr); }' in css
    assert '@container (max-width: 1150px)' in css and '.tab-lines .ln-units { grid-template-columns: 1fr; }' in css
    assert 'font-size: 14px' in css
    assert not re.search(r'outline:\s*\d', css) and 'backdrop-filter' not in css


def test_strategy_styles_are_the_second_look():
    css = read(CSS / 'strategy.css')
    assert '.tab-strategy .st-col { max-width: 800px; margin: 0 auto; }' in css                 # one column: every line of a group
    assert re.search(r'\.tab-strategy\s+\.st-row\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)\s+auto', css, re.S)
    assert '.tab-strategy .st-step { display: grid; grid-template-columns: 22px minmax(0, 1fr) 22px;' in css
    assert '.tab-strategy .st-slider' in css and '.tab-strategy .st-words' in css
    assert '.tab-strategy .st-foot {' in css
    assert '@container (max-width: 700px)' in css
    assert 'font-size: 14px' in css
    assert not re.search(r'outline:\s*\d', css) and 'backdrop-filter' not in css and 'var(--teal)' not in css


def test_toggle_keeps_no_focus_ring_in_a_tools_switch():
    look = read(LOOK)
    assert ':focus-visible, .toggle:focus-visible { outline: none; }' in look
