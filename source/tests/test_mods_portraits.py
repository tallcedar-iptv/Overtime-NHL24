"""Even out player portraits: an install option that shrinks only oversized portraits and leaves cut-off ones alone."""
import pathlib

import fake_mods
import fake_modscan as fm
from overtime_roster.app import mods_engine, mods_part, mods_pkg, mods_scan, suite_bc
from test_mods_scan import bundle_bytes, install, scan_of, table_bytes

W, H = 16, 340


def portrait_payload(first_row, fmt='bc3', colour=(180, 40, 50, 255)):
    """A simple portrait: transparent rows above `first_row`, then an opaque block of colour to the bottom."""
    rgba = bytearray(W * H * 4)
    for y in range(int(first_row), H):
        for x in range(W):
            p = (y * W + x) * 4
            rgba[p:p + 4] = bytes(colour)
    if fmt == 'bc3':
        return suite_bc.encode_image('bc3', bytes(rgba), W, H)
    # BC1 with truly transparent 4x4 blocks above the first visible row.
    out = bytearray(suite_bc.mip_bytes(W, H, 8))
    for by in range((H + 3) // 4):
        for bx in range((W + 3) // 4):
            off = suite_bc.tiled_block_offset(bx, by, W, H, 8)
            if by * 4 + 3 < first_row:
                out[off:off + 8] = b'\x00\x00\x00\x00\xff\xff\xff\xff'
            else:
                px = bytearray()
                for py in range(4):
                    for pxx in range(4):
                        px.extend(colour)
                out[off:off + 8] = suite_bc.encode_block('bc1', bytes(px))
    return bytes(out)


def first_visible_row(rgba):
    for y in range(H):
        for x in range(W):
            if rgba[(y * W + x) * 4 + 3] > 0:
                return y
    return None


def make_portrait_game(tmp, monkeypatch, first_row, fmt='bc3'):
    real_tex = fm.fg.texture_res

    def texture_res(*args, **kw):
        if kw.get('chunk_guid') == fm.G[fm.PORTRAIT]:
            fmt_byte, block_bytes = (62, 16) if fmt == 'bc3' else (49, 8)
            kw = {**kw, 'w': W, 'h': H, 'fmt_byte': fmt_byte, 'block_bytes': block_bytes, 'mips': 1}
        return real_tex(*args, **kw)

    monkeypatch.setattr(fm.fg, 'texture_res', texture_res)
    root = fake_mods.make_game(tmp / 'NHL24-PC-v1.0.2', update='01.60')
    stock, mod = fm.content(), fm.content(True)
    stock_color = (40, 80, 180, 255)
    stock[fm.PORTRAIT] = portrait_payload(8, fmt, stock_color)
    mod[fm.PORTRAIT] = portrait_payload(first_row, fmt)
    old = fm.Build()
    toc = old.make(stock)
    new = fm.Build(bytes(old.cas[0]), b'', old.known, True)
    mod_toc = new.make(mod)
    files = [
        {'path': fm.TOC, 'stock_bytes': toc, 'mod_bytes': mod_toc, 'ranges': [[0, len(mod_toc)]]},
        {'path': fm.CAS, 'stock_bytes': bytes(old.cas[0]), 'mod_bytes': bytes(new.cas[0]),
         'ranges': [[len(old.cas[0]), len(new.cas[0]) - len(old.cas[0])]]},
    ]
    path = fake_mods.make_package(tmp / 'any.cimspkg', files, name='Portraits', version='1')
    fake_mods.set_stock(root, path)
    return {'root': root, 'p': pathlib.Path(path), 'stock': stock, 'mod': mod}


def install_even(game, tmp_path, scan, package, on):
    root = str(game['root'])
    pkg_path = str(game['p'])

    def finish(state, save, data):
        mods_part.leave_out(root, state, save, data, scan, {'portraits'}, even_portraits=on)

    package_now = mods_pkg.read_package(pkg_path)
    state = install(game, tmp_path, scan, package_now, {'portraits'}, finish=finish)
    return state


def test_portrait_even_framing_is_off_by_default_and_revert_is_exact(tmp_path, monkeypatch):
    game = make_portrait_game(tmp_path, monkeypatch, first_row=4)
    package, scan = scan_of(game, tmp_path)
    assert 'portraits' in {t['id'] for t in scan['types']}
    before = fake_mods.tree_hashes(game['root'])
    state = install_even(game, tmp_path, scan, package, False)
    assert table_bytes(game['root'], fm.PORTRAIT) == game['mod'][fm.PORTRAIT]
    mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(game['root']) == before


def test_an_oversized_portrait_is_shrunk_around_the_bottom_centre_and_reverts(tmp_path, monkeypatch):
    game = make_portrait_game(tmp_path, monkeypatch, first_row=4)
    package, scan = scan_of(game, tmp_path)
    before = fake_mods.tree_hashes(game['root'])
    state = install_even(game, tmp_path, scan, package, True)
    now = table_bytes(game['root'], fm.PORTRAIT)
    assert now != game['mod'][fm.PORTRAIT]
    rgba = suite_bc.decode_image('bc3', now, W, H)
    assert first_visible_row(rgba) == 22
    assert any(rgba[((H - 1) * W + x) * 4 + 3] > 0 for x in range(W))
    assert bundle_bytes(game['root'])['chunk', fm.G[fm.PORTRAIT]] == fm.fg.stored_blocks(now)
    mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(game['root']) == before


def test_a_portrait_cut_off_at_the_top_is_never_touched(tmp_path, monkeypatch):
    game = make_portrait_game(tmp_path, monkeypatch, first_row=0)
    package, scan = scan_of(game, tmp_path)
    before = fake_mods.tree_hashes(game['root'])
    state = install_even(game, tmp_path, scan, package, True)
    assert table_bytes(game['root'], fm.PORTRAIT) == game['mod'][fm.PORTRAIT]
    assert bundle_bytes(game['root'])['chunk', fm.G[fm.PORTRAIT]] == fm.fg.stored_blocks(game['mod'][fm.PORTRAIT])
    mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(game['root']) == before


def test_a_bc1_portrait_with_transparent_rows_is_left_alone(tmp_path, monkeypatch):
    game = make_portrait_game(tmp_path, monkeypatch, first_row=8, fmt='bc1')
    package, scan = scan_of(game, tmp_path)
    assert 'portraits' in {t['id'] for t in scan['types']}
    before = fake_mods.tree_hashes(game['root'])
    state = install_even(game, tmp_path, scan, package, True)
    assert table_bytes(game['root'], fm.PORTRAIT) == game['mod'][fm.PORTRAIT]
    mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(game['root']) == before


import pytest


@pytest.mark.parametrize('first_row, changed', [(0, False), (5, True), (10, False), (18, False)])
def test_only_portraits_starting_at_rows_one_to_nine_are_evened(tmp_path, monkeypatch, first_row, changed):
    game = make_portrait_game(tmp_path, monkeypatch, first_row=first_row)
    package, scan = scan_of(game, tmp_path)
    before = fake_mods.tree_hashes(game['root'])
    state = install_even(game, tmp_path, scan, package, True)
    got = table_bytes(game['root'], fm.PORTRAIT)
    if not changed:
        assert got == game['mod'][fm.PORTRAIT]
    else:
        assert got != game['mod'][fm.PORTRAIT]
        assert first_visible_row(suite_bc.decode_image('bc3', got, W, H)) == 22
    mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(game['root']) == before
