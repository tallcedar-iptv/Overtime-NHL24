"""Center Ice engine, fetch helper, reversible apply/undo/readback and page tests (synthetic only, no real network)."""
import math
import hashlib
import os
import pathlib
import struct
import time
import urllib.error

import pytest

import fake_gen4b
from overtime_roster.app import (centerice_net, paths, procs, suite_bc, suite_centerice, suite_common,
                                 suite_ctl, suite_engine, suite_gen4b, suite_image, suite_texture,
                                 suite_update)
from overtime_roster.app.suite_common import SuiteError

G1 = '11111111-2222-3333-4444-555555555555'
G2 = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
SLOT_NAME_22 = 'content/worlds/rink/textures/centerlogo/ice_centerlogo_22_color'


# --- helpers ----------------------------------------------------------------------------------------------------------
def _ring_rgba(w=32, h=32, radius=None, thickness=3, colour=(20, 60, 220)):
    if radius is None:
        radius = 382.5 * w / 1024.0
    rgba = bytearray(w * h * 4)
    cx = 511.5 * w / 1024.0
    cy = 511.5 * h / 1024.0
    for y in range(h):
        for x in range(w):
            d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if radius - thickness <= d <= radius + thickness:
                o = (y * w + x) * 4
                rgba[o:o + 4] = bytes((colour[0], colour[1], colour[2], 255))
    return bytes(rgba)


def _rink_rgba(w=64, h=64):
    rgba = bytearray(w * h * 4)
    cx = cy = w / 2.0
    r = w * 0.28
    for y in range(h):
        for x in range(w):
            o = (y * w + x) * 4
            d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if r - 2.5 <= d <= r + 2.5:
                rgba[o:o + 4] = bytes((20, 60, 220, 255))
            elif d < r - 2.5:
                rgba[o:o + 4] = bytes((210, 40, 40, 255))
            else:
                rgba[o:o + 4] = bytes((236, 241, 246, 255))
    return bytes(rgba)


def _mips_bc7(rgba, w, h, mips):
    parts = []
    cur, mw, mh = rgba, w, h
    for i in range(mips):
        parts.append(suite_bc.encode_image('bc7', cur, mw, mh))
        if i + 1 < mips:
            cur, mw, mh = suite_image.halve(cur, mw, mh)
    return b''.join(parts)


def _spec(name, rgba, w=32, h=32, mips=2, fmt=67, guid=G1):
    res = fake_gen4b.texture_res(w=w, h=h, slices=1, mips=mips, fmt_byte=fmt, block_bytes=16,
                                 chunk_guid=guid)
    chunk = _mips_bc7(rgba, w, h, mips)
    res_stored = fake_gen4b.stored_blocks(res)
    chunk_stored = fake_gen4b.stored_blocks(chunk)
    return {'name': name, 'res_bytes': res, 'res_stored': res_stored, 'chunk_guid': guid,
            'chunk_raw': chunk, 'chunk_stored': chunk_stored, 'w': w, 'h': h, 'mips': mips}


def _centerice_root(tmp_path, specs, *, name='root', update=True, patch_layer=True):
    root = tmp_path / name
    root.mkdir(parents=True, exist_ok=True)
    res_items = [{'name': s['name'], 'original_size': len(s['res_bytes']), 'type': 5} for s in specs]
    chunk_items = [{'guid': s['chunk_guid'], 'logical_offset': 0, 'logical_size': len(s['chunk_raw'])}
                   for s in specs]
    manifest = fake_gen4b.manifest_bytes(ebx=[], res=res_items, chunks=chunk_items)
    cas = bytearray()
    entries = []
    man_off = len(cas)
    cas.extend(manifest)
    entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': man_off, 'size': len(manifest)})
    for s in specs:
        off = len(cas)
        cas.extend(s['res_stored'])
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(s['res_stored'])})
    for s in specs:
        off = len(cas)
        cas.extend(s['chunk_stored'])
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(s['chunk_stored'])})
    toc = fake_gen4b.toc_bytes(bundles=[{'entries': entries}])
    root_out = fake_gen4b.build_root(root, update=update, patch_layer=patch_layer,
                                     data_toc=toc, data_cas=bytes(cas))
    _make_build_root(root_out)
    index = suite_gen4b.build_index(str(root_out))
    return str(root_out), index


