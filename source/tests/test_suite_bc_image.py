"""BC codecs and stdlib image IO: tiled layout pins, DDS linear path, PNG/DDS/BMP/TGA and refusals."""
import os
import struct
import zlib

import pytest

from overtime_roster.app import suite_bc, suite_image
from overtime_roster.app.suite_bc import (
    BC6_DECODE_MESSAGE, ENCODE_REFUSAL, decode_block, decode_image, decode_linear,
    encode_block, encode_image, encode_linear, mip_bytes, tiled_block_offset,
    tiled_flat_index,
)
from overtime_roster.app.suite_common import SuiteError
from overtime_roster.app.suite_image import (
    PNG_UNSUPPORTED_MESSAGE, Canvas, halve, png_data_url, read_image, resize_nearest,
    resize_smooth, schematic_scale, write_dds, write_png,
)


def _png_chunk(ctype, payload):
    return struct.pack('>I', len(payload)) + ctype + payload + struct.pack(
        '>I', zlib.crc32(ctype + payload) & 0xFFFFFFFF)


def make_png(w, h, colour, rows, *, depth=8, interlace=0, palette=None, trns=None, filter_type=0):
    chans = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour, 1)
    raw = bytearray()
    prev = bytes(w * chans)
    for row in rows:
        row = bytes(row)
        if filter_type == 0:
            raw.append(0)
            raw.extend(row)
        elif filter_type == 1:
            f = bytearray()
            for i, v in enumerate(row):
                left = row[i - chans] if i >= chans else 0
                f.append((v - left) & 0xFF)
            raw.append(1)
            raw.extend(f)
        elif filter_type == 2:
            raw.append(2)
            raw.extend(bytes((row[i] - prev[i]) & 0xFF for i in range(len(row))))
        prev = row
    ihdr = struct.pack('>IIBBBBB', w, h, depth, colour, 0, 0, interlace)
    out = suite_image.PNG_SIG + _png_chunk(b'IHDR', ihdr)
    if palette is not None:
        out += _png_chunk(b'PLTE', bytes(palette))
    if trns is not None:
        out += _png_chunk(b'tRNS', bytes(trns))
    out += _png_chunk(b'IDAT', zlib.compress(bytes(raw), 6)) + _png_chunk(b'IEND', b'')
    return out


# --- M1 tiled layout pins ---------------------------------------------------------------------------------------------
def test_m1_tiled_offsets_padding_and_decode_cell():
    assert mip_bytes(48, 16, 16) == 2048
    assert mip_bytes(48, 16, 8) == 1024
    assert tiled_flat_index(0, 0, 48, 16) == 0
    assert tiled_flat_index(9, 0, 48, 16) == 65
    assert tiled_block_offset(9, 0, 48, 16, 16) == 1040
    assert tiled_block_offset(9, 0, 48, 16, 8) == 520
    assert tiled_flat_index(8, 3, 48, 16) == 74

    # Encode a 48x16 image (12x4 blocks) with one red block at (9,0); padding blocks are zero.
    w, h = 48, 16
    rgba = bytearray(w * h * 4)
    for y in range(4):
        for x in range(36, 40):
            o = (y * w + x) * 4
            rgba[o:o + 4] = bytes((255, 0, 0, 255))
    tiled = encode_image('bc7', bytes(rgba), w, h)
    assert len(tiled) == 2048
    assert tiled[1040:1056] != b'\x00' * 16
    # Padding blocks (bx 12..15 or by 4..7) are all zero.
    for by in range(8):
        for bx in range(16):
            if 12 <= bx < 16 or 4 <= by < 8:
                off = tiled_block_offset(bx, by, w, h, 16)
                assert tiled[off:off + 16] == b'\x00' * 16
    # Hard-coded tiled buffer: place a single red BC7 block at offset 1040 and decode it.
    red_block = encode_block('bc7', bytes((255, 0, 0, 255)) * 16)
    buf = bytearray(2048)
    buf[1040:1056] = red_block
    out = decode_image('bc7', bytes(buf), w, h)
    for y in range(4):
        for x in range(36, 40):
            o = (y * w + x) * 4
            assert out[o] >= 254 and out[o + 1] <= 1 and out[o + 2] <= 1 and out[o + 3] >= 254
    for y in range(4):
        for x in range(0, 36):
            o = (y * w + x) * 4
            assert out[o:o + 3] == b'\x00\x00\x00'

    # 8-byte blocks: BC1 red block at offset 520 (flat 65 for the 8-byte block size).
    red_bc1 = encode_block('bc1', bytes((255, 0, 0, 255)) * 16)
    buf8 = bytearray(1024)
    buf8[520:528] = red_bc1
    out8 = decode_image('bc1', bytes(buf8), w, h)
    for y in range(4):
        for x in range(36, 40):
            o = (y * w + x) * 4
            assert out8[o:o + 3] == b'\xff\x00\x00'
    for y in range(4):
        o = (y * w + 0) * 4
        assert out8[o:o + 3] == b'\x00\x00\x00'
    # Block (8,3) offset is flat 74 * 16 = 1184.
    assert tiled_block_offset(8, 3, 48, 16, 16) == 1184


