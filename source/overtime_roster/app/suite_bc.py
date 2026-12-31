"""Pure-Python BC1/BC3/BC4/BC5/BC7 block codecs (tiled PS4 mips and linear DDS blocks).

Independent implementation from the public Khronos Data Format Specification / Direct3D BCn
descriptions. Partition and interpolation-weight tables are the standard BC7/BC6H functional
constants from that specification (Khronos Data Format Specification, BC7/BC6H sections; Microsoft
Direct3D BC7/BC6H format documentation). No C# or third-party codec code is used.

PS4 texture mips use the Centre Ice Modding Suite's 8x8-block Morton tiled layout (stage 01
suite-formats-spec.md): tile = (by//8)*(pw//8) + bx//8; inner = interleaved LSB-first bits of
(bx&7, by&7); flat = tile*64 + inner. DDS inputs/outputs are linear row-major blocks and use the
separate decode_linear/encode_linear entry points.
"""
from .suite_common import SuiteError

FORMATS = ('bc1', 'bc3', 'bc4', 'bc5', 'bc6', 'bc7')
ENCODE_REFUSAL = {
    'bc4': 'BC4 textures can be read and previewed but not written; Overtime has no encoder for them.',
    'bc6': 'BC6 textures can be read and previewed but not written; Overtime has no encoder for them.',
}
BC6_DECODE_MESSAGE = 'BC6 (HDR) textures are listed but cannot be previewed or written yet.'
BC6_DECODE_AVAILABLE = False
BLOCK_BYTES = {'bc1': 8, 'bc3': 16, 'bc4': 8, 'bc5': 16, 'bc6': 16, 'bc7': 16}


def _fmt(fmt):
    f = str(fmt or '').lower()
    if f not in FORMATS:
        raise SuiteError(f'Overtime does not know the texture format {fmt}.', 'format')
    return f


def can_encode(fmt):
    f = str(fmt or '').lower()
    return f in ('bc1', 'bc3', 'bc5', 'bc7')


