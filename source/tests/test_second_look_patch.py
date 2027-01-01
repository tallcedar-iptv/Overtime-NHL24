"""Patch: four cards with their Include tick, one warning line and Settings, a Save to row, one white button, what the
roster has now beside them, and the roster chosen from the page bar."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
JS = WEB / 'js' / 'tabs' / 'patch.js'
CARDS = WEB / 'js' / 'tabs' / 'patch-cards.js'
CSS = WEB / 'css' / 'tabs' / 'patch.css'


def test_patch_is_four_cards_and_one_button():
    js, cards, css = (p.read_text(encoding='utf-8') for p in (JS, CARDS, CSS))
    rules = (WEB / 'js' / 'update-rules.js').read_text(encoding='utf-8')
    assert "useRegisterBar('patch'" in js and 'glyph="R2"' in js and 'label="Roster"' in js
    assert 'glyph="L2"' not in js and 'Change in Settings' in js
    assert "useRegisterMore('patch', items)" in js
    assert 'class="columns gp"' in js
    assert 'data-pad-group="patch-main"' in js and 'data-pad-group="patch-side"' in js
    assert "call('patchall_run'" in js and "call('patchall_check'" in js and "call('patchall_undo'" in js
    assert "call('patchall_step'" in cards and '>Include<//>' in cards and 'label="Settings"' in cards
    assert 'Check first (nothing is saved)' in js
    assert "'Update all' : 'Update selected'" in rules
    assert 'BuildsCard' not in js and 'Game builds card' not in js and "useSlice('patch')" not in js
    assert re.search(r'\.tab-patch\s+\.gp-note\.warn[^{]*\{[^}]*border-left:\s*4px solid var\(--caution\)', css, re.S)
    assert re.search(r'\.tab-patch\s+\.gp-warn\s*\{[^}]*border-left:\s*4px solid var\(--caution\)', css, re.S)
    assert 'font-size: max(14px' in css and '.gp-rgroups' in css and '@media (max-width: 1100px)' in css
    assert not re.search(r'outline:\s*\d', css) and 'backdrop-filter' not in css
    assert 'var(--teal)' not in css and 'box-shadow: inset' not in css
