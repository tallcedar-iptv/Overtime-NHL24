"""Two small repairs of a scorebug style movie: it stays out of sight until the game has sent the teams, and the power play
in the Prime circle is drawn again once the circle has turned.

The style movies start with the names AWAY and HOME and two default colours, and the game shows the scorebug before it sends
the real ones, so the player saw a wrong scorebug until the first draw. `hold` adds a few instructions to the movie's own
ScoreClock class: its outer layer starts hidden and is shown by the first team colours, team name or practice text. A movie
that does not look as expected is given back unchanged, and one that has the change already is left alone.

The Prime circle turns to show a power play. Its label and time are placed while that side is still out of sight, and the game
then draws both about a line too high, until the penalty clock moves. `redraw` makes a new label and draws the time again when
the turn ends and when the power play face is shown without a turn, with the movie's own instructions for both."""
import struct
import zlib

CLASS = 'ScoreClock'
SHOW_AT_END = ('setAwayTeamName', 'setHomeTeamName', 'setPracticeText')
COLOUR = 'teamColorAway'
DO_ABC = 82
# operands of each instruction: u = u30, b = one byte, j = branch (3 bytes); lookupswitch is read by itself
_U = (0x04, 0x05, 0x06, 0x08, 0x25, 0x2c, 0x2d, 0x2e, 0x2f, 0x31, 0x40, 0x41, 0x42, 0x49, 0x53, 0x55, 0x56, 0x58, 0x59, 0x5a, 0x5d, 0x5e,
      0x5f, 0x60, 0x61, 0x62, 0x63, 0x65, 0x66, 0x68, 0x6a, 0x6c, 0x6d, 0x6e, 0x6f, 0x80, 0x86, 0x92, 0x94, 0xb2, 0xc2, 0xc3, 0xf0, 0xf1,
      0xf2)
_OPERANDS = {**{op: 'u' for op in _U}, **{op: 'uu' for op in (0x32, 0x43, 0x44, 0x45, 0x46, 0x4a, 0x4c, 0x4e, 0x4f)},
             **{op: 'j' for op in range(0x0c, 0x1b)}, 0x24: 'b', 0xef: 'bubu'}
LOOKUPSWITCH, PUSHNULL, PUSHTRUE, PUSHFALSE, RETURNVOID, GETLEX, SETPROPERTY, GETPROPERTY, IFEQ, IFNE, GETLOCAL_1 = (
    0x1b, 0x20, 0x26, 0x27, 0x47, 0x60, 0x61, 0x66, 0x13, 0x14, 0xd1)
PUSHSTRING, IFFALSE, FINDPROPSTRICT, FINDPROPERTY, CALLPROPERTY, CALLPROPVOID = 0x2c, 0x12, 0x5d, 0x5e, 0x46, 0x4f
EQUALS = 0xab


class _Unexpected(Exception):
    pass


class _Reader:
    def __init__(self, data, at=0):
        self.data, self.at = data, at

    def u8(self):
        self.at += 1
        return self.data[self.at - 1]

    def u30(self):
        value = 0
        for shift in range(0, 35, 7):
            byte = self.u8()
            value |= (byte & 127) << shift
            if byte < 128:
                break
        return value

    def many(self, count):
        return [self.u30() for _ in range(count)]


def _u30(value):
    out = bytearray()
    while value > 127:
        out.append(value & 127 | 128)
        value >>= 7
    return bytes(out + bytes([value]))


def _strings(r):
    out = ['']
    for _ in range(max(0, r.u30() - 1)):
        size = r.u30()
        out.append(r.data[r.at:r.at + size].decode('utf-8', 'replace'))
        r.at += size
    return out


def _names(r, strings):
    """The name part of each multiname."""
    out = ['']
    for _ in range(max(0, r.u30() - 1)):
        kind = r.u8()
        if kind in (0x07, 0x0d):
            r.u30()
            out.append(strings[r.u30()])
        elif kind in (0x0f, 0x10):
            out.append(strings[r.u30()])
        elif kind in (0x09, 0x0e):
            out.append(strings[r.u30()])
            r.u30()
        elif kind in (0x11, 0x12, 0x1b, 0x1c):
            if kind in (0x1b, 0x1c):
                r.u30()
            out.append('')
        elif kind == 0x1d:
            r.u30()
            r.many(r.u30())
            out.append('')
        else:
            raise _Unexpected('name kind')
    return out


