"""Roster and Franchise take the second look: a Roster / Franchise subpage row and L2 Team / R2 Show in the page
bar, a white search box and purple-head table left, the card with its folds right, the quiet save bar below, and
the rail only in Franchise."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
TABS = WEB / 'js' / 'tabs'
CSS = WEB / 'css' / 'tabs' / 'roster.css'
LOOK = WEB / 'css' / 'look.css'
JS = WEB / 'js'


def read(p):
    return p.read_text(encoding='utf-8')


def test_roster_and_franchise_share_the_page_bar_subpages_and_dropdowns():
    js = read(TABS / 'roster.js')
    assert 'useRegisterBar' in js and "useRegisterBar('roster'" in js
    assert 'data-sub=${value}' in js and "['roster', 'Roster']" in js and "['franchise', 'Franchise']" in js
    assert 'glyph="L2"' in js and 'glyph="R2"' in js and 'label="Show"' in js
    assert 'ro-title' not in js and 'page-title' not in js and 'ro-modes' not in js and 'Modes' not in js
    assert 'role="tab"' not in js
    assert "useRegisterMore('roster'" in js
    assert 'className="ro-new-btn"' in js and 'New player...' in js
    for label in ('Check roster...', 'Utah colours', 'Export to spreadsheet', 'Import spreadsheet'):
        assert label in js, label
    assert 'ro-scope' in js and 'label="League"' in js
    for value in ('This team', 'This league', 'Everyone'):
        assert value in js, value
    assert "call('franchise_view', value)" in js
    assert "call('rail_team', v)" in js and "call('rail_league', v)" in js
    assert "call('franchise_search', '', v)" in js and "call('roster_search'" in js
    shell = read(JS / 'shell.js')
    assert '${bar && bar.lead}' in shell
    ui = read(JS / 'ui.js')
    assert '${header && html`<div class="pan-top">${header}</div>`}' in ui
    assert 'export function Dropdown({ which, glyph, label, value, options = [], items = null, onChange, big, disabled, title, className, header })' in ui


def test_roster_card_has_its_folds_and_preserves_every_field():
    card = read(TABS / 'roster-card.js')
    assert 'ro-selfold' in card and 'ro-common' in card
    assert card.index('ro-common') < card.index('class="ro-fold ro-biofold')
    assert 'ro-edit' in card and 'Close edit' in card and 'ro-kept' in card and 'Face' in card       # closed until Edit
    assert 'ro-fold ro-common-fold' not in card
    for needle in ('ro-fold', 'ro-rfold', 'ro-xfold', '<summary>', 'problems.gold || problems.silver', 'gold', 'silver'):
        assert needle in card, needle
    for key in ('first', 'last', 'number', 'position', 'hand', 'letter', 'birth', 'height', 'weight', 'type', 'role',
                'potential', 'overall', 'gold', 'silver'):
        assert key in card, key
    assert 'function ChooseRow(' in card and 'data-step=' in card
    assert 'ro-photo' not in card and 'NoPhoto' not in card
    assert 'ro-sum' not in card and 'ro-track' not in card
    assert 'ro-buttons' in card and 'ro-ovr' in card and 'ro-name' in card
    assert 'Move / trade...' in card and 'Release...' in card


def test_franchise_keeps_the_rail_table_and_its_own_controls():
    fr = read(TABS / 'roster-franchise.js')
    assert 'fr-page' in fr and 'fr-bar' in fr and 'fr-players' in fr
    assert 'find fr-findbox' in fr and 'k="TRIANGLE"' in fr
    assert 'fr-scope' not in fr and 'Segmented' not in fr
    assert 'fr-club-pick' in fr and 'franchise_pick_club' in fr
    assert 'franchise_export' in fr and 'exportCsv' in fr
    assert 'data-pad-group="franchise"' in fr and 'data-pad-group="franchise-table"' in fr
    assert 'Change contract...' in fr and 'Save as a copy...' in fr
    main = read(JS / 'main.js')
    assert "'rail-off'" in main
    look = read(LOOK)
    assert '.pane.teamstage.rail-off { grid-template-columns: minmax(0, 1fr); }' in look
    assert '.pane.teamstage.rail-off .rail { display: none; }' in look


def test_roster_styles_are_the_second_look():
    css = read(CSS)
    look = read(LOOK)
    assert re.search(r'\.tab-roster\s+\.ro-tab\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1\.35fr\)\s+minmax\(0,\s*1fr\)', css, re.S)
    assert 'gap: clamp(22px, 3vw, 48px);' in css
    assert '.tab-roster .ro-table .tbl-head' in css and 'background: var(--head);' in css
    assert '.tab-roster .ro-fold[open] > summary::after' in css and "'\\2212'" in css
    assert '.ro-fold > summary::before { content: none; }' in css
    assert 'font-size: 14px' in css
    assert re.search(r'\.tab-roster\s+\.ro-row\s*\{[^}]*grid-template-columns:\s*7\.2em', css, re.S)
    assert '.tab-roster .btn.small { font-size: 14px;' in css
    assert not re.search(r'outline:\s*\d', css) and 'backdrop-filter' not in css
    assert 'var(--teal)' not in css
    assert 'ro-modes' not in css and 'ro-photo' not in css and 'ro-sum' not in css
    assert '.sub { display: flex;' in look and '.sub button.on, .sub button.on:hover { background: #fff; color: var(--ink-dark);' in look
    assert '.sub-cap' in look
    assert '.pan-top { padding: 2px 0 4px;' in look
    assert '.savebar .sb-edits { background: rgba(0, 0, 0, .20);' in look
    assert '.savebar .btn.go { min-width: 6em; min-height: 32px; background: #fff; color: var(--ink-dark);' in look
    assert 'text-align: right' in css


def test_save_bar_save_is_marked_for_the_pad_square_button():
    bar = read(JS / 'savebar.js')
    assert 'data-pad-square' in bar
    assert 'class="btn primary go"' in bar
    assert 'Everything saved' in bar and 'not saved yet' in bar
    assert 'sb-ico' not in bar
