"""Small repairs of a scorebug style movie: it stays out of sight until the game has sent the teams, the Prime circle's power
play is laid out before it is needed, and the lines of the Prime opening badge stay below its logo.

The style movies start with the names AWAY and HOME and two default colours, and the game shows the scorebug before it sends
the real ones, so the player saw a wrong scorebug until the first draw. `hold` adds a few instructions to the movie's own
ScoreClock class: its outer layer starts hidden and is shown by the first team colours, team name or practice text. A movie
that does not look as expected is given back unchanged, and one that has the change already is left alone.

The Prime circle turns to show a power play. In the game its label and time are too high for the first moments each time a
penalty is called, and right by themselves by the cut to the puck drop camera. The clock text, which is always on screen,
is never wrong (why the game does this is not known). `steady` keeps the power play face like that: it is laid out once,
the time too, and is never hidden; while another face is up it lies very faint under the puck's opaque disc (fainter still
for words too large to fit under it); a penalty brings it to the top without squeezing the circle first, and at most the
time's words change then. Not seen in the game.

`redraw` is how 0.1.36 and 0.1.41 wrote the movie: a new label and the time drawn again when the face appeared. It is kept
so that those movies are still recognised.

`place` moves the opening badge's three lines below the logo's smile. The lines grow and shrink with the puck size, as the
logo does."""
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
JUMP, IFTRUE, GETLOCAL_2 = 0x10, 0x11, 0xd2
POP, DUP, GREATERTHAN = 0x29, 0x2a, 0xaf
PUSHBYTE, PUSHSHORT, PUSHDOUBLE, NEWARRAY, NEGATE, ADD, SUBTRACT, MULTIPLY, DIVIDE = (
    0x24, 0x25, 0x2f, 0x56, 0x90, 0xa0, 0xa1, 0xa2, 0xa3)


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
    if 'setFace' in methods and any(n == 'setChildIndex' for _at, _op, n in _instructions(abc, names, bodies[methods['setFace']])):
        return None                                      # the power play is steady: nothing to draw again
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


def _doubles(abc):
    r = _Reader(abc, 4)
    for _ in range(2):
        r.many(max(0, r.u30() - 1))
    count = max(0, r.u30() - 1)
    return [None] + [struct.unpack_from('<d', abc, r.at + 8 * i)[0] for i in range(count)]


def _instructions(abc, names, body):
    """[(offset, instruction, operand)]: the name for an instruction that has one, the value of a byte or a double."""
    doubles, rows = _doubles(abc), []
    for at, op, n in _code(abc, body):
        if op in (GETLEX, SETPROPERTY, GETPROPERTY, FINDPROPSTRICT, FINDPROPERTY, CALLPROPERTY, CALLPROPVOID):
            n = names[n]
        elif op == PUSHDOUBLE:
            n = round(doubles[n], 4)
        elif op == PUSHBYTE:
            n = abc[body[1] + at + 1]
        elif op not in (PUSHSTRING, NEWARRAY):
            n = None
        rows.append((at, op, n))
    return rows


def _find(rows, *want):
    """[start offset of each instruction of the only run that matches, then the offset after it]."""
    found = [i for i in range(len(rows) - len(want)) if [x[1:] for x in rows[i:i + len(want)]] == list(want)]
    if len(found) != 1:
        raise _Unexpected('instructions')
    return [x[0] for x in rows[found[0]:found[0] + len(want) + 1]]


def _indexes(abc, names, methods, bodies):
    """{name: multiname number} as the class's own instructions use it."""
    index = {}
    for number in methods.values():
        for _at, op, n in _code(abc, bodies[number]):
            if op in (GETLEX, SETPROPERTY, GETPROPERTY, FINDPROPSTRICT, FINDPROPERTY, CALLPROPERTY, CALLPROPVOID):
                index.setdefault(names[n], n)
    return index


def _with_strings(abc, wanted):
    """(the ABC, {text: its number}) with each of the texts in the string pool; added at the end of it when missing."""
    pool = _pool(abc)
    r = _Reader(abc, 4)
    for _ in range(2):
        r.many(max(0, r.u30() - 1))
    doubles = r.u30()
    r.at += 8 * max(0, doubles - 1)
    count_at = r.at
    count = r.u30()
    first = r.at
    for _ in range(max(0, count - 1)):
        size = r.u30()
        r.at += size
    missing = [text for text in wanted if text not in pool]
    new = b''.join(_u30(len(text.encode())) + text.encode() for text in missing)
    abc = abc[:count_at] + _u30(len(pool) + len(missing)) + abc[first:r.at] + new + abc[r.at:]
    pool = _pool(abc)
    return abc, {text: pool.index(text) for text in wanted}


