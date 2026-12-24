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


def test_only_the_dialog_dim_blurs():
    # The window draws without the GPU (window/main.py --disable-gpu). 1.03's first look blurred every card over the
    # moving sheen: a whole CPU core busy at idle and scrolling at about 21 fps (2026-12-11). Only the dim behind a
    # dialog may blur; it shows for a moment and nothing scrolls under it.
    bad = ['%s: %s' % (p.relative_to(WEB), sel) for p in sorted(WEB.rglob('*.css'))
           for sel in blurred_rules(p.read_text(encoding='utf-8')) if sel != '.modal-back']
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


def test_backdrop_stands_still_without_the_graphics_card():
    shell = (WEB_JS / 'shell.js').read_text(encoding='utf-8')
    assert "(running || away || !(meta && meta.gpu)) && 'bg-still'" in shell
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