def _traits(r, names):
    """{method name: method number}; everything else is only stepped over."""
    out = {}
    for _ in range(r.u30()):
        name, kind = names[r.u30()], r.u8()
        if kind & 15 in (0, 6):
            r.many(2)
            if r.u30():
                r.u8()
        else:
            _slot, number = r.many(2)
            if kind & 15 == 1:
                out[name] = number
        if kind & 64:
            r.many(r.u30())
    return out


def _parse(abc):
    """(multiname names, {method name: number} of the class, {number: (body start, code length at, code start, code end,
    max stack, exceptions)})."""
    r = _Reader(abc, 4)
    for _ in range(2):
        r.many(max(0, r.u30() - 1))
    doubles = r.u30()
    r.at += 8 * max(0, doubles - 1)
    strings = _strings(r)
    for _ in range(max(0, r.u30() - 1)):
        r.u8()
        r.u30()
    for _ in range(max(0, r.u30() - 1)):
        r.many(r.u30())
    names = _names(r, strings)
    for _ in range(r.u30()):
        params = r.u30()
        r.many(params + 2)
        flags = r.u8()
        if flags & 8:
            for _ in range(r.u30()):
                r.u30()
                r.u8()
        if flags & 128:
            r.many(params)
    for _ in range(r.u30()):
        r.u30()
        r.many(2 * r.u30())
    count, methods = r.u30(), {}
    for _ in range(count):
        name = names[r.u30()]
        r.u30()
        if r.u8() & 8:
            r.u30()
        r.many(r.u30())
        start = r.u30()
        found = _traits(r, names)
        if name == CLASS:
            methods = {**found, '': start}
    for _ in range(count):
        r.u30()
        _traits(r, names)
    for _ in range(r.u30()):
        r.u30()
        _traits(r, names)
    bodies = {}
    for _ in range(r.u30()):
        number, stack = r.many(2)
        r.many(3)
        length_at = r.at
        size = r.u30()
        code = r.at
        r.at += size
        caught = r.u30()
        r.many(5 * caught)
        _traits(r, names)
        bodies[number] = (length_at, code, code + size, stack, caught)
    if r.at != len(abc):
        raise _Unexpected('end')
    return names, methods, bodies


def _code(abc, body):
    """[(offset in the code, instruction, first operand)]."""
    _length_at, start, end, _stack, _caught = body
    r, out = _Reader(abc, start), []
    while r.at < end:
        at, op, first = r.at - start, r.u8(), None
        if op == LOOKUPSWITCH:
            r.at += 3
            cases = r.u30()
            r.at += 3 * (cases + 1)
        for kind in _OPERANDS.get(op, ''):
            if kind == 'u':
                value = r.u30()
                first = value if first is None else first
            else:
                r.at += 3 if kind == 'j' else 1
        out.append((at, op, first))
    if r.at != end:
        raise _Unexpected('code')
    return out