def _number(value):
    return bytes([PUSHSHORT]) + _u30(value & 0xffffffff)


def _apply(abc, bodies, edits):
    """The ABC with {method number: (max stack needed, [(start, end, new bytes)])} put in."""
    out = bytearray(abc)
    for number, (stack, found) in sorted(edits.items(), key=lambda x: -bodies[x[0]][0]):
        length_at, code_at, code_end, has, caught = bodies[number]
        if caught or max(stack, has) > 127 or max(abc[length_at - 4:length_at]) > 127 or abc[length_at - 4] != has:
            raise _Unexpected('stack')
        code = _code(abc, bodies[number])
        if any(op == LOOKUPSWITCH for _at, op, _n in code):
            raise _Unexpected('switch')
        new = _moved(abc[code_at:code_end], sorted(found), [at for at, op, _n in code if _OPERANDS.get(op) == 'j'])
        out[code_at:code_end] = new
        out[length_at:code_at] = _u30(len(new))
        out[length_at - 4] = max(stack, has)
    return bytes(out)


def _place(abc):
    """The opening badge (buildShowFace): the three lines a little lower and sized with the puck."""
    names, methods, bodies = _parse(abc)
    if 'buildShowFace' not in methods:
        raise _Unexpected('methods')
    rows = _instructions(abc, names, bodies[methods['buildShowFace']])
    font = (GETLEX, 'FONT_HEAVY')
    if any([x[1:] for x in rows[i:i + 3]] == [font, (GETLEX, 'PUCK_R'), (PUSHSHORT, None)] for i in range(len(rows))):
        return None                                      # it has the change
    r, mul = (GETLEX, 'PUCK_R'), (MULTIPLY, None)
    lines = _find(rows, r, (NEGATE, None), (PUSHDOUBLE, 0.36), mul, r, (NEGATE, None), (PUSHDOUBLE, 0.02), mul,
                  r, (PUSHDOUBLE, 0.32), mul, (NEWARRAY, 3))
    size = _find(rows, font, (PUSHBYTE, 22), (GETLEX, 'L_SHOW'))
    index = _indexes(abc, names, methods, bodies)

    def puck(times, over):                               # PUCK_R * times / over
        return bytes([GETLEX]) + _u30(index['PUCK_R']) + _number(times) + bytes([MULTIPLY]) + _number(over) + bytes([DIVIDE])
    found = [(size[1], size[2], puck(22, 57)), (lines[0], lines[11], puck(-29, 100) + puck(5, 100) + puck(39, 100))]
    return _apply(abc, bodies, {methods['buildShowFace']: (8, found)})


