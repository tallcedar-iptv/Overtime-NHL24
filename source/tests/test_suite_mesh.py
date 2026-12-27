"""Reading models (suite_mesh). Every mesh here is made up in this file."""
import array
import random
import struct
import uuid

import pytest

from overtime_roster.app import suite_mesh
from overtime_roster.app.suite_common import SuiteError

GUID = '12345678-9abc-def0-1122-334455667788'
SQUARE = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
FACES = [0, 1, 2, 2, 1, 3]


def section(name='mat_cloth', points=SQUARE, faces=FACES, normals=True, uv=True, half=False):
    return {'name': name, 'points': points, 'faces': faces, 'normals': normals, 'uv': uv, 'half': half}


def make_mesh(sections, wide=False, inline=False, guid=GUID):
    """(resource, chunk, meta) of a mesh with one level: the header, the level at 0x100, its sections, the names."""
    level, first = 0x100, 0x200
    head = bytearray(first + len(sections) * suite_mesh.SECTION)
    vertices, indices, code = bytearray(), bytearray(), '<I' if wide else '<H'
    names = bytearray()
    for i, s in enumerate(sections):
        at, n = first + i * suite_mesh.SECTION, len(s['points'])
        struct.pack_into('<q', head, at + 8, len(head) + len(names))
        names += s['name'].encode() + b'\0'
        head[at + 0x1E] = 32
        struct.pack_into('<4I', head, at + 0x20, len(s['faces']) // 3, len(indices) // struct.calcsize(code), len(vertices), n)
        runs = [(1, 8, 8, struct.pack(f'<{n * 4}e', *[x for p in s['points'] for x in (*p, 1)])) if s['half']
                else (1, 3, 12, struct.pack(f'<{n * 3}f', *[x for p in s['points'] for x in p]))]
        if s['normals']:
            runs.append((6, 8, 8, struct.pack('<4e', 0, 0, 1, 0) * n))
        runs.append((7, 0x0D, 4, bytes(4 * n)))                     # one the reader does not know
        if s['uv']:
            runs.append((0x21, 6, 4, b''.join(struct.pack('<2e', p[0], p[1]) for p in s['points'])))
        for e, (usage, fmt, size, data) in enumerate(runs):
            struct.pack_into('<2B', head, at + 0x4C + e * 4, usage, fmt)
            struct.pack_into('<H', head, at + 0x4C + 64 + e * 2, size)
            vertices += data
        indices += b''.join(struct.pack(code, f) for f in s['faces'])
    struct.pack_into('<q', head, 0x20, level)
    struct.pack_into('<Iq', head, level + 8, len(sections), first)
    struct.pack_into('<3I', head, level + 0x54, 47 if wide else 33, len(indices), len(vertices))
    head[level + 0x60:level + 0x70] = uuid.UUID(guid).bytes_le
    struct.pack_into('<I', head, level + 0x70, 0 if inline else suite_mesh.NO_CHUNK)
    res, geometry = bytes(head + names), bytes(vertices + indices)
    return (res + geometry + b'tail', None, struct.pack('<4I', len(res), 0, 0, 0)) if inline else (res, geometry, bytes(16))


def read(made, **kw):
    res, chunk, meta = made
    return suite_mesh.read_level(res, chunk=chunk, meta=meta, **kw)


@pytest.mark.parametrize('wide', [False, True])
@pytest.mark.parametrize('inline', [False, True])
@pytest.mark.parametrize('half', [False, True])
def test_a_mesh_in_a_chunk_or_inline(wide, inline, half):
    made = make_mesh([section(half=half), section('mat_two', SQUARE[:3], [0, 1, 2], half=half)], wide, inline)
    assert suite_mesh.chunk_guid(made[0]) == ('' if inline else GUID)
    one, two = read(made)
    assert (one['name'], two['name']) == ('mat_cloth', 'mat_two')
    assert list(one['pos']) == [x for p in SQUARE for x in p] and list(one['idx']) == FACES
    assert list(one['uv']) == [x for p in SQUARE for x in p[:2]] and list(one['nrm']) == [0, 0, 1] * 4
    assert list(two['pos']) == [x for p in SQUARE[:3] for x in p] and list(two['idx']) == [0, 1, 2]
    if not inline:
        assert suite_mesh.geometry_bytes(made[0]) == len(made[1])


def test_only_sections_with_a_material_and_uvs_are_drawn():
    assert [s['name'] for s in read(make_mesh([section('shadow'), section('mat_a', uv=False), section('mat_b')]))] == ['mat_b']


def test_normals_are_made_when_the_mesh_has_none():
    # two squares that meet at an edge without sharing vertices, as at a seam of the picture: one normal for both sides
    points = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0), (1, 0, -1), (1, 1, 0), (1, 1, -1)]
    nrm = read(make_mesh([section(points=points, faces=FACES + [f + 4 for f in FACES], normals=False)]))[0]['nrm']
    assert list(nrm[:3]) == [0, 0, 1] and list(nrm[15:18]) == [1, 0, 0]
    assert nrm[3:6] == nrm[12:15] and nrm[3] > 0.4 and nrm[5] > 0.4
    assert list(suite_mesh.smooth_normals(array.array('f', [0] * 9), array.array('I', [0, 1, 2]))) == [0, 0, 1] * 3