def test_dds_linear_path_is_separate_from_tiled():
    w, h = 48, 16
    rgba = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            o = (y * w + x) * 4
            rgba[o:o + 4] = bytes(((x * 7) & 255, (y * 19) & 255, ((x + y) * 5) & 255, 255))
    lin = encode_linear('bc7', bytes(rgba), w, h)
    bw, bh = 12, 4
    assert len(lin) == bw * bh * 16 == 768
    # Linear block (9,0) sits at 9*16 = 144, not the tiled offset 1040.
    assert len(lin) != len(encode_image('bc7', bytes(rgba), w, h))
    dds = write_dds('bc7', w, h, lin)
    assert dds[0:4] == b'DDS ' and dds[84:88] == b'DX10'
    assert struct.unpack_from('<I', dds, 128)[0] == 98
    img = read_image(dds)
    assert img['w'] == w and img['h'] == h
    assert img['rgba'] == decode_linear('bc7', lin, w, h)


def test_bc_hand_blocks_decode_to_known_rgba():
    # BC1 4-colour: c0 red 0xF800, c1 blue 0x001F, indices row0 [0,1,2,3].
    block = bytes.fromhex('00f81f00e4000000')
    px = decode_block('bc1', block)
    assert tuple(px[0:4]) == (255, 0, 0, 255)
    assert tuple(px[4:8]) == (0, 0, 255, 255)
    assert tuple(px[8:12]) == (170, 0, 85, 255)
    assert tuple(px[12:16]) == (85, 0, 170, 255)
    # BC1 3-colour mode c0<c1: index 3 is transparent black.
    block = bytes.fromhex('1f0000f8c0000000')
    px = decode_block('bc1', block)
    assert tuple(px[12:16]) == (0, 0, 0, 0)
    assert tuple(px[0:4]) == (0, 0, 255, 255)

    # BC3: alpha a0=255,a1=0, pixel1 index1 (alpha 0); colour red/blue 4-colour.
    block = bytes.fromhex('ff00080000000000') + bytes.fromhex('00f81f00e4000000')
    px = decode_block('bc3', block)
    assert tuple(px[0:4]) == (255, 0, 0, 255)
    assert tuple(px[4:8]) == (0, 0, 255, 0)

    # BC4: grey RGB opaque.
    block = bytes.fromhex('c864000000000000')
    px = decode_block('bc4', block)
    assert tuple(px[0:4]) == (200, 200, 200, 255)
    # BC5: R,G channels, B/A=255.
    block = bytes.fromhex('c864000000000000') + bytes.fromhex('3296000000000000')
    px = decode_block('bc5', block)
    assert tuple(px[0:4]) == (200, 50, 255, 255)