def _steady(abc):
    """The power play face is always there and ready: buildPuck lays all of it out, the time too, and leaves it visible under
    the disc; setFace brings it to the top and puts it back; flipTo shows it without squeezing the circle first; drawPP only
    writes the time, when it is another one than is there."""
    abc, text = _with_strings(abc, ('pp', ' ', '10:00', '2:00'))
    names, methods, bodies = _parse(abc)
    if not all(name in methods for name in ('buildPuck', 'setFace', 'flipTo', 'runAction', 'drawPP', 'stopTweens')):
        raise _Unexpected('methods')
    built = _instructions(abc, names, bodies[methods['buildPuck']])
    face = _instructions(abc, names, bodies[methods['setFace']])
    flip = _instructions(abc, names, bodies[methods['flipTo']])
    if any(n == 'setChildIndex' for _at, _op, n in face):
        return None                                      # it has the change
    if any(n == '_ppLabel' for _at, _op, n in _instructions(abc, names, bodies[methods['runAction']])):
        raise _Unexpected('redrawn already')
    hidden = _find(built, (GETLEX, '_facePP'), (PUSHFALSE, None), (SETPROPERTY, 'visible'))
    added = _find(built, (GETLEX, '_puckFace'), (GETLEX, '_facePP'), (CALLPROPVOID, 'addChild'))
    shown = next((i for i, x in enumerate(face) if x[1:] == (GETLEX, '_facePP')), None)
    if shown is None or [x[1] for x in face[shown:shown + 5]] != [GETLEX, GETLOCAL_1, PUSHSTRING, EQUALS, SETPROPERTY] \
            or face[shown + 4][2] != 'visible':
        raise _Unexpected('setFace')
    start = _find(flip, (GETLEX, '_instant'))[0]
    drawn = _instructions(abc, names, bodies[methods['drawPP']])
    first = next((i for i, x in enumerate(drawn) if x[1:] == (GETLEX, '_ppTimeText')), None)
    ring = _find(drawn, (GETLEX, '_ppArc'), (GETPROPERTY, 'graphics'))[0]
    if first is None or [x[1:] for x in drawn[first:first + 4]] != [
            (GETLEX, '_ppTimeText'), (GETLEX, 'TextFieldAutoSize'), (GETPROPERTY, 'LEFT'), (SETPROPERTY, 'autoSize')]:
        raise _Unexpected('drawPP')
    index = _indexes(abc, names, methods, bodies)
    index.setdefault('setChildIndex', names.index('setChildIndex'))   # ScoreClock itself never calls it; the movie does
    # "text" is also the name of the class's own method: take the one the class writes a field's words with
    words = {n for number in methods.values() for _at, op, n in _code(abc, bodies[number]) if op == SETPROPERTY and names[n] == 'text'}
    if len(words) != 1:
        raise _Unexpected('text')
    index['text'] = words.pop()

    def string(value):
        return bytes([PUSHSTRING]) + _u30(text[value])
    pp = string('pp')

    def with_name(op, name, *more):
        return bytes([op]) + _u30(index[name]) + b''.join(_u30(n) for n in more)

    def get(name):
        return with_name(GETLEX, name)

    def jump(op, over):
        return bytes([op]) + len(over).to_bytes(3, 'little') + over

    def byte(value):
        return bytes([PUSHBYTE, value])

    def read(name, prop):
        return get(name) + with_name(GETPROPERTY, prop)

    def move(where):
        return get('_puckFace') + get('_facePP') + where + with_name(CALLPROPVOID, 'setChildIndex', 2)

    def write(value):                                    # setFieldText(_ppTimeText, value, C_TEXT)
        return (with_name(FINDPROPSTRICT, 'setFieldText') + get('_ppTimeText') + value + get('C_TEXT')
                + with_name(CALLPROPVOID, 'setFieldText', 3))
    faint = byte(1) + _number(256) + bytes([DIVIDE])      # the faintest a movie can hold
    dim = byte(1) + byte(32) + bytes([DIVIDE])

    # the whole layout of the time, once, in a field wide enough for the longest one
    laid = (write(string('10:00'))
            + with_name(FINDPROPSTRICT, 'roomy') + get('_ppTimeText') + get('S_PP_TIME') + with_name(CALLPROPVOID, 'roomy', 2)
            + get('_ppTimeText') + read('_ppTimeText', 'width') + bytes([NEGATE]) + byte(2) + bytes([DIVIDE]) + byte(2)
            + bytes([ADD]) + with_name(SETPROPERTY, 'x')
            + get('_ppTimeText') + get('PUCK_R') + byte(14) + bytes([MULTIPLY]) + byte(100) + bytes([DIVIDE])
            + with_name(FINDPROPSTRICT, 'capTop') + get('S_PP_TIME') + with_name(CALLPROPERTY, 'capTop', 1) + bytes([ADD])
            + with_name(SETPROPERTY, 'y'))

    def outside(clip, size, percent):
        """Whether the words reach out of the disc: half their width and their far edge against PUCK_R, all squared.
        The field is its words, 4 and 0.9 of the size wide; a capital reaches 0.35 of the size from the middle line."""
        half = (read(clip, 'width') + byte(4) + bytes([SUBTRACT]) + get(size) + byte(9) + bytes([MULTIPLY]) + byte(10)
                + bytes([DIVIDE, SUBTRACT]) + byte(2) + bytes([DIVIDE]))
        far = (get('PUCK_R') + byte(percent) + bytes([MULTIPLY]) + get(size) + byte(35) + bytes([MULTIPLY, ADD]) + byte(100)
               + bytes([DIVIDE]))
        return (half + bytes([DUP, MULTIPLY]) + far + bytes([DUP, MULTIPLY, ADD]) + get('PUCK_R') + get('PUCK_R')
                + bytes([MULTIPLY, GREATERTHAN]))
    # only words that reach out of the disc make the waiting face faint; mouseEnabled false remembers that
    hide = (get('_facePP') + bytes([PUSHFALSE]) + with_name(SETPROPERTY, 'mouseEnabled')
            + get('_facePP') + faint + with_name(SETPROPERTY, 'alpha'))
    second = outside('_ppTimeText', 'S_PP_TIME', 14)
    measure = (outside('_ppLabel', 'S_PP_LABEL', 30) + bytes([DUP]) + jump(IFTRUE, bytes([POP]) + second)
               + jump(IFFALSE, hide))
    ready = laid + get('_facePP') + dim + with_name(SETPROPERTY, 'alpha') + measure + write(string('2:00'))

    # Under the disc: 3 % and not solid, or the words show through the circle each time the scorebug fades in or out (a
    # see-through parent makes each layer see-through); not 0, which a player may skip. The faintest for words that reach out.
    under = (get('_facePP') + read('_facePP', 'mouseEnabled') + bytes([IFTRUE]) + (len(faint) + 4).to_bytes(3, 'little') + faint
             + jump(JUMP, dim) + with_name(SETPROPERTY, 'alpha') + move(byte(0)))
    top = (get('_facePP') + byte(1) + with_name(SETPROPERTY, 'alpha')
           + move(read('_puckFace', 'numChildren') + byte(1) + bytes([SUBTRACT])))
    # drawPP: if the field has other words than the time (none counts as a blank), write it
    written = (read('_ppTimeText', 'text') + get('_warnTime') + bytes([DUP]) + jump(IFTRUE, bytes([POP]) + string(' '))
               + jump(IFEQ, write(get('_warnTime'))))
    at_once = (with_name(FINDPROPSTRICT, 'stopTweens') + get('_puckFace') + with_name(CALLPROPVOID, 'stopTweens', 1)
               + get('_puckFace') + bytes([PUSHBYTE, 1]) + with_name(SETPROPERTY, 'scaleX')
               + with_name(FINDPROPERTY, '_nextFace') + bytes([PUSHNULL]) + with_name(SETPROPERTY, '_nextFace')
               + with_name(FINDPROPSTRICT, 'setFace') + bytes([GETLOCAL_1]) + with_name(CALLPROPVOID, 'setFace', 1)
               + bytes([RETURNVOID]))
    # flipTo(face, delay): the power play goes up at once unless it waits for the opening badge
    flip_new = bytes([GETLOCAL_1]) + pp + jump(IFNE, bytes([GETLOCAL_2]) + jump(IFTRUE, at_once))
    # if (face == 'pp') top else under: the branch skips the top part and the jump over the other one
    choose = (bytes([GETLOCAL_1]) + pp + bytes([IFNE]) + (len(top) + 4).to_bytes(3, 'little') + top + jump(JUMP, under))
    return _apply(abc, bodies, {
        methods['buildPuck']: (8, [(hidden[0], hidden[3], ready), (added[3], added[3], move(byte(0)))]),
        methods['drawPP']: (6, [(drawn[first][0], ring, written)]),
        methods['setFace']: (6, [(face[shown][0], face[shown + 5][0], choose)]),
        methods['flipTo']: (4, [(start, start, flip_new)])})


