"""Stdlib image IO for the Centre Ice Suite port: PNG/DDS/BMP/TGA read, PNG/DDS write, resize and Canvas.

Headless and stdlib only (no Controller/Part/shell/window imports). Formats follow the Centre Ice
Modding Suite behaviour notes (stage 01 suite-formats-spec.md section 5) and the public PNG/DDS/BMP/TGA
format descriptions. JPEG/GIF/PSD input is refused with a plain message.
"""
import base64
import os
import struct
import zlib

from . import suite_bc
from .suite_common import SuiteError

PNG_SIG = b'\x89PNG\r\n\x1a\n'
DDS_MAGIC = 0x20534444  # 'DDS ' little-endian

PNG_UNSUPPORTED_MESSAGE = (
    'This PNG uses a format Overtime cannot read yet; save it as an 8-bit RGB or RGBA PNG and choose '
    'it again.'
)
TOO_LARGE_MESSAGE = 'This picture is too large to use as a texture replacement (it is {w}x{h}).'
MAX_PIXELS = 64_000_000
DEFAULT_MAX_SIDE = 8192
DEFAULT_MAX_BYTES = 64 * 1024 * 1024


def _unsupported_ext(ext):
    ext = (ext or 'this').strip('.').upper()
    return (f'Overtime cannot read {ext} pictures yet. Save it as PNG, DDS, BMP or TGA and choose '
            'it again.')


def _too_large(w, h):
    return SuiteError(TOO_LARGE_MESSAGE.format(w=int(w), h=int(h)), 'too_large')


def _check_dims(w, h, max_side):
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise SuiteError('This picture has no pixels.', 'bad_image')
    if max_side and (w > max_side or h > max_side):
        raise _too_large(w, h)
    if w * h > MAX_PIXELS:
        raise _too_large(w, h)


def _ext_from_bytes(data):
    if data.startswith(b'\xff\xd8'):
        return 'JPG'
    if data.startswith(b'GIF87a') or data.startswith(b'GIF89a'):
        return 'GIF'
    if data.startswith(b'8BPS'):
        return 'PSD'
    return 'this'


def _load_source(path_or_bytes, max_bytes):
    if isinstance(path_or_bytes, (bytes, bytearray, memoryview)):
        data = bytes(path_or_bytes)
        if len(data) > max_bytes:
            raise SuiteError('This picture is too large to use as a texture replacement.', 'too_large')
        return data, ''
    path = os.fspath(path_or_bytes)
    ext = os.path.splitext(path)[1].lstrip('.').upper()
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        raise SuiteError(f'The picture is not there: {path}.', 'missing') from exc
    if size > max_bytes:
        # Try to read just the header to report the dimensions plainly.
        with open(path, 'rb') as f:
            head = f.read(32)
        w = h = 0
        if head.startswith(PNG_SIG) and len(head) >= 24:
            w, h = struct.unpack('>II', head[16:24])
        elif head.startswith(b'BM') and len(head) >= 26:
            if len(head) >= 26:
                w = abs(struct.unpack('<i', head[18:22])[0])
                h = abs(struct.unpack('<i', head[22:26])[0])
        if w or h:
            raise _too_large(w, h)
        raise SuiteError('This picture is too large to use as a texture replacement.', 'too_large')
    with open(path, 'rb') as f:
        return f.read(), ext