def _change(abc):
    names, methods, bodies = _parse(abc)
    if not all(name in methods for name in ('', 'init', *SHOW_AT_END)):
        raise _Unexpected('methods')
    start = bodies[methods['']]
    code = _code(abc, start)
    layer = {n for _at, op, n in code if op == GETLEX and names[n] == '_anchor'}
    visible = set()                                      # as the movie itself names it for the layer inside this one
    for number in methods.values():
        code = _code(abc, bodies[number])
        visible.update(c[2] for a, b, c in zip(code, code[1:], code[2:]) if a[1] == GETLEX and names[a[2]] == '_bug'
                       and b[1] in (PUSHTRUE, PUSHFALSE) and c[1] == SETPROPERTY and names[c[2]] == 'visible')
    if len(layer) != 1 or len(visible) != 1:
        raise _Unexpected('layer')

    def seen(on):
        return bytes([GETLEX]) + _u30(min(layer)) + bytes([PUSHTRUE if on else PUSHFALSE, SETPROPERTY]) + _u30(min(visible))
    if abc[start[1]:start[2]].endswith(seen(False) + bytes([RETURNVOID])):
        return None                                      # it has the change
    inserts = []
    for name in ('', *SHOW_AT_END):
        body = bodies[methods[name]]
        if _code(abc, body)[-1][1] != RETURNVOID:
            raise _Unexpected('last instruction')
        inserts.append((body, body[2] - 1, seen(bool(name))))    # a branch to the return now runs this first
    # init(teams, ...): "if (teams == null) return" comes first; then only a call that brings the colours shows the layer
    body = bodies[methods['init']]
    code = _code(abc, body)
    end = next((i for i, (_at, op, _n) in enumerate(code) if op == RETURNVOID), len(code))
    after = code[end + 1:end + 5]
    if [op for _at, op, _n in after] != [GETLOCAL_1, GETPROPERTY, PUSHNULL, IFEQ] or names[after[1][2]] != COLOUR or code[end - 1][1] != IFNE:
        raise _Unexpected('init')
    show = seen(True)
    first, branch = body[1] + after[0][0], body[1] + after[3][0]
    inserts.append((body, first, abc[first:branch] + bytes([IFEQ]) + len(show).to_bytes(3, 'little') + show))
    if any(body[3] < 2 or body[4] for body, _at, _new in inserts):
        raise _Unexpected('stack')
    out = bytearray(abc)
    for (length_at, code_at, code_end, _stack, _caught), at, new in sorted(inserts, key=lambda x: -x[1]):
        out[at:at] = new
        out[length_at:code_at] = _u30(code_end - code_at + len(new))
    return bytes(out)


def _pool(abc):
    r = _Reader(abc, 4)
    for _ in range(2):
        r.many(max(0, r.u30() - 1))
    doubles = r.u30()
    r.at += 8 * max(0, doubles - 1)
    return _strings(r)


def _redraw(abc, set_face=True):
    """flipMid's last tween ends with the action "drawPP"; runAction then runs the instructions buildPuck makes the label with and
    those updatePowerplayTime draws the time with. setFace('pp') also runs those same instructions when the power play face is
    shown without a turn (showClock, hideGoal, hideShootout, onAdded, warningChanged)."""
    names, methods, bodies = _parse(abc)
    required = ('flipMid', 'runAction', 'buildPuck', 'updatePowerplayTime')
    if set_face:
        required += ('setFace',)
    if not all(name in methods for name in required):
        raise _Unexpected('methods')
    action = _pool(abc).index('drawPP')
    pp_name = _pool(abc).index('pp') if set_face else 0

    def part(name):
        body = bodies[methods[name]]
        return body, [(at, op, names[n] if op in (GETLEX, SETPROPERTY, FINDPROPSTRICT, FINDPROPERTY, CALLPROPERTY, CALLPROPVOID) else n)
                      for at, op, n in _code(abc, body)]
    flip, code = part('flipMid')
    has_turn = (PUSHSTRING, action) in [(op, n) for _at, op, n in code]
    at = []
    if not has_turn:
        at = [a[0] for a, b in zip(code, code[1:]) if a[1] == PUSHNULL and b[1:] == (GETLEX, 'EASE_OUT')]
        if len(at) != 1:
            raise _Unexpected('flipMid')
    face, face_code = part('setFace') if set_face else (None, [])
    face_done = bool(set_face and any(x[1:] in ((FINDPROPSTRICT, 'isPowerPlay'), (CALLPROPERTY, 'isPowerPlay'))
                                      for x in face_code))
    if has_turn and (not set_face or face_done):
        return None                                      # it has the change
    if set_face and not face_done and (not face_code or face_code[-1][1] != RETURNVOID):
        raise _Unexpected('setFace')

    time, code = part('updatePowerplayTime')
    want = [(FINDPROPSTRICT, 'isPowerPlay'), (CALLPROPERTY, 'isPowerPlay'), (IFFALSE, None), (FINDPROPSTRICT, 'drawPP'),
            (CALLPROPVOID, 'drawPP'), (RETURNVOID, None)]
    if [x[1:] for x in code[-6:]] != want:
        raise _Unexpected('updatePowerplayTime')
    ask, draw = abc[time[1] + code[-6][0]:time[1] + code[-4][0]], abc[time[1] + code[-3][0]:time[2] - 1]

    puck, code = part('buildPuck')
    first = [i for i, x in enumerate(code) if x[1:] == (FINDPROPERTY, '_ppLabel')]
    last = [i for i, x in enumerate(code) if x[1:] == (GETLEX, '_ppLabel')]
    if len(first) != 1 or len(last) != 2 or code[last[1] - 1][1:] != (GETLEX, '_facePP') or code[last[1] + 1][1:] != (CALLPROPVOID, 'addChild'):
        raise _Unexpected('buildPuck')
    label = abc[puck[1] + code[first[0]][0]:puck[1] + code[last[1] + 2][0]]
    get = abc[puck[1] + code[last[1]][0]:puck[1] + code[last[1] + 1][0]]
    show = next(abc[puck[1] + b[0]:puck[1] + c[0]] for a, b, c in zip(code, code[1:], code[2:])
                if a[1] == PUSHFALSE and b[1:] == (SETPROPERTY, 'visible'))

    def jump(op, over):
        return bytes([op]) + len(over).to_bytes(3, 'little') + over
    todo = ask + jump(IFFALSE, get + bytes([PUSHFALSE]) + show + label + draw)       # the old label goes out of sight
    run = None
    if not has_turn:
        run, rcode = part('runAction')
        if rcode[-1][1] != RETURNVOID or run[4] or flip[4] or puck[3] > 127 or max(abc[run[0] - 4:run[0]]) > 127 \
                or abc[run[0] - 4] != run[3]:
            raise _Unexpected('runAction')
    if set_face and not face_done:
        if face[4] or puck[3] > 127 or max(abc[face[0] - 4:face[0]]) > 127 or abc[face[0] - 4] != face[3]:
            raise _Unexpected('setFace')
    key = bytes([PUSHSTRING]) + _u30(action)
    inserts = []
    if not has_turn:
        inserts += [(flip, flip[1] + at[0], 1, key),
                    (run, run[2] - 1, 0, bytes([GETLOCAL_1]) + key + jump(IFNE, todo))]
    if set_face and not face_done:
        face_block = (bytes([GETLOCAL_1, PUSHSTRING]) + _u30(pp_name) + bytes([EQUALS])
                      + jump(IFFALSE, todo))
        inserts.append((face, face[2] - 1, 0, face_block))
    out = bytearray(abc)
    if not has_turn:
        out[run[0] - 4] = max(run[3], puck[3])
    if set_face and not face_done:
        out[face[0] - 4] = max(face[3], puck[3])
    for (length_at, code_at, code_end, _stack, _caught), at_pos, gone, new in sorted(inserts, key=lambda x: -x[1]):
        out[at_pos:at_pos + gone] = new
        out[length_at:code_at] = _u30(code_end - code_at + len(new) - gone)
    return bytes(out)