def test_bc7_decode_all_eight_modes_vectors():
    # Vectors verified against the reference BC7 block decoder (Khronos/D3D layouts).
    vectors = [
        (0, '4dca182530bb1d6d132cded6237b2ed9',
         [(58, 70, 123, 255), (76, 117, 105, 255), (83, 232, 65, 255), (141, 176, 167, 255)]),
        (1, '3e721fcb1971174494d6493c9d5c3460',
         [(215, 78, 33, 255), (228, 53, 48, 255), (215, 78, 33, 255), (198, 193, 172, 255)]),
        (2, '34201e69fedaa0eee8b9997f5c7c2999',
         [(154, 151, 120, 255), (154, 151, 120, 255), (223, 123, 178, 255), (40, 159, 172, 255)]),
        (3, 'a8e593253cd654af4dfad71427a0aeb3',
         [(211, 143, 108, 255), (75, 235, 175, 255), (178, 109, 180, 255), (178, 109, 180, 255)]),
        (4, 'f0232f8af2211f9ee491c5b10becb556',
         [(75, 111, 85, 105), (24, 90, 203, 66), (24, 90, 85, 66), (75, 111, 203, 105)]),
        (5, 'e01e6f93427ecbc8fe2955e5cd8e46dc',
         [(102, 117, 50, 208), (189, 40, 178, 223), (147, 78, 136, 216), (189, 40, 178, 223)]),
        (6, 'c0d4b7c2764d2a5a4d767706f85d8690',
         [(126, 113, 70, 98), (111, 88, 78, 79), (82, 42, 92, 42), (147, 146, 61, 125)]),
        (7, '804ad6bda3401be9c8cbccc935f6cd1f',
         [(210, 50, 103, 169), (212, 31, 172, 188), (235, 105, 243, 32), (239, 166, 69, 231)]),
    ]
    for mode, hexdata, samples in vectors:
        block = bytes.fromhex(hexdata)
        bits = int.from_bytes(block, 'little')
        got_mode = 0
        while got_mode < 8 and ((bits >> got_mode) & 1) == 0:
            got_mode += 1
        assert got_mode == mode
        px = decode_block('bc7', block)
        for i, expected in zip((0, 1, 7, 15), samples):
            assert tuple(px[i * 4:i * 4 + 4]) == expected


def test_bc_encode_roundtrip_and_refusals():
    # Smooth gradient roundtrips within a reasonable tolerance for each encoder.
    w = h = 16
    rgba = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            o = (y * w + x) * 4
            rgba[o:o + 4] = bytes((x * 16, y * 16, 128, 255))
    for fmt in ('bc1', 'bc3', 'bc5'):
        enc = encode_image(fmt, bytes(rgba), w, h)
        assert len(enc) == mip_bytes(w, h, suite_bc.BLOCK_BYTES[fmt])
        dec = decode_image(fmt, enc, w, h)
        assert len(dec) == w * h * 4
        # Solid area check: first pixel should be close to (0,0,128) for BC1/BC3.
        if fmt in ('bc1', 'bc3'):
            assert dec[0] <= 8 and dec[1] <= 8 and abs(dec[2] - 128) <= 8
    # BC7 mode 6 roundtrip: a flat block decodes exactly to that colour.
    flat = bytes((40, 90, 160, 200)) * 16
    b7 = encode_block('bc7', flat)
    assert len(b7) == 16
    assert decode_block('bc7', b7) == flat
    # BC4/BC6 encode refusal messages.
    for fmt, message in ENCODE_REFUSAL.items():
        with pytest.raises(SuiteError) as err:
            encode_block(fmt, flat)
        assert err.value.code == 'not_writable'
        assert str(err.value) == message
        assert suite_bc.can_encode(fmt) is False
        with pytest.raises(SuiteError) as err2:
            encode_image(fmt, bytes(rgba), w, h)
        assert str(err2.value) == message
    assert suite_bc.can_encode('bc7') and suite_bc.can_encode('bc1')
    assert suite_bc.can_encode('bc3') and suite_bc.can_encode('bc5')


def test_bc6_decode_gate_or_fallback():
    block = bytes(range(16))
    if suite_bc.BC6_DECODE_AVAILABLE:
        # If the stretch lands, decode_image must produce RGBA bytes.
        out = decode_image('bc6', block, 4, 4)
        assert len(out) == 64
    else:
        with pytest.raises(SuiteError) as err:
            decode_image('bc6', block, 4, 4)
        assert err.value.code == 'bc6'
        assert str(err.value) == BC6_DECODE_MESSAGE
        with pytest.raises(SuiteError) as err2:
            decode_block('bc6', block)
        assert str(err2.value) == BC6_DECODE_MESSAGE