def _make_build_root(root):
    root = pathlib.Path(root)
    (root / 'nhl24.exe').write_bytes(b'MZ')
    (root / 'bbport_dlss.dll').write_bytes(b'MZ')
    (root / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933').mkdir(parents=True, exist_ok=True)
    (root / 'user' / 'texture_override').mkdir(parents=True, exist_ok=True)
    (root / 'user' / 'texture_override' / 'placeholder.dds').write_bytes(b'dds')


def _ok_facts(root):
    return {'root': str(root), 'shape_ok': True, 'title': 'CUSA37933', 'region': 'us',
            'version': '01.00', 'update': '01.60', 'product_code': 'CUSA37933',
            'game_region': 'us', 'has_update': True, 'patch_layer': True}


def _tx_kw():
    return dict(facts_fn=_ok_facts, processes=lambda: [], program_path=lambda pid: '')


def _tree_hashes(root):
    out = {}
    root = str(root)
    for top, _dirs, names in os.walk(root):
        for name in names:
            p = os.path.join(top, name)
            rel = os.path.relpath(p, root).replace('\\', '/')
            out[rel] = hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
    return out


def _jpeg_bytes(y=200, cb=100, cr=200, w=8, h=8):
    """Build a tiny baseline 4:4:4 JPEG (one 8x8 block) with the given YCbCr values."""
    def seg(marker, payload):
        return b'\xff' + bytes([marker]) + struct.pack('>H', len(payload) + 2) + payload
    dqt = bytes([0]) + bytes([1] * 64)
    dc_counts = bytes([0, 0, 0, 12] + [0] * 12)
    dht_dc = bytes([0x00]) + dc_counts + bytes(range(12))
    dht_ac = bytes([0x10]) + bytes([1] + [0] * 15) + bytes([0x00])
    sof = struct.pack('>BHHB', 8, h, w, 3) + bytes([1, 0x11, 0, 2, 0x11, 0, 3, 0x11, 0])
    sos = bytes([3, 1, 0x00, 2, 0x00, 3, 0x00, 0, 63, 0])
    bits = ''
    for value in (y, cb, cr):
        coef = int(round((value - 128) * 8.0))
        if coef == 0:
            size = 0
            extra = ''
        else:
            size = abs(coef).bit_length()
            raw = coef if coef > 0 else (1 << size) - 1 + coef
            extra = format(raw, f'0{size}b')
        bits += format(size, '04b') + extra + '0'  # DC code (4 bits, symbol=size), extra, AC EOB
    # pad with 1 bits to the byte boundary
    while len(bits) % 8:
        bits += '1'
    scan = bytearray()
    for i in range(0, len(bits), 8):
        b = int(bits[i:i + 8], 2)
        scan.append(b)
        if b == 0xFF:
            scan.append(0)
    return (b'\xff\xd8' + seg(0xDB, dqt) + seg(0xC4, dht_dc) + seg(0xC4, dht_ac)
            + seg(0xC0, sof) + seg(0xDA, sos) + bytes(scan) + b'\xff\xd9')


# --- fetch helper -----------------------------------------------------------------------------------------------------
def test_host_allowlist_and_strict_validation():
    assert centerice_net.validate_url('https://thefaceoff.net/center-ice/abc')
    assert centerice_net.validate_url('https://www.thefaceoff.net/x')
    assert centerice_net.validate_url('https://static.wixstatic.com/media/abc.jpg', image=True)
    assert centerice_net.validate_url('https://wixstatic.com/media/abc.jpg', image=True)
    for bad in ('https://evilthefaceoff.net/x', 'https://thefaceoff.net.evil.com/x',
                'https://thefaceoff.net@evil.com/x', 'https://static.wixstatic.com.evil.com/x',
                'ftp://thefaceoff.net/x', 'https://127.0.0.1/x', '', 'not a link'):
        with pytest.raises(SuiteError) as err:
            centerice_net.validate_url(bad, any_allowed=True)
        assert err.value.code in ('fetch_host', 'fetch_link')
    # A page-host link is not an image download, and unknown hosts are refused.
    with pytest.raises(SuiteError):
        centerice_net.validate_url('https://static.wixstatic.com/media/a.jpg', image=False)
    with pytest.raises(SuiteError) as err:
        centerice_net.validate_url('https://example.com/a.jpg', image=True)
    assert err.value.code == 'fetch_host'


def test_parse_page_image_og_meta_and_static_fallback():
    html_meta = '''<html><head><meta content="https://static.wixstatic.com/media/abc~mv2.jpg/v1/fill/w_600"
        property="og:image"></head></html>'''
    url = centerice_net.parse_page_image(html_meta, 'https://thefaceoff.net/center-ice/x')
    assert url == 'https://static.wixstatic.com/media/abc~mv2.jpg/v1/fill/w_600'
    assert centerice_net.strip_resize_suffix(url) == 'https://static.wixstatic.com/media/abc~mv2.jpg'
    html_fallback = "<img src='https://static.wixstatic.com/media/def~mv2.png'>"
    assert centerice_net.parse_page_image(html_fallback, 'https://thefaceoff.net/x').endswith('def~mv2.png')
    with pytest.raises(SuiteError) as err:
        centerice_net.parse_page_image('<html>nothing</html>', 'https://thefaceoff.net/x')
    assert str(err.value) == centerice_net.MSG_NO_PICTURE and err.value.code == 'fetch_image'


def test_fetch_path_cache_credit_and_rate_limit(tmp_path, monkeypatch):
    centerice_net.reset_rate_limit()
    calls = []
    png = suite_image.write_png(2, 2, bytes((1, 2, 3, 255)) * 4)
    page = b'<meta property="og:image" content="https://static.wixstatic.com/media/abc~mv2.png/v1/fill/w_80">'
    times = iter([100.0, 101.0, 102.0, 103.0, 104.0, 105.0])
    sleeps = []
    monkeypatch.setattr(centerice_net, '_now', lambda: next(times))
    monkeypatch.setattr(centerice_net, '_sleep', lambda seconds: sleeps.append(seconds))

    def fake_get(url, max_bytes):
        calls.append(url)
        return page if url.startswith('https://thefaceoff.net/') else png
    monkeypatch.setattr(centerice_net, '_http_get', fake_get)
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app'))
    assert centerice_net.cache_dir() == str(tmp_path / 'app' / 'faceoff')
    link = 'https://thefaceoff.net/center-ice/abc'
    out = centerice_net.fetch_link(link)
    assert out['cached'] is False and out['url'] == 'https://static.wixstatic.com/media/abc~mv2.png'
    assert out['credit'] == centerice_net.CREDIT and out['data'] == png
    assert calls == [link, 'https://static.wixstatic.com/media/abc~mv2.png']
    # _http_get was mocked here, so no clock wait happened in this helper.
    assert sleeps == []
    cached_path = pathlib.Path(out['path'])
    assert cached_path.parent == tmp_path / 'app' / 'faceoff'
    assert cached_path.read_bytes() == png
    credit = (cached_path.parent / (cached_path.name + '.source.txt')).read_text(encoding='utf-8')
    assert link in credit and out['url'] in credit and centerice_net.CREDIT in credit
    # A direct image link already cached does not download again (only the credit is rewritten).
    centerice_net.reset_rate_limit()
    calls.clear()
    sleeps.clear()
    direct = 'https://static.wixstatic.com/media/abc~mv2.png'
    out2 = centerice_net.fetch_link(direct)
    assert calls == [] and out2['cached'] is True and out2['data'] == png
    # Reject an og:image on a host that is not allow-listed.
    centerice_net.reset_rate_limit()
    monkeypatch.setattr(centerice_net, '_http_get', lambda url, max_bytes: b'<meta property="og:image" content="https://evil.example/x.jpg">')
    with pytest.raises(SuiteError) as err:
        centerice_net.fetch_link('https://thefaceoff.net/center-ice/bad')
    assert err.value.code == 'fetch_image'


def test_fetch_offline_error_and_rate_limit_state(monkeypatch):
    centerice_net.reset_rate_limit()

    class Boom:
        def open(self, req, timeout=None):
            raise urllib.error.URLError(OSError(11001, 'getaddrinfo failed'))
    old = centerice_net.urllib.request.build_opener
    centerice_net.urllib.request.build_opener = lambda *a, **k: Boom()
    try:
        with pytest.raises(SuiteError) as err:
            centerice_net._http_get('https://thefaceoff.net/x', 1024)
        assert err.value.code == 'fetch_offline' and str(err.value) == centerice_net.MSG_OFFLINE
    finally:
        centerice_net.urllib.request.build_opener = old
        centerice_net.reset_rate_limit()

    # Two real _http_get calls are spaced 10 seconds apart (mocked clock/opener, no network).
    class Response:
        def __init__(self):
            self.sent = False
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def geturl(self):
            return 'https://thefaceoff.net/x'
        def read(self, n):
            if self.sent:
                return b''
            self.sent = True
            return b'ok'
    class Opener:
        def open(self, req, timeout=None):
            return Response()
    clock = [100.0]
    sleeps = []
    monkeypatch.setattr(centerice_net, '_now', lambda: clock[0])
    monkeypatch.setattr(centerice_net, '_sleep', lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(centerice_net.urllib.request, 'build_opener', lambda *a, **k: Opener())
    centerice_net.reset_rate_limit()
    assert centerice_net._http_get('https://thefaceoff.net/x', 1024) == b'ok'
    assert sleeps == []
    clock[0] = 101.0
    assert centerice_net._http_get('https://thefaceoff.net/x', 1024) == b'ok'
    assert sleeps == [9.0]
    centerice_net.reset_rate_limit()
    # Redirect handler refuses a host outside the allow-list.
    class Req:
        full_url = 'https://thefaceoff.net/x'
    with pytest.raises(SuiteError):
        centerice_net._AllowedRedirect().redirect_request(Req(), None, 302, 'Found', {}, 'https://evil.example/x')
    # Empty link is refused before any request.
    with pytest.raises(SuiteError) as err2:
        centerice_net.fetch_link('   ')
    assert err2.value.code == 'fetch_link'


# --- image and template engine ----------------------------------------------------------------------------------------
def test_jpeg_decoder_baseline_and_refusals(tmp_path):
    data = _jpeg_bytes(200, 100, 200)
    img = suite_image.read_image_any(data)
    assert (img['w'], img['h']) == (8, 8)
    r, g, b, a = img['rgba'][0:4]
    assert a == 255 and abs(r - 255) <= 6 and abs(g - 158) <= 8 and abs(b - 150) <= 8
    jpg = tmp_path / 'rink.jpg'
    jpg.write_bytes(data)
    assert suite_image.read_image_any(str(jpg))['w'] == 8
    # Texture replacement still refuses JPEG with its pinned message.
    with pytest.raises(SuiteError) as err:
        suite_image.read_image(str(jpg))
    assert 'Overtime cannot read JPG pictures yet.' in str(err.value)
    # Progressive JPEG is refused with a plain message.
    prog = bytearray(data)
    at = prog.find(b'\xff\xc0')
    prog[at + 1] = 0xc2
    with pytest.raises(SuiteError) as err2:
        suite_image.read_image_any(bytes(prog))
    assert 'progressive' in str(err2.value).lower()


def test_slots_labels_redline_and_template_validation():
    slots = suite_centerice.slot_list()
    assert len(slots) == 34 and slots[22]['slot'] == 22 and 'Utah' in slots[22]['name']
    assert slots[22]['nhl27'] == 30 and slots[32]['name'] == 'Vegas Golden Knights'
    assert slots[33]['name'] == 'Seattle Kraken'
    assert 'All-Star' in slots[30]['name'] and 'All-Star' in slots[31]['name']
    assert suite_centerice.slot_name(22) == SLOT_NAME_22
    assert suite_centerice.nhl27_slot(22) == 30 and suite_centerice.nhl27_slot(32) == 32
    with pytest.raises(SuiteError) as err:
        suite_centerice.normalize_slot(34)
    assert err.value.code == 'slot'
    # Cut the red-line columns inclusive.
    w, h = 64, 2
    rgba = bytes((255, 255, 255, 255)) * (w * h)
    cut = suite_centerice.cut_red_line(rgba, w, h)
    x0, x1 = suite_centerice.stock_cut_columns(w)
    assert x0 == round(494 * w / 1024) and x1 == round(529 * w / 1024)
    for y in range(h):
        for x in range(w):
            o = (y * w + x) * 4
            if x0 <= x <= x1:
                assert cut[o:o + 4] == b'\x00\x00\x00\x00'
            else:
                assert cut[o:o + 4] == b'\xff\xff\xff\xff'
    # Valid decal with blue circle at the template position passes.
    w = h = 128
    ring = bytearray(_ring_rgba(w, h, radius=382.5 * w / 1024, thickness=2))
    ring = suite_centerice.cut_red_line(bytes(ring), w, h)
    report = suite_centerice.validate_template(ring, w, h)
    assert report['ok'] is True and report['circle_checked'] is True
    assert 'template check passed' in report['summary'] and 'red-line gap clear' in report['summary']
    # No blue circle: skipped, not failed.
    plain = bytes((10, 10, 10, 0)) * (32 * 32)
    no_blue = suite_centerice.validate_template(plain, 32, 32)
    assert no_blue['ok'] is True and no_blue['circle_checked'] is False
    assert "no blue circle in this team's art" in no_blue['summary']
    # Covered red line fails.
    covered = suite_centerice.on_ice(ring, w, h)
    bad = suite_centerice.validate_template(covered, w, h)
    assert not bad['ok'] and any('Red line covered' in s for s in bad['issues'])
    # Verification cell is opaque and keeps the guides.
    cell = suite_centerice.verification_cell(ring, w, h)
    assert len(cell) == w * h * 4 and cell[3] == 255


def test_blue_logo_and_lettering_do_not_pull_the_circle():
    w = h = 300
    px = bytearray(bytes((245, 248, 250, 255)) * (w * h))

    def paint(x, y):
        px[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes((60, 100, 220))
    for y in range(h):
        for x in range(w):
            far = ((x - 150) ** 2 + (y - 148) ** 2) ** 0.5
            if abs(far - 110) < 1.5 or (150 < x < 225 and 110 < y < 190) or (264 < x < 292 and 90 < y < 170):
                paint(x, y)             # the ring, a blue logo on one side, blue lettering outside the ring
    got = suite_centerice.find_circle(bytes(px), w, h)
    assert abs(got.x - 150) < 0.5 and abs(got.y - 148) < 0.5 and abs(got.r - 110) < 1


def test_a_whole_blue_ring_in_the_crest_is_not_the_face_off_circle():
    w = h = 400
    px = bytearray(bytes((245, 248, 250, 255)) * (w * h))
    for y in range(h):
        for x in range(w):
            far = ((x - 200) ** 2 + (y - 200) ** 2) ** 0.5
            if (abs(far - 148) < 1.5 and not 192 < x < 208) or abs(far - 105) < 1.5:    # the red line cuts the outer one
                px[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes((60, 100, 220))
    got = suite_centerice.find_circle(bytes(px), w, h)
    assert abs(got.r - 148) < 1 and abs(got.x - 200) < 0.5


def test_a_stock_slot_without_a_blue_ring_takes_the_shared_place():
    got = suite_centerice.stock_circle(bytes((200, 30, 30, 255)) * (256 * 256), 256, 256)
    ref = suite_centerice.reference_circle(256, 256)
    assert (got.x, got.y) == (ref.x, ref.y) and abs(got.r - ref.r) < 1


def test_read_stock_bc7_requirement_and_preview(tmp_path):
    rgba = _ring_rgba(32, 32)
    good = _spec(SLOT_NAME_22, rgba, guid=G1)
    other_name = 'content/worlds/rink/textures/centerlogo/ice_centerlogo_23_color'
    wrong_fmt = _spec(other_name, rgba, fmt=66, guid=G2)
    root, index = _centerice_root(tmp_path, [good, wrong_fmt])
    stock = suite_centerice.read_stock(root, index, 22)
    assert stock['slot'] == 22 and stock['fmt'] == 'bc7' and stock['mips'] == 2
    assert stock['image']['w'] == 32 and len(stock['image']['rgba']) == 32 * 32 * 4
    preview = suite_centerice.preview_data(stock['image'])
    assert preview['url'].startswith('data:image/png;base64,') and preview['w'] <= 512
    with pytest.raises(SuiteError) as err:
        suite_centerice.read_stock(root, index, 23)
    assert str(err.value) == suite_centerice.MSG_NOT_BC7 and err.value.code == 'not_bc7'
    with pytest.raises(SuiteError) as err2:
        suite_centerice.read_stock(root, index, 10)
    assert 'No center-ice slot 10' in str(err2.value) and err2.value.code == 'slot_missing'
    header = suite_centerice.stock_header(root, index, 22)
    assert header['w'] == 32 and header['mips'] == 2


def test_convert_decal_rink_and_from_file(tmp_path, monkeypatch):
    stock_rgba = _ring_rgba(32, 32)
    stock_img = {'w': 32, 'h': 32, 'rgba': stock_rgba}
    # Transparent decal: resized and red-line cut, no rink relayout.
    dec = bytearray(16 * 16 * 4)
    for i in range(16 * 16):
        dec[i * 4:i * 4 + 4] = bytes((200, 30, 30, 120))
    decal = {'w': 16, 'h': 16, 'rgba': bytes(dec)}
    conv = suite_centerice.convert_file(decal, stock_img)
    assert conv['kind'] == 'decal' and conv['mode_text'] == 'transparent decal, used as it is'
    assert conv['image']['w'] == 32 and conv['image']['h'] == 32
    x0, x1 = suite_centerice.stock_cut_columns(32)
    for y in range(32):
        for x in range(x0, x1 + 1):
            o = (y * 32 + x) * 4
            assert conv['image']['rgba'][o:o + 4] == b'\x00\x00\x00\x00'
    assert conv['template']['ok'] is True
    # Rink picture: blue circle found, ice keyed out and relaid into the slot.
    rink = {'w': 64, 'h': 64, 'rgba': _rink_rgba(64, 64)}
    conv2 = suite_centerice.convert_file(rink, stock_img)
    assert conv2['kind'] == 'rink' and 'ice keyed out' in conv2['mode_text']
    assert conv2['image']['w'] == 32
    assert any(conv2['image']['rgba'][o + 3] > 0 for o in range(0, len(conv2['image']['rgba']), 4))
    # Fetched pictures always take the rink path.
    conv3 = suite_centerice.convert_fetch(rink, {'image': stock_img})
    assert conv3['kind'] == 'rink' and 'ice keyed out' in conv3['mode_text']
    # find_circle refuses an image without blue ink.
    with pytest.raises(SuiteError) as err:
        suite_centerice.find_circle(bytes((200, 200, 200, 255)) * (16 * 16), 16, 16)
    assert str(err.value) == suite_centerice.MSG_NO_CIRCLE
    # File loader supports JPEG through read_image_any, while missing files are plain errors.
    path = tmp_path / 'pic.jpg'
    path.write_bytes(_jpeg_bytes())
    assert suite_centerice.load_image_file(str(path))['w'] == 8
    with pytest.raises(SuiteError) as err2:
        suite_centerice.load_image_file(str(tmp_path / 'missing.png'))
    assert err2.value.code == 'missing'
    # No network call happens in conversion.
    monkeypatch.setattr(centerice_net, '_http_get', lambda *a, **k: (_ for _ in ()).throw(AssertionError('network')))
    assert suite_centerice.convert_file(rink, stock_img)['kind'] == 'rink'


def test_apply_undo_restore_and_readback_on_synthetic_root(tmp_path, monkeypatch):
    stock_rgba = _ring_rgba(32, 32)
    spec = _spec(SLOT_NAME_22, stock_rgba, guid=G1)
    root, index = _centerice_root(tmp_path, [spec])
    before = _tree_hashes(root)
    # Build a result decal (different picture, same slot size).
    res_rgba = bytearray(32 * 32 * 4)
    for y in range(32):
        for x in range(32):
            if (x - 15.5) ** 2 + (y - 15.5) ** 2 <= 100:
                o = (y * 32 + x) * 4
                res_rgba[o:o + 4] = bytes((40, 200, 90, 255))
    result_rgba = bytes(res_rgba)
    res = suite_centerice.read_stock(root, index, 22)['res']
    expected_chunk = suite_centerice.build_chunk(res, result_rgba, 32, 32, slot=22)
    assert len(expected_chunk) == res.payload_size
    backups = tmp_path / 'backups' / 'suite'
    # No network in apply either.
    monkeypatch.setattr(centerice_net, '_http_get', lambda *a, **k: (_ for _ in ()).throw(AssertionError('network')))
    out = suite_centerice.apply_centerice(root, str(backups), 22, {'w': 32, 'h': 32, 'rgba': result_rgba},
                                         **{**_tx_kw(), 'cache_dir': str(tmp_path / 'cache')})
    assert out['changed'] and out['kind'] == 'centerice' and out['backup']
    index2 = suite_gen4b.build_index(root)
    data2 = suite_texture.read_slot(root, index2, SLOT_NAME_22)
    assert data2['chunk'] == expected_chunk
    # Readback decoded result matches the BC7 encoding of the result.
    decoded = suite_centerice.read_stock(root, index2, 22)['image']['rgba']
    assert decoded == suite_bc.decode_image('bc7', expected_chunk[:res.mip_sizes[0]], 32, 32)
    # Undo puts every game file back and keeps the backup.
    undone = suite_centerice.undo_centerice(root, str(backups), cache_dir=str(tmp_path / 'cache'), **_tx_kw())
    assert undone.get('ok') is True
    assert _tree_hashes(root) == before
    assert suite_centerice.read_stock(root, suite_gen4b.build_index(root), 22)['image']['rgba'] == \
        suite_centerice.read_stock(root, index, 22)['image']['rgba']
    # Apply again, then restore stock through the restore helper.
    suite_centerice.apply_centerice(root, str(backups), 22, {'w': 32, 'h': 32, 'rgba': result_rgba},
                                    **{**_tx_kw(), 'cache_dir': str(tmp_path / 'cache')})
    restored = suite_centerice.restore_centerice(root, str(backups), cache_dir=str(tmp_path / 'cache'), **_tx_kw())
    assert restored.get('ok') is True
    assert _tree_hashes(root) == before
    # Applying an identical picture is a no-op (no new snapshot).
    suite_centerice.apply_centerice(root, str(backups), 22, {'w': 32, 'h': 32, 'rgba': result_rgba},
                                    **{**_tx_kw(), 'cache_dir': str(tmp_path / 'cache')})
    noop = suite_centerice.apply_centerice(root, str(backups), 22, {'w': 32, 'h': 32, 'rgba': result_rgba},
                                           **{**_tx_kw(), 'cache_dir': str(tmp_path / 'cache')})
    assert noop.get('noop') is True and noop.get('changed') == 0


def test_verify_all_and_export_png(tmp_path):
    ring128 = suite_centerice.cut_red_line(
        _ring_rgba(128, 128, radius=382.5 * 128 / 1024, thickness=2), 128, 128)
    spec = _spec(SLOT_NAME_22, ring128, w=128, h=128, mips=1, guid=G1)
    root, index = _centerice_root(tmp_path, [spec])
    report = suite_centerice.verify_all(root, index, slots=[22, 10])
    assert report['total'] == 2 and report['passed'] == 1 and report['items'][0]['checked'] is True
    assert report['items'][1]['problem'].startswith('No center-ice slot 10')
    assert 'Nothing was written to the game.' in report['message']
    out = tmp_path / 'out'
    out.mkdir()
    path = suite_centerice.export_png({'w': 32, 'h': 32, 'rgba': _ring_rgba(32, 32)}, 22, str(out))
    assert os.path.basename(path) == 'ice_centerlogo_22_centerice.png'
    assert suite_image.read_image(path)['w'] == 32
    with pytest.raises(SuiteError) as err:
        suite_centerice.export_png({'w': 32, 'h': 32, 'rgba': _ring_rgba(32, 32)}, 22, str(tmp_path / 'missing'))
    assert str(err.value) == 'That folder is not there.'


# --- page / controller behaviour --------------------------------------------------------------------------------------
def _page_helpers():
    from tests import test_suite_tab as tab
    return tab


def _make_app(tmp_path, monkeypatch):
    """Reuse test_suite_tab's fixture-like direct SuiteCtl attachment without importing fixtures."""
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(suite_update, 'find_update_sources', lambda *a, **k: [])
    from overtime_roster.app import patch_ctl
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    import shutil
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: type('U', (), {'free': 100 * (1 << 30), 'total': 100 * (1 << 30), 'used': 0})())

    def build(root):
        monkeypatch.setenv('OT24_HILALS_ROOT', str(root))
        monkeypatch.setenv('OT24_HAJDEO_ROOT', str(tmp_path / 'none-hajdeo'))
        monkeypatch.setenv('OT24_VRAM_ROOT', str(tmp_path / 'none-vram'))
        from overtime_roster.window import main as app_main
        host, ctl, api = app_main.build(reopen=False)
        part = suite_ctl.SuiteCtl(ctl)
        ctl.parts['suite'] = part
        for name, method in part.SLICES.items():
            host.register(name, getattr(part, method))
        for name, method in part.CALLS.items():
            ctl.calls[name] = getattr(part, method)
        part.started()
        return {'root': str(root), 'host': host, 'ctl': ctl, 'api': api, 'part': part, 'tmp': tmp_path}
    return build


def _call(app, name, *args):
    from overtime_roster.app.controller import Busy
    ctl = app['ctl']
    try:
        out = ctl.calls[name](*args)
        return out if out is not None else {'ok': True}
    except Busy as err:
        ctl.say(str(err), 'caution')
        return {'error': str(err)}


def _settle(ctl):
    end, calm = time.monotonic() + 12, 0
    part = getattr(ctl, 'parts', {}).get('suite')
    while calm < 4 and time.monotonic() < end:
        time.sleep(.01)
        running = bool(ctl.busy or (part is not None and getattr(part, 'run', '')))
        calm = 0 if running else calm + 1
    assert not ctl.busy and (part is None or getattr(part, 'run', '') == '')


def _view(app, name='suite_centerice'):
    return app['host'].sources[name]()


def _answer(app, qid, ans):
    out = app['api'].answer(qid, ans)
    _settle(app['ctl'])
    return out


def test_centerice_page_slice_stock_fetch_file_apply_undo_verify(tmp_path, monkeypatch):
    stock_rgba = _ring_rgba(32, 32)
    spec = _spec(SLOT_NAME_22, stock_rgba, guid=G1)
    root, _index = _centerice_root(tmp_path, [spec])
    app = _make_app(tmp_path, monkeypatch)(root)
    part, ctl, host = app['part'], app['ctl'], app['host']
    host.keep_image = None   # the data-URL fallback
    s0 = _view(app)
    assert len(s0['slots']) == 34 and s0['slot'] == 22 and s0['stock']['loaded'] is False
    assert s0['fetch_label'] == 'Fetch from TheFaceoff.net' and 'thefaceoff.net' in s0['credit']
    assert set(s0['can']) == {'fetch', 'pick', 'build', 'export', 'apply', 'verify', 'undo'}
    # Selecting a slot reads the stock BC7 texture and preview.
    assert _call(app, 'suite_centerice_slot', 22) == {'ok': True}
    _settle(ctl)
    s1 = _view(app)
    assert s1['stock']['loaded'] is True and s1['stock']['w'] == 32 and s1['stock']['mips'] == 2
    assert s1['stock']['preview']['url'].startswith('data:image/png;base64,')
    assert 'Slot 22' in s1['status'] and s1['problem'] == ''
    assert s1['status'] == 'Slot 22 is ready. The size and format are under Details.'
    # Bad slot refused.
    assert '0 to 33' in _call(app, 'suite_centerice_slot', 99)['error']
    # Link typing never fetches.
    net_calls = []
    monkeypatch.setattr(centerice_net, '_http_get', lambda url, max_bytes: net_calls.append(url) or (
        b'<meta property="og:image" content="https://static.wixstatic.com/media/abc~mv2.png/v1/fill/w_80">'
        if url.startswith('https://thefaceoff.net/') else suite_image.write_png(64, 64, _rink_rgba(64, 64))))
    centerice_net.reset_rate_limit()
    link = 'https://thefaceoff.net/center-ice/abc'
    assert _call(app, 'suite_centerice_link', link) == {'ok': True}
    assert _view(app)['link'] == link and net_calls == []
    assert _call(app, 'suite_centerice_fetch') == {'ok': True}
    _settle(ctl)
    assert net_calls == [link, 'https://static.wixstatic.com/media/abc~mv2.png']
    s2 = _view(app)
    assert s2['result']['ready'] is True and s2['result']['kind'] == 'rink'
    assert s2['result']['template']['summary']
    assert s2['result']['preview']['url'].startswith('data:image/png;base64,')
    from overtime_roster.window import server
    host.keep_image = server.keep_image
    kept = _view(app)
    for shown in (kept['stock']['preview'], kept['result']['preview']):
        assert shown['url'] == '' and shown['src'].startswith('images/') and 'png' not in shown
        assert server.preview_reply(shown['src'])[0] == 200
    host.keep_image = None
    cache_files = list((tmp_path / 'app' / 'faceoff').glob('*'))
    assert any(p.name.endswith('.source.txt') and centerice_net.CREDIT in p.read_text(encoding='utf-8')
               for p in cache_files)
    # Reject a bad host with no request.
    bad = _call(app, 'suite_centerice_fetch', 'https://evil.example/x')
    assert bad == {'ok': True}
    _settle(ctl)
    sb = _view(app)
    assert sb['result']['ready'] is False and sb['problem'] and 'Only TheFaceoff.net links' in sb['problem']
    # From file browser fallback: typed path loads a rink picture (PNG).
    assert _call(app, 'suite_centerice_slot', 22) == {'ok': True}
    _settle(ctl)
    rink = tmp_path / 'rink.png'
    rink.write_bytes(suite_image.write_png(64, 64, _rink_rgba(64, 64)))
    monkeypatch.setattr(host, 'pick', lambda folder, start='', kinds=(): None)
    assert _call(app, 'suite_centerice_pick') == {'type': True}
    assert _call(app, 'suite_centerice_path', str(rink)) == {'ok': True}
    _settle(ctl)
    sf = _view(app)
    assert sf['result']['ready'] is True and sf['result']['kind'] == 'rink'
    assert 'rink.png' in sf['status'] or 'rink.png' in str(sf['source'])
    # Export result PNG into an existing folder.
    out_dir = tmp_path / 'exported'
    out_dir.mkdir()
    assert _call(app, 'suite_centerice_export', str(out_dir)) == {'ok': True}
    _settle(ctl)
    assert (out_dir / 'ice_centerlogo_22_centerice.png').is_file()
    # Verify all is read-only.
    before_verify = _tree_hashes(root)
    assert _call(app, 'suite_centerice_verify') == {'ok': True}
    _settle(ctl)
    sv = _view(app)
    assert sv['verify']['state'] == 'ready' and 'Nothing was written to the game.' in sv['verify']['message']
    assert sv['verify']['lines']
    assert _tree_hashes(root) == before_verify
    # Apply writes directly with backup/readback and updates the slice.
    assert _call(app, 'suite_centerice_apply') == {'ok': True}
    _settle(ctl)
    sa = _view(app)
    assert sa['can']['undo'] is True and sa['undo_count'] == 1
    assert _tree_hashes(root) != before_verify
    # Undo asks, restores the game files and clears the cached previews.
    reply2 = _call(app, 'suite_centerice_undo')
    assert 'asked' in reply2
    _answer(app, reply2['asked'], 'undo')
    su = _view(app)
    assert su['undo_count'] == 0 and su['stock']['loaded'] is False and su['result']['ready'] is False
    assert _tree_hashes(root) == before_verify


def test_centerice_view_does_no_network_or_heavy_work(tmp_path, monkeypatch):
    root, _index = _centerice_root(tmp_path, [_spec(SLOT_NAME_22, _ring_rgba(32, 32), guid=G1)])
    app = _make_app(tmp_path, monkeypatch)(root)
    part = app['part']
    monkeypatch.setattr(centerice_net, '_http_get', lambda *a, **k: (_ for _ in ()).throw(AssertionError('network')))
    import socket
    real_connect = socket.socket.connect

    def no_net(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            raise AssertionError(f'network in started/shown/view: {address}')
        return real_connect(self, address)
    monkeypatch.setattr(socket.socket, 'connect', no_net)
    part.started()
    part.shown()
    s = _view(app)
    assert s['busy'] is False and s['stock']['loaded'] is False
    assert s['can']['apply'] is False


def _rink_with_spot(w=400, circle=(200, 160, 40), lettering=True, spot=True, blue_ring=0.0):
    """A rink picture in the site's layout: circle at 36.31% of the width, spot in the middle, blue arena lettering outside."""
    px, mid = bytearray(bytes((240, 242, 245, 255)) * (w * w)), (w - 1) / 2.0
    for y in range(w):
        for x in range(w):
            r = math.hypot(x - mid, y - mid) / w
            c = None
            if r < 0.3631:
                c = circle
            elif lettering and 0.39 < r < 0.42 and (math.atan2(y - mid, x - mid) * 6) % 1 < 0.7:
                c = (20, 60, 220)
            if blue_ring and abs(r - blue_ring) < 0.0035:
                c = (20, 60, 220)
            if spot and r < 0.0108:
                c = (20, 60, 220)
            if c:
                px[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes(c)
    return bytes(px)


@pytest.mark.parametrize('lettering', [True, False])
def test_a_circle_that_is_not_blue_is_placed_by_the_spot(lettering):
    c, measured = suite_centerice.rink_circle(_rink_with_spot(lettering=lettering), 400, 400)
    assert not measured and abs(c.r - 145.24) < 0.1 and c.x == c.y == 199.5


def test_a_blue_circle_is_still_measured():
    c, measured = suite_centerice.rink_circle(_rink_with_spot(circle=(240, 242, 245), lettering=False, blue_ring=0.3631), 400, 400)
    assert measured and abs(c.r - 145.2) < 1.5


def test_a_blue_ring_inside_the_crest_does_not_win_over_the_spot():
    c, measured = suite_centerice.rink_circle(_rink_with_spot(lettering=False, blue_ring=0.25), 400, 400, fetched=True)
    assert not measured and abs(c.r - 145.24) < 0.1


def test_without_a_spot_the_layout_is_not_assumed():
    px = _rink_with_spot(spot=False, circle=(240, 242, 245), lettering=False, blue_ring=0.30)
    c, measured = suite_centerice.rink_circle(px, 400, 400)
    assert measured and abs(c.r - 120) < 1.5


def test_a_placed_circle_is_not_called_the_wrong_size():
    stock = {'w': 256, 'h': 256, 'rgba': bytes(256 * 256 * 4)}
    got = suite_centerice.convert_fetch({'w': 400, 'h': 400, 'rgba': _rink_with_spot()}, stock)
    assert got['template']['ok'], got['template']['summary']
    px, mid = got['image']['rgba'], 128
    want = suite_centerice.reference_circle(256, 256).r
    gold = [math.hypot(x - mid, y - mid) for y in range(256) for x in range(256)
            if px[(y * 256 + x) * 4 + 3] > 128 and px[(y * 256 + x) * 4] > px[(y * 256 + x) * 4 + 2] + 60]
    assert abs(max(gold) - want) < 3


def test_a_players_own_picture_with_another_framing_keeps_its_ring():
    c, measured = suite_centerice.rink_circle(_rink_with_spot(circle=(240, 242, 245), lettering=False, blue_ring=0.30), 400, 400)
    assert measured and abs(c.r - 120) < 1.5
