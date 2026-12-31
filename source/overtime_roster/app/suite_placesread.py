"""The reading half of suite_places (what the Studio and a helper need, nothing that writes): the limits of moved name and
numbers, and how much of a jersey's sheet one centimetre on the player is, from its 3D model."""
from array import array

from . import suite_jersey3d
from .suite_common import SuiteError

SPOTS = ('name', 'number_back')
LETTERING = 'lettering-with-places.png'
LIMITS = {'nameDown': (-6, 10), 'numberDown': (-6, 10), 'closer': (0, 0.4), 'nameCloser': (0, 0.4)}
MSG_MODEL = 'Overtime could not find the back of this jersey in its 3D model, so nothing was changed.'


def back_parts(index, slot):
    """The jersey's 3D model as [{pos, uv, idx}] number arrays."""
    model = suite_jersey3d.JERSEY_MODEL.format(make=str(slot).split('/')[-3])
    out = []
    for part in suite_jersey3d.read_model(index, model):
        got = {}
        for key, kind in (('pos', 'f'), ('uv', 'f'), ('idx', 'I')):
            got[key] = array(kind, part[key].tobytes())
        out.append(got)
    return out


def _slope(parts, u, v):
    """How many metres the cloth goes up for one sheet height downwards, at the point (u, v) of the sheet."""
    found = []
    for part in parts:
        pos, uv, idx = part['pos'], part['uv'], part['idx']
        for t in range(0, len(idx) - 2, 3):
            a, b, c = idx[t], idx[t + 1], idx[t + 2]
            u1, v1, u2, v2 = uv[2 * b] - uv[2 * a], uv[2 * b + 1] - uv[2 * a + 1], uv[2 * c] - uv[2 * a], uv[2 * c + 1] - uv[2 * a + 1]
            det = u1 * v2 - u2 * v1
            if abs(det) < 1e-12:
                continue
            du, dv = u - uv[2 * a], v - uv[2 * a + 1]
            s, r = (du * v2 - u2 * dv) / det, (u1 * dv - du * v1) / det
            if s < -1e-6 or r < -1e-6 or s + r > 1 + 1e-6:
                continue
            h1, h2 = pos[3 * b + 1] - pos[3 * a + 1], pos[3 * c + 1] - pos[3 * a + 1]
            found.append((h2 * u1 - h1 * u2) / det)
    if not found:
        return 0.0
    found.sort()
    return found[len(found) // 2]


def per_cm(index, slot, places):
    """{spot: how much of the sheet's height (with its sign, v from the top) is one cm up on the player}. places: read()'s."""
    try:
        parts = back_parts(index, slot)
    except (SuiteError, OSError, KeyError, TypeError, ValueError, IndexError) as exc:
        raise SuiteError(MSG_MODEL, 'places_model') from exc
    out = {}
    for spot, got in places.items():
        slope = _slope(parts, got['tx'], 1 - got['ty'])
        if not 0.2 <= abs(slope) <= 20:                 # a jersey's sheet is one to a few metres high
            raise SuiteError(MSG_MODEL, 'places_model')
        out[spot] = 1 / (slope * 100)
    return out