# --- PNG / DDS / BMP / TGA --------------------------------------------------------------------------------------------
def test_png_write_reader_roundtrip_and_colour_types():
    w, h = 2, 2
    rgba = bytes((10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160))
    png = write_png(w, h, rgba)
    img = read_image(png)
    assert (img['w'], img['h'], img['rgba']) == (w, h, rgba)
    assert png_data_url(png).startswith('data:image/png;base64,')

    # Colour type 0 (grayscale)
    p0 = make_png(2, 1, 0, [bytes((10, 200))])
    assert read_image(p0)['rgba'] == bytes((10, 10, 10, 255, 200, 200, 200, 255))
    # Colour type 2 (RGB)
    p2 = make_png(2, 1, 2, [bytes((1, 2, 3, 4, 5, 6))])
    assert read_image(p2)['rgba'] == bytes((1, 2, 3, 255, 4, 5, 6, 255))
    # Colour type 3 (palette + tRNS)
    p3 = make_png(2, 1, 3, [bytes((0, 1))], palette=bytes((9, 8, 7, 6, 5, 4)), trns=bytes((128,)))
    assert read_image(p3)['rgba'] == bytes((9, 8, 7, 128, 6, 5, 4, 255))
    # Colour type 4 (grey + alpha)
    p4 = make_png(2, 1, 4, [bytes((30, 40, 50, 60))])
    assert read_image(p4)['rgba'] == bytes((30, 30, 30, 40, 50, 50, 50, 60))
    # Colour type 6 (RGBA) with filter 1 (Sub)
    p6 = make_png(2, 1, 6, [bytes((10, 20, 30, 40, 50, 60, 70, 80))], filter_type=1)
    assert read_image(p6)['rgba'] == bytes((10, 20, 30, 40, 50, 60, 70, 80))
    # Filter 2 (Up) across two rows
    p6b = make_png(1, 2, 6, [bytes((1, 2, 3, 4)), bytes((10, 20, 30, 40))], filter_type=2)
    assert read_image(p6b)['rgba'] == bytes((1, 2, 3, 4, 10, 20, 30, 40))

    # 16-bit and interlaced refusal messages.
    p16 = make_png(1, 1, 6, [b'\x00' * 8], depth=16)
    with pytest.raises(SuiteError) as err:
        read_image(p16)
    assert str(err.value) == PNG_UNSUPPORTED_MESSAGE
    pint = make_png(1, 1, 6, [bytes(4)], interlace=1)
    with pytest.raises(SuiteError) as err2:
        read_image(pint)
    assert str(err2.value) == PNG_UNSUPPORTED_MESSAGE


