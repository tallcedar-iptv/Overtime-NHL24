"""Settings takes the second look: the group is chosen from the page bar's L2 dropdown, the page is one filled
section with a purple head and rows on thin white lines, and App colour picks one of the three themes."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'setup.js'
CSS = ROOT / 'overtime_roster' / 'web' / 'css' / 'tabs' / 'setup.css'


def test_settings_uses_the_second_look_frame_and_app_colour():
    js = JS.read_text(encoding='utf-8')
    css = CSS.read_text(encoding='utf-8')
    assert "useRegisterBar('setup'" in js
    assert 'glyph="L2"' in js and 'label="Group"' in js
    assert 'GROUPS.map((g) => ({ value: g.id, label: g.label }))' in js
    assert 'su-gtabs' not in js and 'page-title' not in js and 'role="tab"' not in js
    assert 'su-cols' in js and js.count('class="sec su-sec"') >= 2
    assert '<h2>Game and build</h2>' in js and '<h2>Utah and folders</h2>' in js
    assert '<h2>Picture and speed</h2>' in js and '<h2>Upscaling and texture</h2>' in js
    assert '<h2>App</h2>' in js and '<h2>Roster you work on</h2>' in js
    assert js.count('class="sec su-sec"') == js.count('<h2>')
    assert 'function PickRow(' in js and 'su-stepbox' in js and 'data-step=' in js
    assert 'class="su-stepbox"' in js and 'Segmented' not in js.split('function PictureGroup')[1].split('function PerformanceGroup')[0]
    assert 'Utah textures are not in yet.' in js and 'su-note caution' in js
    assert 'Controllers…' in js and 'Keyboard…' in js and 'su-buildbox' in js
    assert 'su-ghead' not in js
    assert 'APP_COLOUR_OPTIONS' in js and "value: 'purple'" in js and "value: 'blue'" in js and "value: 'teal'" in js
    assert 'readAppColour' in js and 'setAppColour(v)' in js and 'App colour' in js
    assert js.index('const pick = (id) => setGroup(id);') < js.index("useRegisterBar('setup'")
    assert re.search(r'\.su-cols\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1\.2fr\) minmax\(0, 1fr\)', css, re.S)
    assert re.search(r'\.su-rrow\s*\{[^}]*border-bottom:\s*1px solid var\(--line-2\)', css, re.S)
    assert re.search(r'\.su-rrow\s*\{[^}]*padding:\s*\.27em 14px', css, re.S)
    assert '.su-rows > .r { padding: .27em 14px;' in css
    assert re.search(r'\.su-row\.sel\s*\{[^}]*box-shadow:\s*inset 4px 0 var\(--white\)', css, re.S)
    assert re.search(r'\.su-rec\s*\{[^}]*background:\s*none;', css, re.S)
    assert re.search(r'\.su-rl\s*\{[^}]*flex:\s*0 0 7\.2em', css, re.S)
    assert re.search(r'\.su-rc\s*\{[^}]*margin-left:\s*auto', css, re.S)
    assert re.search(r'\.su-folders\[open\]\s*>\s*summary\s*\{[^}]*background:\s*rgba\(0, 0, 0, \.20\)', css, re.S)
    assert '@media (max-width: 1100px)' in css and 'grid-template-columns: minmax(0, 1fr)' in css
    assert '.su-buildbox select.su-buildpick' in css and 'appearance: none' in css
    assert 'font-size: max(14px, .86em)' in css
    assert 'font-size: max(14px, .88em)' in css
    assert '.su-utah .su-rrow { padding-left: 0; padding-right: 0;' in css
    assert '.su-wrap .btn.su-padbtn' in css and 'background: rgba(0, 0, 0, .20)' in css
    assert not re.search(r'outline:\s*\d', css) and 'backdrop-filter' not in css
    assert 'var(--teal)' not in css