def _hold_body(body, change=None):
    r = _Reader(body)
    at = (5 + (body[0] >> 3) * 4 + 7) // 8 + 4
    while at + 2 <= len(body):
        head, = struct.unpack_from('<H', body, at)
        size, data = head & 63, at + 2
        if size == 63:
            size, = struct.unpack_from('<I', body, data)
            data += 4
        if head >> 6 == DO_ABC:
            r.at = body.index(0, data + 4) + 1
            changed = (change or _change)(body[r.at:data + size])
            if changed is None:
                return None
            new = body[data:r.at] + changed
            return body[:at] + struct.pack('<HI', DO_ABC << 6 | 63, len(new)) + new + body[data + size:]
        if not head >> 6:
            break
        at = data + size
    raise _Unexpected('no code')


def redraw(movie):
    return hold(movie, _redraw)


def versions(movie):
    """The movie as each Overtime wrote it: as it is, held (0.1.35), redrawn after the turn (0.1.36), and with the face
    repair too, which is how it is written now."""
    held = hold(movie)
    turned = hold(held, lambda abc: _redraw(abc, set_face=False))
    return movie, held, turned, redraw(held)


def hold(movie, change=None):
    """The movie with the change, or the same bytes when it has it already or is not one of the known kind."""
    from .suite_scorebug import unpack_movie
    from .suite_common import SuiteError
    try:
        header, body = unpack_movie(movie)
        new = _hold_body(body, change)
    except (SuiteError, _Unexpected, IndexError, KeyError, ValueError, struct.error):
        return movie
    if new is None:
        return movie
    header = header[:4] + struct.pack('<I', len(header) + len(new))
    return header + (zlib.compress(new, 9) if header[:1] == b'C' else new)