def test_dds_read_write_all_formats_and_rgba8_bgra8():
    w, h = 8, 8
    rgba = bytearray(w * h * 4)
    for i in range(w * h):
        rgba[i * 4:i * 4 + 4] = bytes(((i * 11) & 255, (i * 7) & 255, (i * 3) & 255, 255))
    for fmt in ('bc1', 'bc3', 'bc5', 'bc7'):
        lin = encode_linear(fmt, bytes(rgba), w, h)
        dds = write_dds(fmt, w, h, lin)
        img = read_image(dds)
        assert img['w'] == w and img['h'] == h
        assert img['rgba'] == decode_linear(fmt, lin, w, h)
    bc4_lin = bytes((i * 37) & 255 for i in range(32))
    dds = write_dds('bc4', w, h, bc4_lin)
    img = read_image(dds)
    assert img['rgba'] == decode_linear('bc4', bc4_lin, w, h)
    # Non-DX10 fourCCs DXT1/DXT5/ATI2/BC4U and DX10 BC7 headers.
    assert write_dds('bc3', w, h, encode_linear('bc3', bytes(rgba), w, h))[84:88] == b'DXT5'
    assert write_dds('bc5', w, h, encode_linear('bc5', bytes(rgba), w, h))[84:88] == b'ATI2'
    assert write_dds('bc4', w, h, bc4_lin)[84:88] == b'BC4U'

    # BGRA8 and RGBA8 DX10 DDS files.
    pixels = bytes((10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160))
    for dxgi, payload, expected in (
        (87, pixels, bytes((30, 20, 10, 40, 70, 60, 50, 80, 110, 100, 90, 120, 150, 140, 130, 160))),
        (28, pixels, pixels),
    ):
        header = bytearray(128)
        header[0:4] = b'DDS '
        struct.pack_into('<I', header, 4, 124)
        struct.pack_into('<I', header, 12, 2)
        struct.pack_into('<I', header, 16, 2)
        header[84:88] = b'DX10'
        dx10 = struct.pack('<5I', dxgi, 3, 0, 1, 0)
        img = read_image(bytes(header) + dx10 + payload)
        assert img['rgba'] == expected
    # Unknown DDS fourCC message.
    bad = bytearray(write_dds('bc1', 4, 4, encode_linear('bc1', bytes(4 * 4 * 4), 4, 4)))
    bad[84:88] = b'ZZZZ'
    with pytest.raises(SuiteError) as err:
        read_image(bytes(bad))
    assert 'cannot read' in str(err.value) and 'ZZZZ' in str(err.value)


def test_bmp_tga_read_and_refusals(tmp_path):
    # BMP 24-bit bottom-up: 2x2 pixels (blue, green / red, white)
    w = h = 2
    rows = [bytes((0, 0, 255, 0, 255, 0, 0, 0)), bytes((0, 0, 255, 255, 255, 255, 0, 0))]
    # 24-bit stride 8 (2 px *3 =6 padded to 8)
    bmp = bytearray(54)
    bmp[0:2] = b'BM'
    struct.pack_into('<I', bmp, 10, 54)
    struct.pack_into('<I', bmp, 14, 40)
    struct.pack_into('<iiHHII', bmp, 18, w, h, 1, 24, 0, 0)
    # bottom-up: first stored row is bottom row (red, white)
    stored_bottom = bytes((255, 0, 0, 255, 255, 255, 0, 0))
    stored_top = bytes((0, 0, 255, 0, 255, 0, 0, 0))
    bmp24 = bytes(bmp) + stored_bottom + stored_top
    img = read_image(bmp24)
    assert img['rgba'] == bytes((255, 0, 0, 255, 0, 255, 0, 255,
                                 0, 0, 255, 255, 255, 255, 255, 255))
    # BMP 32-bit top-down
    bmp32 = bytearray(54)
    bmp32[0:2] = b'BM'
    struct.pack_into('<I', bmp32, 10, 54)
    struct.pack_into('<I', bmp32, 14, 40)
    struct.pack_into('<iiHHII', bmp32, 18, 1, -1, 1, 32, 0, 0)
    img32 = read_image(bytes(bmp32) + bytes((1, 2, 3, 4)))
    assert img32['rgba'] == bytes((3, 2, 1, 4))

    # TGA uncompressed 24-bit bottom-up
    tga = bytearray(18)
    tga[2] = 2
    struct.pack_into('<HH', tga, 12, 2, 1)
    tga[16] = 24
    tga_data = bytes(tga) + bytes((0, 0, 255, 0, 255, 0))
    assert read_image(tga_data)['rgba'] == bytes((255, 0, 0, 255, 0, 255, 0, 255))
    # TGA RLE 32-bit top-down: run of 2 pixels then raw
    tga_rle = bytearray(18)
    tga_rle[2] = 10
    struct.pack_into('<HH', tga_rle, 12, 2, 2)
    tga_rle[16] = 32
    tga_rle[17] = 0x20
    rle = bytes((0x81, 10, 20, 30, 40, 0x01, 50, 60, 70, 80, 90, 100, 110, 120))
    img = read_image(bytes(tga_rle) + rle)
    assert img['rgba'] == bytes((30, 20, 10, 40, 30, 20, 10, 40, 70, 60, 50, 80, 110, 100, 90, 120))

    # Refusals: JPEG/GIF/PSD extension and magic.
    jpg = tmp_path / 'pic.jpg'
    jpg.write_bytes(b'\xff\xd8\xff\xe0' + b'0' * 20)
    with pytest.raises(SuiteError) as err:
        read_image(str(jpg))
    assert str(err.value) == (
        'Overtime cannot read JPG pictures yet. Save it as PNG, DDS, BMP or TGA and choose it again.')
    gif = tmp_path / 'pic.gif'
    gif.write_bytes(b'GIF89a' + b'0' * 20)
    with pytest.raises(SuiteError) as err2:
        read_image(str(gif))
    assert str(err2.value).startswith('Overtime cannot read GIF pictures yet.')
    psd = tmp_path / 'pic.psd'
    psd.write_bytes(b'8BPS' + b'0' * 20)
    with pytest.raises(SuiteError) as err3:
        read_image(str(psd))
    assert str(err3.value).startswith('Overtime cannot read PSD pictures yet.')
    with pytest.raises(SuiteError):
        read_image(b'\xff\xd8\xff\xe0' + b'0' * 20)
    # Too large dimensions message.
    huge = make_png(1, 1, 0, [bytes((0,))])
    huge = huge[:16] + struct.pack('>II', 9000, 10) + huge[24:]
    with pytest.raises(SuiteError) as err4:
        read_image(huge)
    assert str(err4.value) == 'This picture is too large to use as a texture replacement (it is 9000x10).'
    with pytest.raises(SuiteError) as err5:
        suite_image.read_replacement(str(tmp_path / 'missing.png'))
    assert str(err5.value) == f'The replacement picture is not there: {tmp_path / "missing.png"}.'