def _moved(code, edits, jumps):
    """The code with each (start, end, new bytes) put in, and every branch still reaching the instruction it reached."""
    def place_of(at):
        if any(start < at < end for start, end, _new in edits):
            raise _Unexpected('branch')
        return at + sum(len(new) - (end - start) for start, end, new in edits if end <= at and start < at)
    out = bytearray(code)
    for at in jumps:
        if any(start <= at < end for start, end, _new in edits):
            continue                                     # it goes with the instructions that are replaced
        there = at + 4 + int.from_bytes(code[at + 1:at + 4], 'little', signed=True)
        place_of(at)
        out[at + 1:at + 4] = (place_of(there) - place_of(at + 4)).to_bytes(3, 'little', signed=True)
    for start, end, new in reversed(edits):
        out[start:end] = new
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


def place(movie):
    return hold(movie, _place)


def steady(movie):
    return hold(movie, _steady)


def versions(movie):
    """The movie as each Overtime wrote it: as it is, held (0.1.35), redrawn after the turn (0.1.36), with the face repair
    too (0.1.41), and how it is written now: the power play steady instead of redrawn, and the badge's lines lower."""
    held = hold(movie)
    turned = hold(held, lambda abc: _redraw(abc, set_face=False))
    return movie, held, turned, redraw(held), place(steady(held))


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