def patched(at, fmt, *values):
    res, chunk, meta = make_mesh([section()])
    res = bytearray(res)
    struct.pack_into(fmt, res, at, *values)
    return bytes(res), chunk, meta


LEVEL, SEC = 0x100, 0x200
BROKEN = {
    'no level': patched(0x20, '<q', 0), 'level outside': patched(0x20, '<q', 1 << 40), 'level before the start': patched(0x20, '<q', -8),
    'too many sections': patched(LEVEL + 8, '<I', 1 << 30), 'sections outside': patched(LEVEL + 12, '<q', 1 << 50),
    'more vertex bytes than the chunk': patched(LEVEL + 0x5C, '<I', 0xFFFFFFF0), 'more index bytes': patched(LEVEL + 0x58, '<I', 1 << 31),
    'too many triangles': patched(SEC + 0x20, '<I', 1 << 31), 'first index outside': patched(SEC + 0x24, '<I', 1 << 31),
    'vertices outside': patched(SEC + 0x28, '<I', 1 << 31), 'too many vertices': patched(SEC + 0x2C, '<I', 1 << 31),
    'an index past the vertices': patched(SEC + 0x2C, '<I', 2), 'an element too small for its format': patched(SEC + 0x4C + 64, '<H', 4),
    'an odd element size': patched(SEC + 0x4C + 64, '<H', 13), 'short resource': (b'\0' * 40, b'', b''), 'empty': (b'', b'', b''),
    'inline without a start': (*patched(LEVEL + 0x70, '<I', 0)[:2], b''), 'no chunk': (make_mesh([section()])[0], None, bytes(16)),
}


@pytest.mark.parametrize('why', BROKEN)
def test_damaged_meshes_are_refused(why):
    with pytest.raises(SuiteError, match='damaged'):
        read(BROKEN[why])


def test_numbers_that_are_none_are_refused():
    res, chunk, meta = make_mesh([section()])
    with pytest.raises(SuiteError, match='damaged'):
        read((res, struct.pack('<f', float('nan')) + chunk[4:], meta))


def test_any_damage_gives_an_answer_or_a_suite_error():
    rng, made = random.Random(24), [make_mesh([section(), section('mat_b', normals=False)], inline=i) for i in (False, True)]
    for n in range(3000):
        res, chunk, meta = made[n % 2]
        res = bytearray(res)
        for _ in range(rng.randrange(1, 6)):
            res[rng.choice((rng.randrange(len(res)), rng.randrange(0x100, 0x174), rng.randrange(0x200, 0x2B0)))] = rng.choice((0, 1, 255, rng.randrange(256)))
        try:
            for part in read((bytes(res[:rng.choice((len(res), rng.randrange(len(res))))]), chunk, meta)):
                assert max(part['idx']) * 3 < len(part['pos']) == len(part['nrm'])
            suite_mesh.chunk_guid(bytes(res))
        except SuiteError:
            pass