def _png_read(data, max_side):
    if len(data) < 33:
        raise SuiteError(_unsupported_ext('PNG'), 'bad_image')
    pos = 8
    ihdr = None
    palette = None
    trns = None
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack('>I', data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        body_start = pos + 8
        body_end = body_start + length
        if body_end + 4 > len(data):
            raise SuiteError(_unsupported_ext('PNG'), 'bad_image')
        body = data[body_start:body_end]
        if ctype == b'IHDR':
            if len(body) != 13:
                raise SuiteError(_unsupported_ext('PNG'), 'bad_image')
            ihdr = body
        elif ctype == b'PLTE':
            palette = body
        elif ctype == b'tRNS':
            trns = body
        elif ctype == b'IDAT':
            idat.extend(body)
        elif ctype == b'IEND':
            break
        pos = body_end + 4
    if ihdr is None:
        raise SuiteError(_unsupported_ext('PNG'), 'bad_image')
    w, h, depth, colour, comp, filt, interlace = struct.unpack('>IIBBBBB', ihdr)
    if depth != 8 or colour not in (0, 2, 3, 4, 6) or comp != 0 or filt != 0 or interlace != 0:
        raise SuiteError(PNG_UNSUPPORTED_MESSAGE, 'png_format')
    _check_dims(w, h, max_side)
    if colour == 3 and not palette:
        raise SuiteError(_unsupported_ext('PNG'), 'bad_image')
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colour]
    stride = w * channels
    expected = (stride + 1) * h
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as exc:
        raise SuiteError(_unsupported_ext('PNG'), 'bad_image') from exc
    if len(raw) < expected:
        raise SuiteError(_unsupported_ext('PNG'), 'bad_image')
    raw = raw[:expected]
    # Unfilter: filters 0..4, bpp = channels.
    out = bytearray(h * stride)
    prev = bytes(stride)
    at = 0
    for y in range(h):
        ftype = raw[at]
        at += 1
        row = bytearray(raw[at:at + stride])
        at += stride
        if ftype == 1:
            for i in range(channels, stride):
                row[i] = (row[i] + row[i - channels]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = row[i - channels] if i >= channels else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = row[i - channels] if i >= channels else 0
                b = prev[i]
                c = prev[i - channels] if i >= channels else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                if pa <= pb and pa <= pc:
                    pr = a
                elif pb <= pc:
                    pr = b
                else:
                    pr = c
                row[i] = (row[i] + pr) & 0xFF
        elif ftype != 0:
            raise SuiteError(_unsupported_ext('PNG'), 'bad_image')
        out[y * stride:(y + 1) * stride] = row
        prev = bytes(row)
    rgba = bytearray(w * h * 4)
    if colour == 6:
        rgba[:] = out
    elif colour == 2:
        for i in range(w * h):
            rgba[i * 4:i * 4 + 3] = out[i * 3:i * 3 + 3]
            rgba[i * 4 + 3] = 255
    elif colour == 0:
        for i in range(w * h):
            v = out[i]
            rgba[i * 4] = rgba[i * 4 + 1] = rgba[i * 4 + 2] = v
            rgba[i * 4 + 3] = 255
    elif colour == 4:
        for i in range(w * h):
            v = out[i * 2]
            rgba[i * 4] = rgba[i * 4 + 1] = rgba[i * 4 + 2] = v
            rgba[i * 4 + 3] = out[i * 2 + 1]
    else:  # palette
        pal = [(palette[i], palette[i + 1], palette[i + 2]) for i in range(0, len(palette) - 2, 3)]
        alphas = list(trns or b'')
        for i in range(w * h):
            idx = out[i]
            if idx < len(pal):
                r, g, b = pal[idx]
            else:
                r = g = b = 0
            rgba[i * 4] = r
            rgba[i * 4 + 1] = g
            rgba[i * 4 + 2] = b
            rgba[i * 4 + 3] = alphas[idx] if idx < len(alphas) else 255
    return w, h, bytes(rgba)


def _dds_read(data, max_side):
    if len(data) < 128 or struct.unpack('<I', data[0:4])[0] != DDS_MAGIC:
        raise SuiteError(_unsupported_ext('DDS'), 'bad_image')
    height = struct.unpack('<i', data[12:16])[0]
    width = struct.unpack('<i', data[16:20])[0]
    if width < 1 or height < 1:
        raise SuiteError(_unsupported_ext('DDS'), 'bad_image')
    _check_dims(width, height, max_side)
    fourcc = data[84:88]
    if fourcc == b'DX10':
        if len(data) < 148:
            raise SuiteError(_unsupported_ext('DDS'), 'bad_image')
        dxgi = struct.unpack('<I', data[128:132])[0]
        payload_at = 148
        fmt = None
        if dxgi in (70, 71, 72):
            fmt = 'bc1'
        elif dxgi in (76, 77, 78):
            fmt = 'bc3'
        elif dxgi in (82, 83, 84):
            fmt = 'bc5'
        elif dxgi in (79, 80, 81):
            fmt = 'bc4'
        elif dxgi in (97, 98, 99):
            fmt = 'bc7'
        elif dxgi in (87, 88, 91, 93):
            fmt = 'bgra8'
        elif dxgi in (28, 29):
            fmt = 'rgba8'
        if fmt is None:
            raise SuiteError('This DDS file uses a format Overtime cannot read: DX10.', 'dds_format')
    else:
        payload_at = 128
        text = fourcc.decode('latin-1')
        if fourcc == b'DXT1':
            fmt = 'bc1'
        elif fourcc == b'DXT5':
            fmt = 'bc3'
        elif fourcc in (b'ATI2', b'BC5U'):
            fmt = 'bc5'
        elif fourcc in (b'ATI1', b'BC4U'):
            fmt = 'bc4'
        else:
            raise SuiteError(f'This DDS file uses a format Overtime cannot read: {text}.', 'dds_format')
    payload = data[payload_at:]
    if fmt in ('bgra8', 'rgba8'):
        need = width * height * 4
        if len(payload) < need:
            raise SuiteError(_unsupported_ext('DDS'), 'bad_image')
        if fmt == 'rgba8':
            return width, height, bytes(payload[:need])
        src = payload[:need]
        rgba = bytearray(need)
        for i in range(width * height):
            b, g, r, a = src[i * 4:i * 4 + 4]
            rgba[i * 4:i * 4 + 4] = bytes((r, g, b, a))
        return width, height, bytes(rgba)
    need = ((width + 3) // 4) * ((height + 3) // 4) * (8 if fmt in ('bc1', 'bc4') else 16)
    if len(payload) < need:
        raise SuiteError(_unsupported_ext('DDS'), 'bad_image')
    try:
        rgba = suite_bc.decode_linear(fmt, payload[:need], width, height)
    except SuiteError as exc:
        if exc.code == 'bc6':
            raise
        raise SuiteError(_unsupported_ext('DDS'), 'bad_image') from exc
    return width, height, rgba


def _bmp_read(data, max_side):
    if len(data) < 54 or data[0:2] != b'BM':
        raise SuiteError(_unsupported_ext('BMP'), 'bad_image')
    pixel_at = struct.unpack('<I', data[10:14])[0]
    dib = struct.unpack('<I', data[14:18])[0]
    if dib < 40:
        raise SuiteError(_unsupported_ext('BMP'), 'bad_image')
    width = struct.unpack('<i', data[18:22])[0]
    height_raw = struct.unpack('<i', data[22:26])[0]
    planes, bpp = struct.unpack('<HH', data[26:30])
    compression = struct.unpack('<I', data[30:34])[0]
    top_down = height_raw < 0
    height = abs(height_raw)
    if planes != 1 or bpp not in (24, 32) or compression != 0:
        raise SuiteError(_unsupported_ext('BMP'), 'bad_image')
    _check_dims(width, height, max_side)
    bytes_per = bpp // 8
    stride = ((width * bytes_per + 3) // 4) * 4
    need = pixel_at + stride * height
    if need > len(data):
        raise SuiteError(_unsupported_ext('BMP'), 'bad_image')
    rgba = bytearray(width * height * 4)
    for row in range(height):
        src_row = row if top_down else (height - 1 - row)
        base = pixel_at + src_row * stride
        for x in range(width):
            p = base + x * bytes_per
            b, g, r = data[p], data[p + 1], data[p + 2]
            a = data[p + 3] if bytes_per == 4 else 255
            o = (row * width + x) * 4
            rgba[o:o + 4] = bytes((r, g, b, a))
    return width, height, bytes(rgba)


def _tga_read(data, max_side):
    if len(data) < 18:
        raise SuiteError(_unsupported_ext('TGA'), 'bad_image')
    id_len = data[0]
    cmap_type = data[1]
    image_type = data[2]
    if cmap_type != 0 or image_type not in (2, 10):
        raise SuiteError(_unsupported_ext('TGA'), 'bad_image')
    width = struct.unpack('<H', data[12:14])[0]
    height = struct.unpack('<H', data[14:16])[0]
    bpp = data[16]
    desc = data[17]
    if bpp not in (24, 32):
        raise SuiteError(_unsupported_ext('TGA'), 'bad_image')
    _check_dims(width, height, max_side)
    bytes_per = bpp // 8
    at = 18 + id_len
    count = width * height
    pixels = bytearray()
    if image_type == 2:
        need = count * bytes_per
        if at + need > len(data):
            raise SuiteError(_unsupported_ext('TGA'), 'bad_image')
        pixels[:] = data[at:at + need]
    else:
        while len(pixels) < count * bytes_per:
            if at >= len(data):
                raise SuiteError(_unsupported_ext('TGA'), 'bad_image')
            head = data[at]
            at += 1
            n = (head & 0x7F) + 1
            if head & 0x80:
                if at + bytes_per > len(data):
                    raise SuiteError(_unsupported_ext('TGA'), 'bad_image')
                px = data[at:at + bytes_per]
                at += bytes_per
                pixels.extend(px * n)
            else:
                need = n * bytes_per
                if at + need > len(data):
                    raise SuiteError(_unsupported_ext('TGA'), 'bad_image')
                pixels.extend(data[at:at + need])
                at += need
        pixels = pixels[:count * bytes_per]
    top_down = bool(desc & 0x20)
    rgba = bytearray(count * 4)
    for row in range(height):
        src_row = row if top_down else (height - 1 - row)
        for x in range(width):
            p = (src_row * width + x) * bytes_per
            b, g, r = pixels[p], pixels[p + 1], pixels[p + 2]
            a = pixels[p + 3] if bytes_per == 4 else 255
            o = (row * width + x) * 4
            rgba[o:o + 4] = bytes((r, g, b, a))
    return width, height, bytes(rgba)


def read_image(path_or_bytes, *, max_side=DEFAULT_MAX_SIDE, max_bytes=DEFAULT_MAX_BYTES):
    """Read PNG/DDS/BMP/TGA into {'w','h','rgba'} (RGBA bytes, row-major)."""
    data, ext = _load_source(path_or_bytes, max_bytes)
    if data.startswith(PNG_SIG):
        w, h, rgba = _png_read(data, max_side)
        return {'w': w, 'h': h, 'rgba': rgba}
    if data.startswith(b'DDS '):
        w, h, rgba = _dds_read(data, max_side)
        return {'w': w, 'h': h, 'rgba': rgba}
    if data.startswith(b'BM'):
        w, h, rgba = _bmp_read(data, max_side)
        return {'w': w, 'h': h, 'rgba': rgba}
    # TGA has no magic; use extension when a path is given, else try the header shape.
    if ext in ('TGA',):
        w, h, rgba = _tga_read(data, max_side)
        return {'w': w, 'h': h, 'rgba': rgba}
    if ext in ('JPG', 'JPEG', 'GIF', 'PSD'):
        raise SuiteError(_unsupported_ext(ext), 'image_format')
    if ext in ('PNG', 'DDS', 'BMP'):
        raise SuiteError(_unsupported_ext(ext), 'bad_image')
    # Bytes with no extension: detect known refusals, otherwise try TGA shape.
    if _ext_from_bytes(data) != 'this':
        raise SuiteError(_unsupported_ext(_ext_from_bytes(data)), 'image_format')
    try:
        w, h, rgba = _tga_read(data, max_side)
        return {'w': w, 'h': h, 'rgba': rgba}
    except SuiteError:
        raise SuiteError(_unsupported_ext(ext or 'this'), 'image_format')



def read_replacement(path, *, max_side=DEFAULT_MAX_SIDE, max_bytes=DEFAULT_MAX_BYTES):
    """Load a user-picked replacement picture; missing files get the plain missing message."""
    path = os.fspath(path)
    if not os.path.isfile(path):
        raise SuiteError(f'The replacement picture is not there: {path}.', 'missing')
    return read_image(path, max_side=max_side, max_bytes=max_bytes)

def _chunk(ctype, payload):
    return (struct.pack('>I', len(payload)) + ctype + payload
            + struct.pack('>I', zlib.crc32(ctype + payload) & 0xFFFFFFFF))


def write_png(w, h, rgba):
    """8-bit RGBA PNG, filter 0 rows, zlib level 6."""
    w, h = int(w), int(h)
    rgba = bytes(rgba)
    if w < 1 or h < 1 or len(rgba) != w * h * 4:
        raise SuiteError('That image data does not match its size.', 'bad_image')
    stride = w * 4
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw.extend(rgba[y * stride:(y + 1) * stride])
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)
    return b''.join((
        PNG_SIG,
        _chunk(b'IHDR', ihdr),
        _chunk(b'IDAT', zlib.compress(bytes(raw), 6)),
        _chunk(b'IEND', b''),
    ))


def png_data_url(png_bytes):
    return 'data:image/png;base64,' + base64.b64encode(bytes(png_bytes)).decode('ascii')


def write_dds(fmt, w, h, data):
    """DDS helper (linear top mip only): DXT1/DXT5/ATI2/BC4U headers, DX10 for BC7."""
    w, h = int(w), int(h)
    data = bytes(data)
    fmt = str(fmt).lower()
    block = 8 if fmt in ('bc1', 'bc4') else 16
    need = ((w + 3) // 4) * ((h + 3) // 4) * block
    if w < 1 or h < 1 or len(data) != need:
        raise SuiteError('That image data does not match its size.', 'bad_image')
    header = bytearray(128)
    header[0:4] = b'DDS '
    struct.pack_into('<I', header, 4, 124)
    flags = 0x00081007  # CAPS | HEIGHT | WIDTH | PIXELFORMAT | LINEARSIZE
    struct.pack_into('<I', header, 8, flags)
    struct.pack_into('<I', header, 12, h)
    struct.pack_into('<I', header, 16, w)
    struct.pack_into('<I', header, 20, len(data))
    struct.pack_into('<I', header, 28, 1)  # mipMapCount
    struct.pack_into('<I', header, 76, 32)  # pixel format size
    if fmt == 'bc7':
        header[84:88] = b'DX10'
        struct.pack_into('<I', header, 80, 0x4)  # DDPF_FOURCC
        dx10 = bytearray(20)
        struct.pack_into('<I', dx10, 0, 98)  # DXGI_FORMAT_BC7_UNORM
        struct.pack_into('<I', dx10, 4, 3)   # D3D10_RESOURCE_DIMENSION_TEXTURE2D
        struct.pack_into('<I', dx10, 12, 1)  # arraySize
        return bytes(header) + bytes(dx10) + data
    fourcc = {'bc1': b'DXT1', 'bc3': b'DXT5', 'bc5': b'ATI2', 'bc4': b'BC4U'}.get(fmt)
    if fourcc is None:
        raise SuiteError(f'This DDS file uses a format Overtime cannot write: {fmt}.', 'dds_format')
    header[84:88] = fourcc
    struct.pack_into('<I', header, 80, 0x4)
    struct.pack_into('<I', header, 108, 0x1000)  # DDSCAPS_TEXTURE
    return bytes(header) + data


# --- resize helpers ---------------------------------------------------------------------------------------------------
def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def resize_nearest(rgba, sw, sh, dw, dh):
    sw, sh, dw, dh = int(sw), int(sh), int(dw), int(dh)
    src = bytes(rgba)
    if len(src) != sw * sh * 4:
        raise SuiteError('That image data does not match its size.', 'bad_image')
    out = bytearray(dw * dh * 4)
    for y in range(dh):
        sy = min(sh - 1, (y * sh) // dh)
        for x in range(dw):
            sx = min(sw - 1, (x * sw) // dw)
            sp = (sy * sw + sx) * 4
            dp = (y * dw + x) * 4
            out[dp:dp + 4] = src[sp:sp + 4]
    return bytes(out)


def resize_smooth(rgba, sw, sh, dw, dh):
    """Bilinear pixel-centre clamp (suite ResizeSmooth)."""
    sw, sh, dw, dh = int(sw), int(sh), int(dw), int(dh)
    src = bytes(rgba)
    if len(src) != sw * sh * 4:
        raise SuiteError('That image data does not match its size.', 'bad_image')
    if dw == sw and dh == sh:
        return src
    out = bytearray(dw * dh * 4)
    for y in range(dh):
        fy = ((y + 0.5) * sh / dh) - 0.5
        y0 = int(fy) if fy >= 0 else 0
        if fy < 0:
            y0 = 0
        if y0 > sh - 1:
            y0 = sh - 1
        y1 = min(y0 + 1, sh - 1)
        wy = fy - int(fy)
        if wy < 0:
            wy = 0.0
        if wy > 1.0:
            wy = 1.0
        for x in range(dw):
            fx = ((x + 0.5) * sw / dw) - 0.5
            x0 = int(fx) if fx >= 0 else 0
            if x0 > sw - 1:
                x0 = sw - 1
            x1 = min(x0 + 1, sw - 1)
            wx = fx - int(fx)
            if wx < 0:
                wx = 0.0
            if wx > 1.0:
                wx = 1.0
            p00 = (y0 * sw + x0) * 4
            p10 = (y0 * sw + x1) * 4
            p01 = (y1 * sw + x0) * 4
            p11 = (y1 * sw + x1) * 4
            dp = (y * dw + x) * 4
            for c in range(4):
                v00 = src[p00 + c]
                v10 = src[p10 + c]
                v01 = src[p01 + c]
                v11 = src[p11 + c]
                top = v00 * (1.0 - wx) + v10 * wx
                bot = v01 * (1.0 - wx) + v11 * wx
                val = top * (1.0 - wy) + bot * wy
                out[dp + c] = _clamp(int(val + 0.5), 0, 255)
    return bytes(out)


def halve(rgba, w, h):
    """2x2 box average (suite Halve); odd edges clamp to the last row/column."""
    w, h = int(w), int(h)
    src = bytes(rgba)
    if len(src) != w * h * 4:
        raise SuiteError('That image data does not match its size.', 'bad_image')
    w2, h2 = max(1, w // 2), max(1, h // 2)
    out = bytearray(w2 * h2 * 4)
    for y in range(h2):
        y0 = min(y * 2, h - 1)
        y1 = min(y * 2 + 1, h - 1)
        for x in range(w2):
            x0 = min(x * 2, w - 1)
            x1 = min(x * 2 + 1, w - 1)
            p00 = (y0 * w + x0) * 4
            p10 = (y0 * w + x1) * 4
            p01 = (y1 * w + x0) * 4
            p11 = (y1 * w + x1) * 4
            dp = (y * w2 + x) * 4
            for c in range(4):
                out[dp + c] = (src[p00 + c] + src[p10 + c] + src[p01 + c] + src[p11 + c] + 2) // 4
    return bytes(out), w2, h2


def schematic_scale(rgba, w, h, max_side):
    """Box-average downscale for previews: fit within max_side x max_side."""
    w, h, max_side = int(w), int(h), int(max_side)
    src = bytes(rgba)
    if len(src) != w * h * 4:
        raise SuiteError('That image data does not match its size.', 'bad_image')
    if max_side < 1:
        max_side = 1
    if max(w, h) <= max_side:
        return src, w, h
    if w >= h:
        dw = max_side
        dh = max(1, int(round(h * max_side / w)))
    else:
        dh = max_side
        dw = max(1, int(round(w * max_side / h)))
    if dw == w and dh == h:
        return src, w, h
    out = bytearray(dw * dh * 4)
    for y in range(dh):
        y0 = (y * h) // dh
        y1 = max(y0 + 1, ((y + 1) * h) // dh)
        if y1 > h:
            y1 = h
        for x in range(dw):
            x0 = (x * w) // dw
            x1 = max(x0 + 1, ((x + 1) * w) // dw)
            if x1 > w:
                x1 = w
            r = g = b = a = 0
            n = 0
            for sy in range(y0, y1):
                base = sy * w
                for sx in range(x0, x1):
                    p = (base + sx) * 4
                    r += src[p]
                    g += src[p + 1]
                    b += src[p + 2]
                    a += src[p + 3]
                    n += 1
            dp = (y * dw + x) * 4
            out[dp] = (r + n // 2) // n
            out[dp + 1] = (g + n // 2) // n
            out[dp + 2] = (b + n // 2) // n
            out[dp + 3] = (a + n // 2) // n
    return bytes(out), dw, dh


# --- 5x7 bitmap font (A-Z, 0-9 and . : - + / % space); missing chars are blank --------------------------------
_FONT = {
    'A': (0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    'B': (0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E),
    'C': (0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E),
    'D': (0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C),
    'E': (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F),
    'F': (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10),
    'G': (0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F),
    'H': (0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    'I': (0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    'J': (0x07, 0x02, 0x02, 0x02, 0x02, 0x12, 0x0C),
    'K': (0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11),
    'L': (0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F),
    'M': (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    'N': (0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11),
    'O': (0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    'P': (0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10),
    'Q': (0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D),
    'R': (0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11),
    'S': (0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E),
    'T': (0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    'U': (0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    'V': (0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04),
    'W': (0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11),
    'X': (0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11),
    'Y': (0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04),
    'Z': (0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F),
    '0': (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E),
    '1': (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    '2': (0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F),
    '3': (0x1E, 0x01, 0x01, 0x0E, 0x01, 0x01, 0x1E),
    '4': (0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02),
    '5': (0x1F, 0x10, 0x10, 0x1E, 0x01, 0x01, 0x1E),
    '6': (0x0E, 0x10, 0x10, 0x1E, 0x11, 0x11, 0x0E),
    '7': (0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08),
    '8': (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E),
    '9': (0x0E, 0x11, 0x11, 0x0F, 0x01, 0x01, 0x0E),
    '.': (0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C),
    ':': (0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x0C, 0x00),
    '-': (0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00),
    '+': (0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00),
    '/': (0x01, 0x01, 0x02, 0x04, 0x08, 0x10, 0x10),
    '%': (0x18, 0x19, 0x02, 0x04, 0x08, 0x13, 0x03),
    ' ': (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00),
}


class Canvas:
    """Tiny RGBA canvas for schematic previews and tests."""

    def __init__(self, w, h, bg=(0, 0, 0, 0)):
        self.w = int(w)
        self.h = int(h)
        if self.w < 1 or self.h < 1:
            raise SuiteError('That image data does not match its size.', 'bad_image')
        self.buf = bytearray(bytes(bg[:4]).ljust(4, b'\x00') * (self.w * self.h))

    def _blend(self, x, y, rgba):
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        r, g, b, a = (int(v) & 0xFF for v in rgba[:4])
        p = (y * self.w + x) * 4
        if a == 255:
            self.buf[p:p + 4] = bytes((r, g, b, a))
            return
        if a == 0:
            return
        for i, v in enumerate((r, g, b)):
            old = self.buf[p + i]
            self.buf[p + i] = (v * a + old * (255 - a) + 127) // 255
        old_a = self.buf[p + 3]
        self.buf[p + 3] = min(255, a + old_a * (255 - a) // 255)

    def rect(self, x, y, w, h, rgba):
        x, y, w, h = int(x), int(y), int(w), int(h)
        for yy in range(max(0, y), min(self.h, y + h)):
            for xx in range(max(0, x), min(self.w, x + w)):
                self._blend(xx, yy, rgba)
        return self

    def pixel(self, x, y, rgba):
        self._blend(int(x), int(y), rgba)
        return self

    def text(self, x, y, text, scale=1, rgba=(255, 255, 255, 255)):
        scale = max(1, int(scale))
        cx = int(x)
        cy = int(y)
        for ch in str(text).upper():
            glyph = _FONT.get(ch)
            if glyph is not None and ch != ' ':
                for gy, bits in enumerate(glyph):
                    for gx in range(5):
                        if bits & (1 << (4 - gx)):
                            self.rect(cx + gx * scale, cy + gy * scale, scale, scale, rgba)
            cx += 6 * scale
        return self

    def to_png(self):
        return write_png(self.w, self.h, bytes(self.buf))
