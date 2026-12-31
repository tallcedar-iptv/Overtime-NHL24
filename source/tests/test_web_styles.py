"""The app's web code gives React `style` objects, never strings.

htm/React refuses a string `style` (React error #62) and the whole tab stops: one bad progress bar took a whole tab
down in Overtime 0.60.2 (`style=${`width:...`}`).
"""
import pathlib
import re

WEB_JS = pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js'
STRING_STYLE = re.compile(r'style=\$\{\s*[`\'"]|style="')


def test_no_string_style_props():
    bad = ['%s:%d: %s' % (p.relative_to(WEB_JS), n, line.strip()[:100])
           for p in sorted(WEB_JS.rglob('*.js'))
           for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1) if STRING_STYLE.search(line)]
    assert not bad, 'string style props (use style=${{ ... }}):\n' + '\n'.join(bad)


WEB = WEB_JS.parent
BLUR = re.compile(r'(?<![\w-])(?:-webkit-)?backdrop-filter\s*:(?!\s*none\b)')


def blurred_rules(text):
    """Selectors of the rules in one CSS text that set a backdrop-filter (comments dropped)."""
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    return [m.group(1).strip() for m in re.finditer(r'([^{}]+)\{([^{}]*)\}', text) if BLUR.search(m.group(2))]


def test_no_blur_anywhere():
    # The window draws without the GPU (window/main.py --disable-gpu). The second look has no blur at all, not even
    # behind a dialog: the dim is a flat dark veil.
    bad = ['%s: %s' % (p.relative_to(WEB), sel) for p in sorted(WEB.rglob('*.css'))
           for sel in blurred_rules(p.read_text(encoding='utf-8'))]
    assert not bad, 'backdrop-filter outside the dialog dim:\n' + '\n'.join(bad)


def test_index_links_every_tab_stylesheet():
    from overtime_roster.window import main as app_main
    index = (WEB / 'index.html').read_text(encoding='utf-8')
    linked = set(re.findall(r'<link rel="stylesheet" href="([^"]+)">', index))
    for tab in app_main.TABS:
        rel = f'css/tabs/{tab}.css'
        assert rel in linked, rel
        assert (WEB / rel).is_file(), rel
    missing = sorted(rel for rel in linked if not (WEB / rel).is_file())
    assert not missing, f'index.html links missing stylesheets: {missing}'


def test_blur_finder_sees_a_blurred_card():
    assert blurred_rules('.a { color: red; }\n/* .x { backdrop-filter: blur(2px); } */\n'
                         '.card { -webkit-backdrop-filter: blur(1px); backdrop-filter: blur(18px) saturate(1.25); }\n'
                         '.b { backdrop-filter: none; }\n.c { -webkit-backdrop-filter: blur(3px); }') == ['.card', '.c']


def test_backdrop_is_one_calm_gradient():
    # The second look draws no moving background: the ground is one CSS gradient on body, the backdrop node is empty,
    # and no CSS animation or transition moves a background position.
    shell = (WEB_JS / 'shell.js').read_text(encoding='utf-8')
    assert 'class="backdrop"' in shell and 'dots' not in shell and 'streaks' not in shell
    tokens = (WEB / 'css' / 'tokens.css').read_text(encoding='utf-8')
    assert 'linear-gradient(115deg, var(--g1) 0, var(--g2) 45%, var(--g3) 100%) fixed' in tokens
    for name in ['tokens.css', 'look.css']:
        text = re.sub(r'/\*.*?\*/', '', (WEB / 'css' / name).read_text(encoding='utf-8'), flags=re.S)
        assert 'background-position' not in text, name
        assert '@keyframes' not in text, name
    from overtime_roster.window import main as window_main
    import os
    old = os.environ.pop('OT24_GPU', None)
    try:
        assert window_main.meta()['gpu'] is False
        os.environ['OT24_GPU'] = '1'
        assert window_main.meta()['gpu'] is True
    finally:
        os.environ.pop('OT24_GPU', None)
        if old is not None:
            os.environ['OT24_GPU'] = old


def test_the_scorebug_teams_have_a_row_each():
    """The jersey page's colour grid has the same class: without its own rule the scorebug's colour fields lie over the next team."""
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / 'overtime_roster/web/css/tabs/suite.css').read_text(encoding='utf-8')
    grid = css.index('.tab-suite .cm-colours { display: grid;')
    assert css.index('.tab-suite .cm-side .cm-colours { grid-template-columns: minmax(0, 1fr); }') > grid
