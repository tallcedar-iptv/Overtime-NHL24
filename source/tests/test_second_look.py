"""The second look's foundation: Alexander's fonts, original brand art, icon/splash and theme contrast."""
import hashlib
import re
import struct
import subprocess
import sys
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
FONTS = WEB / 'fonts'
BRAND = WEB / 'brand'
TOKENS = (WEB / 'css' / 'tokens.css').read_text(encoding='utf-8')
INDEX = (WEB / 'index.html').read_text(encoding='utf-8')
NOTICE = (ROOT / 'NOTICE.md').read_text(encoding='utf-8')
LICENSES = (ROOT / 'LICENSES' / 'README.md').read_text(encoding='utf-8')


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_fonts_are_barlow_condensed_and_archivo_with_their_licences():
    for name in ('barlow-condensed-latin-600-normal.woff2', 'barlow-condensed-latin-700-normal.woff2',
                 'barlow-condensed-latin-800-normal.woff2', 'barlow-condensed-latin-ext-600-normal.woff2',
                 'barlow-condensed-latin-ext-700-normal.woff2', 'barlow-condensed-latin-ext-800-normal.woff2',
                 'archivo-latin-wdth-normal.woff2', 'archivo-latin-ext-wdth-normal.woff2',
                 'archivo-LICENSE.txt', 'barlow-condensed-LICENSE.txt'):
        assert (FONTS / name).is_file() and (FONTS / name).stat().st_size > 1000, name
    assert not list(FONTS.glob('titillium*')) and not (FONTS / 'OFL.txt').exists()
    assert "font-family: 'Barlow Condensed'" in TOKENS and "font-family: 'Archivo'" in TOKENS
    assert 'font-weight: 100 900' in TOKENS and 'font-stretch: 62% 125%' in TOKENS
    assert 'Titillium' not in TOKENS and 'Titillium' not in INDEX
    assert 'barlow-condensed-latin-800-normal.woff2' in INDEX
    assert 'archivo-latin-wdth-normal.woff2' in INDEX
    assert 'Barlow Condensed' in NOTICE and 'Archivo' in NOTICE and 'Titillium' not in NOTICE
    assert 'Barlow Condensed' in LICENSES and 'Archivo' in LICENSES and 'Titillium' not in LICENSES


def test_brand_art_is_alexanders_original_bytes():
    assert _sha(BRAND / 'puck.png') == 'c3971e5ffbaae9e99fa5cfa683fcb1486b2e7fb4e93662482ab41838150dc93e'
    # Same visible pixels as material/brand/original-wide-no-terminal.png: RGB under fully transparent pixels is
    # zeroed so the PNG stays under the repository's 600 KB per-file limit (669,859 -> 281,459 bytes).
    assert _sha(BRAND / 'tallcedar-wide.png') == '3c63030385beeb8b509ac4de480b7a925916828e4a8e841a32c5816407822bb9'
    assert not (ROOT / 'packaging' / 'icon' / 'overtime.ico').exists()
    icon = (ROOT / 'packaging' / 'make_icon.py').read_text(encoding='utf-8')
    assert 'web' in icon and 'brand' in icon and 'puck.png' in icon
    splash = (ROOT / 'packaging' / 'make_splash.py').read_text(encoding='utf-8')
    assert 'archivo-latin-wdth-normal.woff2' in splash and 'ImageFont' in splash
    assert 'FONT = {' not in splash


def _ico_sizes(path):
    data = path.read_bytes()
    assert data[:4] == b'\x00\x00\x01\x00'
    count = struct.unpack_from('<H', data, 4)[0]
    sizes = set()
    for i in range(count):
        w, h = data[6 + i * 16], data[6 + i * 16 + 1]
        sizes.add((w or 256, h or 256))
    return sizes


def test_app_icon_has_new_puck_frames():
    ico = ROOT / 'overtime_roster' / 'assets' / 'app.ico'
    assert _ico_sizes(ico) == {(s, s) for s in (16, 24, 32, 48, 64, 128, 256)}
    assert ico.stat().st_size > 10000
    # the old puck-clock master is gone
    assert not (ROOT / 'packaging' / 'icon' / 'overtime.ico').exists()


def test_splash_is_new_original_art_at_the_boot_size(tmp_path):
    made = tmp_path / 'splash.png'
    built = ROOT / '.venv-build' / 'Scripts' / 'python.exe'       # the build's own Python has Pillow, this one may not
    python = next((p for p in (sys.executable, str(built)) if pathlib.Path(p).is_file()
                   and subprocess.run([p, '-c', 'import PIL'], capture_output=True).returncode == 0), None)
    if python is None:
        pytest.skip('no Python with Pillow here')
    subprocess.run([python, 'packaging/make_splash.py', str(made)], cwd=ROOT, check=True)
    data = made.read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    w, h = struct.unpack('>II', data[16:24])
    assert (w, h) == (440, 160)
    src = (ROOT / 'packaging' / 'make_splash.py').read_text(encoding='utf-8')
    assert 'make_icon.render' in src and 'archivo-latin-wdth-normal.woff2' in src
    assert "'O': ('01110'" not in src


def _hex(value):
    return value.lstrip('#').upper()


def _lum(value):
    r, g, b = (int(_hex(value)[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def f(c):
        return c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)


def _ratio(a, b):
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + .05) / (y + .05)


def test_theme_tokens_and_white_text_contrast():
    for name, values in {
        'purple': ('#6A2FA3', '#43237F', '#2A2466', '#7A45BD', '#1F1548'),
        'blue': ('#2F55A8', '#213D85', '#1B2B63', '#4467C4', '#111F4A'),
        'teal': ('#14707A', '#13505F', '#143A4D', '#1A7480', '#0A2A36'),
    }.items():
        for value in values:
            assert value in TOKENS, f'{name}: {value}'
            assert _ratio('#FFFFFF', value) >= 4.5, f'white on {value} in {name}'
    assert 'body[data-c="0"]' in TOKENS and 'body[data-c="1"]' in TOKENS and 'body[data-c="2"]' in TOKENS
    assert 'linear-gradient(115deg' in TOKENS and '#1FE3DF' in TOKENS and '#02191C' in TOKENS
    assert _ratio('#FFFFFF', '#1FE3DF') < 4.5 and _ratio('#02191C', '#1FE3DF') >= 4.5
    assert _ratio('#1B1A30', '#FFFFFF') >= 4.5
    assert '--g1' in TOKENS and '--head' in TOKENS and '--deep' in TOKENS and '--line' in TOKENS
    assert '--font' in TOKENS and "'Barlow Condensed'" in TOKENS and "'Archivo'" in TOKENS
    assert '--teal' in TOKENS or '--accent' in TOKENS