def round_up8(x):
    x = int(x)
    return ((x + 7) // 8) * 8


def mip_bytes(w, h, block_bytes):
    """Tiled mip byte size: 8x8-block padded grid in blocks."""
    w, h, block_bytes = int(w), int(h), int(block_bytes)
    bw = max(1, (w + 3) // 4)
    bh = max(1, (h + 3) // 4)
    return round_up8(bw) * round_up8(bh) * block_bytes


def linear_bytes(w, h, block_bytes):
    w, h, block_bytes = int(w), int(h), int(block_bytes)
    return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * block_bytes


def morton_inner(bx, by):
    bx &= 7
    by &= 7
    out = 0
    for bit in range(3):
        out |= ((bx >> bit) & 1) << (2 * bit)
        out |= ((by >> bit) & 1) << (2 * bit + 1)
    return out


def tiled_flat_index(bx, by, w, h):
    """Block index inside a tiled mip for block (bx, by) of a w x h pixel image."""
    bw = max(1, (int(w) + 3) // 4)
    pw = round_up8(bw)
    tile = (int(by) // 8) * (pw // 8) + (int(bx) // 8)
    return tile * 64 + morton_inner(bx, by)


def tiled_block_offset(bx, by, w, h, block_bytes):
    return tiled_flat_index(bx, by, w, h) * int(block_bytes)


def linear_block_offset(bx, by, w, block_bytes):
    bw = max(1, (int(w) + 3) // 4)
    return (int(by) * bw + int(bx)) * int(block_bytes)


# --- standard BC7 partition/anchor tables (functional constants, Khronos/D3D BC7 spec) --------------------------
_BC7_PART2_STR = (
    '0011001100110011', '0001000100010001', '0111011101110111', '0001001100110111',
    '0000000100010011', '0011011101111111', '0001001101111111', '0000000100110111',
    '0000000000010011', '0011011111111111', '0000000101111111', '0000000000010111',
    '0001011111111111', '0000000011111111', '0000111111111111', '0000000000001111',
    '0000100011101111', '0111000100000000', '0000000010001110', '0111001100010000',
    '0011000100000000', '0000100011001110', '0000000010001100', '0111001100110001',
    '0011000100010000', '0000100010001100', '0110011001100110', '0011011001101100',
    '0001011111101000', '0000111111110000', '0111000110001110', '0011100110011100',
    '0101010101010101', '0000111100001111', '0101101001011010', '0011001111001100',
    '0011110000111100', '0101010110101010', '0110100101101001', '0101101010100101',
    '0111001111001110', '0001001111001000', '0011001001001100', '0011101111011100',
    '0110100110010110', '0011110011000011', '0110011010011001', '0000011001100000',
    '0100111001000000', '0010011100100000', '0000001001110010', '0000010011100100',
    '0110110010010011', '0011011011001001', '0110001110011100', '0011100111000110',
    '0110110011001001', '0110001100111001', '0111111010000001', '0001100011100111',
    '0000111100110011', '0011001111110000', '0010001011101110', '0100010001110111',
)
_BC7_PART3_STR = (
    '0011001102212222', '0001001122112221', '0000200122112211', '0222002200110111',
    '0000000011221122', '0011001100220022', '0022002211111111', '0011001122112211',
    '0000000011112222', '0000111111112222', '0000111122222222', '0012001200120012',
    '0112011201120112', '0122012201220122', '0011011211221222', '0011200122002220',
    '0001001101121122', '0111001120012200', '0000112211221122', '0022002200221111',
    '0111011102220222', '0001000122212221', '0000001101220122', '0000110022102210',
    '0122012200110000', '0012001211222222', '0110122112210110', '0000011012211221',
    '0022110211020022', '0110011020022222', '0011012201220011', '0000200022112221',
    '0000000211221222', '0222002200120011', '0011001200220222', '0120012001200120',
    '0000111122220000', '0120120120120120', '0120201212010120', '0011220011220011',
    '0011112222000011', '0101010122222222', '0000000021212121', '0022112200221122',
    '0022001100220011', '0220122102201221', '0101222222220101', '0000212121212121',
    '0101010101012222', '0222011102220111', '0002111200021112', '0000211221122112',
    '0222011101110222', '0002111211120002', '0110011001102222', '0000000021122112',
    '0110011022222222', '0022001100110022', '0022112211220022', '0000000000002112',
    '0002000100020001', '0222122202221222', '0101222222222222', '0111201122012220',
)
_BC7_ANCHOR2 = (
    15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15,
    15, 2, 8, 2, 2, 8, 8, 15, 2, 8, 2, 2, 8, 8, 2, 2,
    15, 15, 6, 8, 2, 8, 15, 15, 2, 8, 2, 2, 2, 15, 15, 6,
    6, 2, 6, 8, 15, 15, 2, 2, 15, 15, 15, 15, 15, 2, 2, 15,
)
_BC7_ANCHOR3_2 = (
    3, 3, 15, 15, 8, 3, 15, 15, 8, 8, 6, 6, 6, 5, 3, 3,
    3, 3, 8, 15, 3, 3, 6, 10, 5, 8, 8, 6, 8, 5, 15, 15,
    8, 15, 3, 5, 6, 10, 8, 15, 15, 3, 15, 5, 15, 15, 15, 15,
    3, 15, 5, 5, 5, 8, 5, 10, 5, 10, 8, 13, 15, 12, 3, 3,
)
_BC7_ANCHOR3_3 = (
    15, 8, 8, 3, 15, 15, 3, 8, 15, 15, 15, 15, 15, 15, 15, 8,
    15, 8, 15, 3, 15, 8, 15, 8, 3, 15, 6, 10, 15, 15, 10, 8,
    15, 3, 15, 10, 10, 8, 9, 10, 6, 15, 8, 15, 3, 6, 6, 8,
    15, 3, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 3, 15, 15, 8,
)
BC7_PARTITION2 = tuple(tuple(int(ch) for ch in row) for row in _BC7_PART2_STR)
BC7_PARTITION3 = tuple(tuple(int(ch) for ch in row) for row in _BC7_PART3_STR)
BC7_ANCHOR2 = _BC7_ANCHOR2
BC7_ANCHOR3_2 = _BC7_ANCHOR3_2
BC7_ANCHOR3_3 = _BC7_ANCHOR3_3

# Interpolation weights (functional constants, Khronos/D3D BC7/BC6H spec): 0..64 over 64.
WEIGHTS2 = (0, 21, 43, 64)
WEIGHTS3 = (0, 9, 18, 27, 37, 46, 55, 64)
WEIGHTS4 = (0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64)
_WEIGHTS = {2: WEIGHTS2, 3: WEIGHTS3, 4: WEIGHTS4}


def _unquantize(v, bits):
    if bits >= 8:
        return v & 0xFF
    if bits <= 0:
        return 0
    v &= (1 << bits) - 1
    return ((v << (8 - bits)) | (v >> (2 * bits - 8))) & 0xFF


def _expand565(c):
    r = (c >> 11) & 0x1F
    g = (c >> 5) & 0x3F
    b = c & 0x1F
    r = (r << 3) | (r >> 2)
    g = (g << 2) | (g >> 4)
    b = (b << 3) | (b >> 2)
    return r, g, b


def _pack565(r, g, b):
    r = max(0, min(255, int(r)))
    g = max(0, min(255, int(g)))
    b = max(0, min(255, int(b)))
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def _alpha_palette(a0, a1):
    if a0 > a1:
        return [a0, a1] + [((7 - i) * a0 + i * a1 + 3) // 7 for i in range(1, 7)]
    return [a0, a1] + [((5 - i) * a0 + i * a1 + 2) // 5 for i in range(1, 5)] + [0, 255]


def _decode_alpha_block(block):
    block = bytes(block)
    if len(block) < 8:
        block = block + b'\x00' * (8 - len(block))
    a0, a1 = block[0], block[1]
    pal = _alpha_palette(a0, a1)
    bits = int.from_bytes(block[2:8], 'little')
    return [pal[(bits >> (3 * i)) & 7] for i in range(16)]


def _decode_bc1_pixels(block, *, always_4=False, with_alpha=True):
    block = bytes(block)
    if len(block) < 8:
        block = block + b'\x00' * (8 - len(block))
    c0 = block[0] | (block[1] << 8)
    c1 = block[2] | (block[3] << 8)
    p0 = _expand565(c0)
    p1 = _expand565(c1)
    four = always_4 or c0 > c1
    if four:
        pal = [p0 + (255,), p1 + (255,),
               tuple((2 * p0[i] + p1[i]) // 3 for i in range(3)) + (255,),
               tuple((p0[i] + 2 * p1[i]) // 3 for i in range(3)) + (255,)]
    else:
        pal = [p0 + (255,), p1 + (255,),
               tuple((p0[i] + p1[i]) // 2 for i in range(3)) + (255,),
               (0, 0, 0, 0)]
    bits = int.from_bytes(block[4:8], 'little')
    out = []
    for i in range(16):
        px = pal[(bits >> (2 * i)) & 3]
        if not with_alpha:
            px = px[:3] + (255,)
        out.append(px)
    return out


def _decode_bc3_block(block):
    block = bytes(block)
    if len(block) < 16:
        block = block + b'\x00' * (16 - len(block))
    alphas = _decode_alpha_block(block[:8])
    rgb = _decode_bc1_pixels(block[8:16], always_4=True, with_alpha=False)
    out = []
    for i in range(16):
        r, g, b, _a = rgb[i]
        out.append((r, g, b, alphas[i]))
    return out


def _decode_bc5_block(block):
    block = bytes(block)
    if len(block) < 16:
        block = block + b'\x00' * (16 - len(block))
    r = _decode_alpha_block(block[:8])
    g = _decode_alpha_block(block[8:16])
    return [(r[i], g[i], 255, 255) for i in range(16)]


def _bc6_fallback():
    raise SuiteError(BC6_DECODE_MESSAGE, 'bc6')


def decode_bc6(data, w, h):
    """BC6H decode stretch point; the honest fallback raises the plain 'bc6' message."""
    _bc6_fallback()


def _read_bits(bits, pos, n):
    return (bits >> pos) & ((1 << n) - 1), pos + n


def _decode_bc7_block(block):
    block = bytes(block)
    if len(block) < 16:
        block = block + b'\x00' * (16 - len(block))
    bits = int.from_bytes(block[:16], 'little')
    mode = 0
    while mode < 8 and ((bits >> mode) & 1) == 0:
        mode += 1
    if mode >= 8:
        return [(0, 0, 0, 255)] * 16
    pos = mode + 1
    # mode descriptors: subsets, partition bits, rotation bits, index selection bit,
    # colour/alpha endpoint bits, p-bit count, per-endpoint p-bits, index bit widths.
    specs = {
        0: (3, 4, 0, 0, 4, 0, 6, False, (3,)),
        1: (2, 6, 0, 0, 6, 0, 2, True, (3,)),
        2: (3, 6, 0, 0, 5, 0, 0, False, (2,)),
        3: (2, 6, 0, 0, 7, 0, 4, False, (2,)),
        4: (1, 0, 2, 1, 5, 6, 0, False, (2, 3)),
        5: (1, 0, 2, 0, 7, 8, 0, False, (2, 2)),
        6: (1, 0, 0, 0, 7, 7, 2, False, (4,)),
        7: (2, 6, 0, 0, 5, 5, 4, False, (2,)),
    }
    subsets, part_bits, rot_bits, isel_bits, cbits, abits, pbits, pshared, ibits = specs[mode]
    partition = 0
    if part_bits:
        partition, pos = _read_bits(bits, pos, part_bits)
    rotation = 0
    if rot_bits:
        rotation, pos = _read_bits(bits, pos, rot_bits)
    index_selection = 0
    if isel_bits:
        index_selection, pos = _read_bits(bits, pos, isel_bits)
    n_ep = subsets * 2
    has_alpha = abits > 0 or mode in (4, 5, 6, 7)
    channels = 4 if has_alpha else 3
    ep = [[[0, 0, 0, 255] for _e in range(n_ep)] for _s in range(1)]
    raw = [[0, 0, 0, 0] for _ in range(n_ep)]
    for c in range(channels):
        width = abits if (c == 3 and abits > 0) else cbits
        for e in range(n_ep):
            v, pos = _read_bits(bits, pos, width)
            raw[e][c] = (v, width)
    pvals = [0] * n_ep
    if pbits:
        if pshared:
            subset_p = []
            for _s in range(subsets):
                v, pos = _read_bits(bits, pos, 1)
                subset_p.append(v)
            for e in range(n_ep):
                pvals[e] = subset_p[e // 2]
        else:
            for e in range(n_ep):
                v, pos = _read_bits(bits, pos, 1)
                pvals[e] = v
    # Apply p-bits and unquantise endpoints.
    endpoints = []
    for e in range(n_ep):
        vals = []
        for c in range(4):
            if c == 3 and not has_alpha:
                vals.append(255)
                continue
            v, width = raw[e][c]
            if pbits and not (c == 3 and abits > 0 and abits != cbits):
                width += 1
                v = (v << 1) | pvals[e]
            elif pbits and mode == 5:
                width += 1
                v = (v << 1) | pvals[e]
            vals.append(_unquantize(v, width))
        endpoints.append(vals)
    # Partition members and anchors.
    if subsets == 1:
        part = (0,) * 16
        anchors = {0}
    elif subsets == 2:
        part = BC7_PARTITION2[partition]
        anchors = {0, BC7_ANCHOR2[partition]}
    else:
        part = BC7_PARTITION3[partition]
        anchors = {0, BC7_ANCHOR3_2[partition], BC7_ANCHOR3_3[partition]}
    indices_sets = []
    for w in ibits:
        idxs = []
        for pixel in range(16):
            n = w - 1 if pixel in anchors else w
            v, pos = _read_bits(bits, pos, n)
            idxs.append(v)
        indices_sets.append(idxs)
    # Choose colour and alpha index sets / weights (mode 4 index selection swaps widths).
    if len(ibits) == 1:
        colour_idx = indices_sets[0]
        colour_w = ibits[0]
        alpha_idx = colour_idx
        alpha_w = ibits[0]
    elif mode == 4:
        if index_selection == 0:
            colour_set, alpha_set = 0, 1
        else:
            colour_set, alpha_set = 1, 0
        colour_idx, colour_w = indices_sets[colour_set], ibits[colour_set]
        alpha_idx, alpha_w = indices_sets[alpha_set], ibits[alpha_set]
    else:  # mode 5: both 2-bit sets; first colour, second alpha
        colour_idx, colour_w = indices_sets[0], ibits[0]
        alpha_idx, alpha_w = indices_sets[1], ibits[1]
    wc = _WEIGHTS[colour_w]
    wa = _WEIGHTS[alpha_w]
    out = []
    for pixel in range(16):
        subset = part[pixel] if subsets > 1 else 0
        e0 = endpoints[subset * 2]
        e1 = endpoints[subset * 2 + 1]
        wv = wc[colour_idx[pixel]]
        r = ((64 - wv) * e0[0] + wv * e1[0] + 32) >> 6
        g = ((64 - wv) * e0[1] + wv * e1[1] + 32) >> 6
        b = ((64 - wv) * e0[2] + wv * e1[2] + 32) >> 6
        if has_alpha:
            av = wa[alpha_idx[pixel]]
            a = ((64 - av) * e0[3] + av * e1[3] + 32) >> 6
        else:
            a = 255
        out.append([r, g, b, a])
    if rotation:
        for px in out:
            if rotation == 1:
                px[0], px[3] = px[3], px[0]
            elif rotation == 2:
                px[1], px[3] = px[3], px[1]
            elif rotation == 3:
                px[2], px[3] = px[3], px[2]
    return [tuple(px) for px in out]


def _decode_block_pixels(fmt, block):
    f = _fmt(fmt)
    if f == 'bc1':
        return _decode_bc1_pixels(block)
    if f == 'bc3':
        return _decode_bc3_block(block)
    if f == 'bc4':
        vals = _decode_alpha_block(block)
        return [(v, v, v, 255) for v in vals]
    if f == 'bc5':
        return _decode_bc5_block(block)
    if f == 'bc6':
        _bc6_fallback()
    return _decode_bc7_block(block)


def decode_block(fmt, block):
    """Decode one 4x4 block to 16 RGBA pixels (bytes, 64 bytes)."""
    px = _decode_block_pixels(fmt, block)
    return b''.join(bytes(p) for p in px)


# --- encoders ---------------------------------------------------------------------------------------------------------
def _encode_alpha_block(values):
    mn = min(values)
    mx = max(values)
    if mx == mn:
        return bytes((mx, mx)) + b'\x00' * 6
    a0, a1 = mx, mn
    pal = _alpha_palette(a0, a1)
    bits = 0
    for i, v in enumerate(values):
        best = 0
        best_d = 1 << 30
        for j, p in enumerate(pal):
            d = abs(p - v)
            if d < best_d:
                best_d = d
                best = j
        bits |= best << (3 * i)
    return bytes((a0, a1)) + bits.to_bytes(6, 'little')


def _encode_bc1_color(pixels, *, always_4=False):
    """pixels: list of 16 (r,g,b,a); returns 8-byte colour block."""
    rs = [p[0] for p in pixels]
    gs = [p[1] for p in pixels]
    bs = [p[2] for p in pixels]
    hi = (_pack565(max(rs), max(gs), max(bs)))
    lo = (_pack565(min(rs), min(gs), min(bs)))
    if hi < lo:
        hi, lo = lo, hi
    if hi == lo:
        return hi.to_bytes(2, 'little') * 2 + b'\x00' * 4
    p0 = _expand565(hi)
    p1 = _expand565(lo)
    if always_4 or hi > lo:
        pal = [p0, p1,
               tuple((2 * p0[i] + p1[i]) // 3 for i in range(3)),
               tuple((p0[i] + 2 * p1[i]) // 3 for i in range(3))]
    else:
        pal = [p0, p1, tuple((p0[i] + p1[i]) // 2 for i in range(3))]
    bits = 0
    for i, px in enumerate(pixels):
        best = 0
        best_d = 1 << 30
        for j, q in enumerate(pal):
            d = (px[0] - q[0]) ** 2 + (px[1] - q[1]) ** 2 + (px[2] - q[2]) ** 2
            if d < best_d:
                best_d = d
                best = j
        bits |= best << (2 * i)
    return hi.to_bytes(2, 'little') + lo.to_bytes(2, 'little') + bits.to_bytes(4, 'little')


def _encode_bc7_mode6(pixels):
    """Simple bounded BC7 mode-6 encoder: 1 subset, 4-bit indices, min/max endpoints."""
    # Choose endpoints that cover each channel; p-bit allows exact 8-bit endpoint values.
    e0 = [min(p[c] for p in pixels) for c in range(4)]
    e1 = [max(p[c] for p in pixels) for c in range(4)]
    # Quantise each 8-bit endpoint to (7-bit value, p-bit) exactly: v = (q << 1) | p.
    def q(chan_vals):
        return [(v >> 1) for v in chan_vals], [v & 1 for v in chan_vals]
    q0, p0 = q(e0)
    q1, p1 = q(e1)
    eff0 = [(q0[c] << 1) | p0[c] for c in range(4)]
    eff1 = [(q1[c] << 1) | p1[c] for c in range(4)]
    wtable = WEIGHTS4

    def nearest(px, a0, a1):
        best = 0
        best_d = 1 << 40
        for idx, wv in enumerate(wtable):
            d = 0
            for c in range(4):
                val = ((64 - wv) * a0[c] + wv * a1[c] + 32) >> 6
                d += (px[c] - val) ** 2
            if d < best_d:
                best_d = d
                best = idx
        return best

    idxs = [nearest(p, eff0, eff1) for p in pixels]
    if idxs[0] > 7:
        # Anchor pixel index MSB is implied zero: invert indices and swap endpoints.
        eff0, eff1 = eff1, eff0
        q0, q1 = q1, q0
        p0, p1 = p1, p0
        idxs = [15 - i for i in idxs]
        # Recompute nearest to stay consistent after endpoint swap.
        idxs = [nearest(p, eff0, eff1) for p in pixels]
        if idxs[0] > 7:
            idxs[0] = 7
    # Pack fields LSB-first: mode (7 bits, value 64), then R0,R1,G0,G1,B0,B1,A0,A1 (7 bits
    # each), p0,p1 (1 bit each), indices (pixel 0 has 3 bits, others 4).
    out = 64  # mode 6 prefix bits 0..6 => value 1<<6
    pos = 7

    def put(v, n):
        nonlocal out, pos
        out |= (v & ((1 << n) - 1)) << pos
        pos += n

    put(q0[0], 7)
    put(q1[0], 7)
    put(q0[1], 7)
    put(q1[1], 7)
    put(q0[2], 7)
    put(q1[2], 7)
    put(q0[3], 7)
    put(q1[3], 7)
    put(p0[0], 1)
    put(p1[0], 1)
    idxs[0] &= 0x7
    put(idxs[0], 3)
    for i in range(1, 16):
        put(idxs[i], 4)
    if pos != 128:
        raise SuiteError('The BC7 encoder produced a block of the wrong size.', 'bc_internal')
    return out.to_bytes(16, 'little')


def encode_block(fmt, pixels64):
    """Encode one 4x4 RGBA block (pixels64: 64 bytes, 16 RGBA pixels) to block bytes."""
    f = _fmt(fmt)
    if f in ENCODE_REFUSAL:
        raise SuiteError(ENCODE_REFUSAL[f], 'not_writable')
    pixels64 = bytes(pixels64)
    if len(pixels64) != 64:
        raise SuiteError('That block does not have 16 pixels.', 'bad_block')
    pixels = [tuple(pixels64[i * 4:i * 4 + 4]) for i in range(16)]
    if f == 'bc1':
        return _encode_bc1_color(pixels, always_4=False)
    if f == 'bc3':
        color = _encode_bc1_color(pixels, always_4=True)
        alpha = _encode_alpha_block([p[3] for p in pixels])
        return alpha + color
    if f == 'bc5':
        red = _encode_alpha_block([p[0] for p in pixels])
        green = _encode_alpha_block([p[1] for p in pixels])
        return red + green
    if f == 'bc7':
        return _encode_bc7_mode6(pixels)
    raise SuiteError(ENCODE_REFUSAL.get(f, 'Overtime has no encoder for that texture format.'),
                     'not_writable')


# --- whole-image decode/encode (tiled PS4 mips and linear DDS blocks) -------------------------------------------------
def _valid_dims(w, h):
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise SuiteError('That image has no pixels.', 'bad_image')
    return w, h


def _decode_blocks_into(fmt, data, w, h, *, linear):
    f = _fmt(fmt)
    w, h = _valid_dims(w, h)
    block_bytes = BLOCK_BYTES[f]
    data = bytes(data)
    bw = (w + 3) // 4
    bh = (h + 3) // 4
    px_size = 4
    out = bytearray(w * h * px_size)
    for by in range(bh):
        for bx in range(bw):
            if linear:
                off = linear_block_offset(bx, by, w, block_bytes)
            else:
                off = tiled_block_offset(bx, by, w, h, block_bytes)
            block = data[off:off + block_bytes]
            if len(block) < block_bytes:
                block = block + b'\x00' * (block_bytes - len(block))
            pixels = _decode_block_pixels(f, block)
            for py in range(4):
                y = by * 4 + py
                if y >= h:
                    continue
                for px in range(4):
                    x = bx * 4 + px
                    if x >= w:
                        continue
                    r, g, b, a = pixels[py * 4 + px]
                    o = (y * w + x) * 4
                    out[o] = r
                    out[o + 1] = g
                    out[o + 2] = b
                    out[o + 3] = a
    return bytes(out)


def decode_image(fmt, data, w, h):
    """Decode a PS4-tiled mip to RGBA bytes (w*h*4, row-major)."""
    f = _fmt(fmt)
    if f == 'bc6':
        _bc6_fallback()
    return _decode_blocks_into(f, data, w, h, linear=False)


def decode_linear(fmt, data, w, h):
    """Decode linear row-major BC blocks (DDS only) to RGBA bytes."""
    f = _fmt(fmt)
    if f == 'bc6':
        _bc6_fallback()
    return _decode_blocks_into(f, data, w, h, linear=True)


def region(alpha):
    """The cloth region a base colour sheet's alpha names (Hockey Modding Suite, JerseyStudio.Region: alpha is region / 7)."""
    return (alpha * 7 + 127) // 255


def _encode_bc7_mode4(pixels, regions):
    """One BC7 mode 4 block whose alpha is exact per region: endpoints 0 and 255, so its eight 3-bit steps are the eight
    regions. Colours get 5-bit endpoints and four steps."""
    ends = [[(v * 31 + 127) // 255 for v in (min(p[c] for p in pixels), max(p[c] for p in pixels))] for c in range(3)]
    low, high = ([(ends[c][e] << 3) | (ends[c][e] >> 2) for c in range(3)] for e in (0, 1))
    steps = [[((64 - w) * low[c] + w * high[c] + 32) >> 6 for c in range(3)] for w in WEIGHTS2]
    colour = [min(range(4), key=lambda i: sum((p[c] - steps[i][c]) ** 2 for c in range(3))) for p in pixels]
    alpha, a0, a1 = list(regions), 0, 63
    if colour[0] > 1:                       # pixel 0's top bit is not stored: swap the ends
        ends = [end[::-1] for end in ends]
        colour = [3 - i for i in colour]
    if alpha[0] > 3:
        alpha, a0, a1 = [7 - i for i in alpha], 63, 0
    out, pos = 1 << 4, 8                    # mode 4, no rotation, colour takes the 2-bit indices
    for value, bits in ([(v, 5) for end in ends for v in end] + [(a0, 6), (a1, 6)]
                        + [(v, 2 if i else 1) for i, v in enumerate(colour)]
                        + [(v, 3 if i else 2) for i, v in enumerate(alpha)]):
        out |= value << pos
        pos += bits
    return out.to_bytes(16, 'little')


def encode_keeping_alpha(fmt, rgba, old, w, h):
    """A mip of `rgba`'s colours that keeps the alpha of `old`, the same mip as the game has it. bc3: the alpha half of
    every block is copied, byte for byte. bc7: colour and alpha share a block, so every pixel keeps its cloth region, not
    its exact byte. bc1: solid, as the game has it. `rgba`'s own alpha is not used."""
    f = _fmt(fmt)
    if f == 'bc3':
        out = bytearray(encode_image(f, rgba, w, h))
        for at in range(0, len(out), 16):
            out[at:at + 8] = old[at:at + 8]
        return bytes(out)
    if f == 'bc1' and set(decode_image(f, old, w, h)[3::4]) == {255}:      # solid in the game: no map to keep
        solid = bytearray(rgba)
        solid[3::4] = b'\xff' * (len(solid) // 4)
        return encode_image(f, bytes(solid), w, h)
    if f != 'bc7':
        raise SuiteError('Overtime cannot keep the cloth map of this kind of picture, so nothing was changed.', 'not_writable')
    w, h = _valid_dims(w, h)
    out = bytearray(mip_bytes(w, h, 16))
    for by in range((h + 3) // 4):
        for bx in range((w + 3) // 4):
            at = tiled_block_offset(bx, by, w, h, 16)
            kept = [p[3] for p in _decode_bc7_block(old[at:at + 16])]
            new = _extract_pixels(rgba, w, h, bx, by)
            pixels = [(*new[i * 4:i * 4 + 3], kept[i]) for i in range(16)]
            regions = [region(a) for a in kept]
            block = _encode_bc7_mode6(pixels)
            if [region(p[3]) for p in _decode_bc7_block(block)] != regions:
                block = _encode_bc7_mode4(pixels, regions)
            out[at:at + 16] = block
    return bytes(out)


def _extract_pixels(rgba, w, h, bx, by):
    pixels = bytearray()
    for py in range(4):
        y = min(max(0, by * 4 + py), h - 1)
        for px in range(4):
            x = min(max(0, bx * 4 + px), w - 1)
            o = (y * w + x) * 4
            pixels.extend(rgba[o:o + 4])
    return bytes(pixels)


def _encode_blocks(fmt, rgba, w, h, *, linear):
    f = _fmt(fmt)
    if f in ENCODE_REFUSAL:
        raise SuiteError(ENCODE_REFUSAL[f], 'not_writable')
    w, h = _valid_dims(w, h)
    rgba = bytes(rgba)
    if len(rgba) != w * h * 4:
        raise SuiteError('That image data does not match its size.', 'bad_image')
    block_bytes = BLOCK_BYTES[f]
    bw = (w + 3) // 4
    bh = (h + 3) // 4
    if linear:
        out = bytearray(bw * bh * block_bytes)
    else:
        out = bytearray(mip_bytes(w, h, block_bytes))
    for by in range(bh):
        for bx in range(bw):
            block = encode_block(f, _extract_pixels(rgba, w, h, bx, by))
            if linear:
                off = linear_block_offset(bx, by, w, block_bytes)
            else:
                off = tiled_block_offset(bx, by, w, h, block_bytes)
            out[off:off + block_bytes] = block
    return bytes(out)


def encode_image(fmt, rgba, w, h):
    """Encode RGBA bytes to a PS4-tiled mip of exactly mip_bytes(w,h,block_bytes) bytes."""
    return _encode_blocks(fmt, rgba, w, h, linear=False)


def encode_linear(fmt, rgba, w, h):
    """Encode RGBA bytes to linear row-major BC blocks (DDS only)."""
    return _encode_blocks(fmt, rgba, w, h, linear=True)
