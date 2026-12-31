"""Patch takes the second look: what to patch and the roster are chosen from the page bar, the page is two filled
columns with purple heads, parts and changes are plain rows, and the Update button stays the one white main action."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'patch.js'
CSS = ROOT / 'overtime_roster' / 'web' / 'css' / 'tabs' / 'patch.css'


def test_patch_uses_the_second_look_frame_and_page_bar():
    js = JS.read_text(encoding='utf-8')
    css = CSS.read_text(encoding='utf-8')
    assert 'useRegisterBar' in js and "useRegisterBar('patch'" in js
    assert 'glyph="L2"' in js and 'label="What to patch"' in js
    assert 'glyph="R2"' in js and 'label="Roster"' in js
    assert 'Change in Settings' in js and "rosterupdate_mode" in js
    assert '<h1 class="page-title">Patch</h1>' not in js
    assert 'gp-mode' not in js and 'gp-mode' not in css
    assert 'class="columns gp"' in js
    assert 'data-pad-group="patch-main"' in js and 'data-pad-group="patch-side"' in js
    assert 'function Parts(' in js and 'class="gp-group-rows"' in js
    assert 'class="gp-choose-toggle"' in js and 'class="gp-choose-body"' in js
    assert 'class="gp-changes"' in js and 'className="gp-ages"' in js
    assert "useRegisterMore('patch', items)" in js
    assert re.search(r'\.tab-patch\s+\.columns\.gp\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1\.2fr\)\s+minmax\(0,\s*1fr\)', css, re.S)
    assert re.search(r'\.tab-patch\s+\.gp-layer\s*\{[^}]*border-bottom:\s*1px solid var\(--line-2\)', css, re.S)
    assert re.search(r'\.tab-patch\s+\.gp-note\.warn[^{]*\{[^}]*border-left:\s*4px solid var\(--caution\)', css, re.S)
    assert 'font-size: max(14px' in css
    assert '.gp-rgroups' in css
    assert '@media (max-width: 1100px)' in css and 'grid-template-columns: minmax(0, 1fr);' not in css
    assert 'gp-sw-word' in js and 'pan-sw-state' in (ROOT / 'overtime_roster' / 'web' / 'js' / 'ui.js').read_text(encoding='utf-8')
    assert not re.search(r'outline:\s*\d', css) and 'backdrop-filter' not in css
    assert 'var(--teal)' not in css
    assert 'box-shadow: inset' not in css