def test_resize_halve_schematic_canvas_deterministic():
    rgba = bytes((10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160))
    rgba2 = rgba[:8]
    # 2x1 image: nearest to 4x1
    near = resize_nearest(rgba2, 2, 1, 4, 1)
    assert near == bytes((10, 20, 30, 40, 10, 20, 30, 40, 50, 60, 70, 80, 50, 60, 70, 80))
    # smooth between two pixels at doubled width: centres 0..3 map to -0.25,0.25,0.75,1.25
    smooth = resize_smooth(rgba2, 2, 1, 4, 1)
    assert len(smooth) == 16 and smooth[0] == 10 and smooth[15] == 80
    # halve 2x2 average
    h_img = bytes((0, 0, 0, 0, 100, 100, 100, 100, 200, 200, 200, 200, 255, 255, 255, 255))
    out, w2, h2 = halve(h_img, 2, 2)
    assert (w2, h2) == (1, 1)
    assert out == bytes((139, 139, 139, 139))
    # schematic_scale downscales max side
    big = write_png(2, 1, rgba2)
    img = read_image(big)
    scaled, sw, sh = schematic_scale(img['rgba'], 2, 1, 1)
    assert (sw, sh) == (1, 1) and len(scaled) == 4
    # Canvas rect clipping and 5x7 text determinism
    c1 = Canvas(8, 8, bg=(0, 0, 0, 255))
    c1.rect(-2, -2, 4, 4, (255, 0, 0, 255))
    c1.rect(6, 6, 10, 10, (0, 255, 0, 255))
    c1.text(0, 0, 'A', 1, (255, 255, 255, 255))
    c2 = Canvas(8, 8, bg=(0, 0, 0, 255))
    c2.rect(-2, -2, 4, 4, (255, 0, 0, 255))
    c2.rect(6, 6, 10, 10, (0, 255, 0, 255))
    c2.text(0, 0, 'a', 1, (255, 255, 255, 255))
    assert c1.to_png() == c2.to_png()
    assert c1.buf[0:4] == bytes((255, 0, 0, 255))
    assert c1.buf[4:8] == bytes((255, 255, 255, 255))
    assert c1.buf[(6 * 8 + 6) * 4:(6 * 8 + 6) * 4 + 4] == bytes((0, 255, 0, 255))
    png = c1.to_png()
    assert read_image(png)['rgba'] == bytes(c1.buf)
