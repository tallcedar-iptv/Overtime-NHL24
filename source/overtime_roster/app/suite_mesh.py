"""NHL 24 models (the MeshSet resource of a mesh), read far enough to draw one level of detail. Read only, stdlib only.

Follows Sonku's Hockey Modding Suite, Core/MeshSet.cs (its NHL 24 layout). In the resource: six i64 level offsets from 0x20.
A level: section count +8, i64 sections offset +0x0C, index format +0x54 (33 = 16 bit), index bytes +0x58, vertex bytes +0x5C,
geometry chunk +0x60, inline offset +0x70 (all ones: the geometry is in the chunk). A section is 0xE0 bytes: i64 name offset
+8, stride +0x1E, triangles +0x20, first index +0x24, vertex start in bytes +0x28, vertices +0x2C, and from +0x4C 16 elements
(usage, format, two bytes) and their 16 u16 sizes. Each element is its own run: all positions, then all of the next one.
The vertex buffer comes first, the index buffer follows it.

Every offset and count comes from a file, so each is checked before it is used: damaged data gives a SuiteError.
"""
import array
import math
import struct
import sys

from .suite_common import SuiteError, guid_le

DAMAGED = 'This model is damaged and cannot be shown.'
NO_CHUNK = 0xFFFFFFFF
LEVELS, SECTION, ELEMENTS = 6, 0xE0, 16
MAX_SECTIONS, MAX_VERTICES, MAX_TRIANGLES, MAX_NAME = 64, 200_000, 400_000, 256        # of one level together
POSITION, NORMAL, UV = 1, 6, 0x21
FORMATS = {2: ('f', 2), 3: ('f', 3), 4: ('f', 4), 6: ('e', 2), 8: ('e', 4)}             # floats and half floats


def _need(ok):
    if not ok:
        raise SuiteError(DAMAGED, 'mesh_damaged')


def _unpack(fmt, data, at):
    _need(0 <= at <= len(data) - struct.calcsize(fmt))
    return struct.unpack_from(fmt, data, at)


def _level(res, lod):
    _need(0 <= lod < LEVELS)
    at, = _unpack('<q', res, 0x20 + 8 * lod)
    _need(0 < at <= len(res) - 0x74)
    return at


def chunk_guid(res, lod=0):
    """The chunk that holds the level's geometry, or '' when it is in the resource itself."""
    at = _level(res, lod)
    return guid_le(res[at + 0x60:at + 0x70]) if _unpack('<I', res, at + 0x70)[0] == NO_CHUNK else ''


def geometry_bytes(res, lod=0):
    """How many bytes of the level's chunk (or inline data) are used."""
    return sum(_unpack('<2I', res, _level(res, lod) + 0x58))


def read_level(res, *, chunk=None, meta=b'', lod=0):
    """[{'name', 'pos': array f x 3, 'nrm': array f x 3, 'uv': array f x 2, 'idx': array I}] of the sections that are drawn
    with a material of their own: named mat_*, with positions and UVs. meta: the resource's 16 bytes (where inline geometry
    starts)."""
    at = _level(res, lod)
    count, first = _unpack('<Iq', res, at + 8)
    wide, index_bytes, vertex_bytes = _unpack('<3I', res, at + 0x54)
    inline, = _unpack('<I', res, at + 0x70)
    _need(count <= MAX_SECTIONS)
    if inline == NO_CHUNK:
        _need(chunk is not None)
        geo, start = chunk, 0
    else:
        geo, start = res, _unpack('<I', meta, 0)[0] + inline
    _need(start + vertex_bytes + index_bytes <= len(geo))
    out, vertices, triangles = [], 0, 0
    for i in range(count):
        sec = first + i * SECTION
        name_at, = _unpack('<q', res, sec + 8)
        stride, = _unpack('<B', res, sec + 0x1E)
        tris, first_index, vertex_at, verts = _unpack('<4I', res, sec + 0x20)
        name = _name(res, name_at)
        if not (stride and tris and verts) or not name.startswith('mat_'):
            continue
        vertices, triangles = vertices + verts, triangles + tris
        _need(vertices <= MAX_VERTICES and triangles <= MAX_TRIANGLES)
        found, run = {}, vertex_at
        for e in range(ELEMENTS):
            usage, fmt = _unpack('<2B', res, sec + 0x4C + e * 4)
            size, = _unpack('<H', res, sec + 0x4C + ELEMENTS * 4 + e * 2)
            if not usage and not size:
                break
            found.setdefault(usage, (run, fmt, size))
            run += size * verts
            _need(run <= vertex_bytes)
        pos, uv = (_vectors(geo, start, found.get(u), verts, n) for u, n in ((POSITION, 3), (UV, 2)))
        if pos is None or uv is None:
            continue
        idx = _indices(geo, start + vertex_bytes, index_bytes, first_index, tris * 3, 2 if wide == 33 else 4)
        _need(max(idx) < verts)
        nrm = _vectors(geo, start, found.get(NORMAL), verts, 3)
        out.append({'name': name, 'pos': pos, 'uv': uv, 'idx': idx, 'nrm': smooth_normals(pos, idx) if nrm is None else nrm})
    return out


def _name(res, at):
    if not 0 < at < len(res):
        return ''
    end = res.find(b'\0', at, at + MAX_NAME)
    return bytes(res[at:end]).decode('utf-8', 'replace') if end >= 0 else ''


def _vectors(geo, start, element, count, parts):
    """The first `parts` numbers of every vertex, or None when the element is not there or not in floats."""
    if element is None or element[1] not in FORMATS:
        return None
    at, fmt, size = element
    code, stored = FORMATS[fmt]
    width = struct.calcsize(code)
    if stored < parts:
        return None
    _need(size >= stored * width and size % width == 0)
    each = size // width
    flat = struct.unpack_from(f'<{count * each}{code}', geo, start + at)
    out = array.array('f', bytes(count * parts * 4))
    for k in range(parts):
        out[k::parts] = array.array('f', flat[k::each])
    _need(all(map(math.isfinite, out)))
    return out


def _indices(geo, start, total, first, count, width):
    _need((first + count) * width <= total)
    out = array.array('H' if width == 2 else 'I')
    out.frombytes(geo[start + first * width:start + (first + count) * width])
    if sys.byteorder != 'little':
        out.byteswap()
    return array.array('I', out)


def smooth_normals(pos, idx):
    """Normals from the triangles, for a mesh that keeps its own packed. Vertices at one place share theirs, so the seams of
    the picture do not show as creases."""
    places, same = {}, []
    for v in range(0, len(pos), 3):
        same.append(places.setdefault((round(pos[v], 4), round(pos[v + 1], 4), round(pos[v + 2], 4)), len(places)))
    total = [[0.0, 0.0, 0.0] for _ in places]
    for t in range(0, len(idx), 3):
        a, b, c = idx[t], idx[t + 1], idx[t + 2]
        ax, ay, az = pos[a * 3:a * 3 + 3]
        bx, by, bz = pos[b * 3:b * 3 + 3]
        cx, cy, cz = pos[c * 3:c * 3 + 3]
        ux, uy, uz, wx, wy, wz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
        nx, ny, nz = uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx
        for v in (a, b, c):
            n = total[same[v]]
            n[0] += nx
            n[1] += ny
            n[2] += nz
    for n in total:
        size = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
        n[:] = (n[0] / size, n[1] / size, n[2] / size) if 0 < size < math.inf else (0.0, 0.0, 1.0)
    return array.array('f', [x for place in same for x in total[place]])
