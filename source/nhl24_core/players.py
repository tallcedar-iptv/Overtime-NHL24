"""A player's card: what can be read and edited, with each field's range, and making a new player.

Field tags are NHL 19's (named in its schema) where NHL 24 kept them. For goalies that corrects four labels the roster
tool had matched by eye (stick high, five hole, rebounds, breakaway / vision / angles).
"""
import datetime

from . import overall as O
from . import world as W
from .errors import EditError
from .vendor.rostertool import eaattr, ovr_calc, xfdata

OVERALL = (40, 99)
AHL_LAST = 68               # the last club number of the NHL (1-32), the all-star teams and the AHL
ATTRIBUTE = (1, 99)
NUMBER = (1, 99)
HEIGHT = (54, 85)           # the game keeps inches - 54 in 5 bits
WEIGHT = (120, 375)         # pounds - 120 in 8 bits
BIRTH = ('1900-01-01', '2020-12-31')
LETTERS = {0: '', 1: 'C', 2: 'A'}
POTENTIAL = ('HIGH', 'MED', 'LOW')
POTENTIAL_VALUE = {'HIGH': 1, 'MED': 3, 'LOW': 5}
# the words under POTENTIAL on the card (hilals' model.py, read from the game)
ROLES = {'F': ('Unknown', 'Franchise', 'Elite', 'Top 6 F', 'Top 9 F', 'Bottom 6 F', 'AHL Top 6 F', 'AHL Bottom 6 F'),
         'D': ('Unknown', 'Franchise', 'Elite', 'Top 4 D', 'Top 6 D', '7th D', 'AHL Top 2 D'),
         'G': (None, 'Franchise', 'Elite', 'Starter', 'Fringe Starter', 'Backup')}
# playing styles (Overtime's faces.py)
TYPES = {1: ('DFD', 'Defensive defenceman'), 2: ('OFD', 'Offensive defenceman'), 3: ('END', 'Enforcer defenceman'),
         4: ('TWD', 'Two-way defenceman'), 5: ('GRN', 'Grinder'), 6: ('PLY', 'Playmaker'), 7: ('SNP', 'Sniper'),
         8: ('PWF', 'Power forward'), 9: ('TWF', 'Two-way forward'), 10: ('ENF', 'Enforcer')}
GOALIE_TYPES = {0: ('STD', 'Stand-up'), 1: ('HYB', 'Hybrid'), 2: ('BUT', 'Butterfly')}
TYPE_CHOICES = {'F': (5, 6, 7, 8, 9, 10), 'D': (1, 2, 3, 4), 'G': (0, 1, 2)}
COUNTRY = {'CAN': 0, 'USA': 14, 'DNK': 66, 'FIN': 67, 'NOR': 68, 'SWE': 69, 'BLR': 70, 'EST': 71, 'KAZ': 72, 'LVA': 74,
           'LTU': 75, 'RUS': 76, 'UKR': 77, 'AUT': 78, 'BEL': 79, 'HRV': 81, 'CZE': 82, 'GBR': 83, 'FRA': 84, 'DEU': 85,
           'HUN': 86, 'ITA': 87, 'NLD': 89, 'POL': 91, 'ROU': 92, 'SVK': 95, 'SVN': 96, 'CHE': 97, 'JPN': 109}

SKATER_CARD = (
    ('Puck Skills', (('deking', 'Deking'), ('handeye', 'Hand-Eye'), ('passing', 'Passing'),
                     ('puckControl', 'Puck Control'))),
    ('Shooting', (('slapshotAccuracy', 'Slap Shot Accuracy'), ('slapshotPower', 'Slap Shot Power'),
                  ('wristshotAccuracy', 'Wrist Shot Accuracy'), ('wristshotPower', 'Wrist Shot Power'))),
    ('Skating', (('acceleration', 'Acceleration'), ('agility', 'Agility'), ('balance', 'Balance'),
                 ('endurance', 'Endurance'), ('speed', 'Speed'))),
    ('Senses', (('discipline', 'Discipline'), ('offensiveAwareness', 'Offensive Awareness'), ('poise', 'Poise'))),
    ('Physical', (('aggression', 'Aggressiveness'), ('bodyChecking', 'Body Checking'), ('durability', 'Durability'),
                  ('fightingSkill', 'Fighting Skill'), ('strength', 'Strength'))),
    ('Defence', (('defensiveAwareness', 'Defensive Awareness'), ('faceoffs', 'Faceoffs'),
                 ('shotBlocking', 'Shot Blocking'), ('stickChecking', 'Stick Checking'))))
GOALIE_CARD = (
    ('High', (('glovesideHigh', 'Glove Side High'), ('sticksideHigh', 'Stick Side High'))),
    ('Low', (('glovesideLow', 'Glove Side Low'), ('sticksideLow', 'Stick Side Low'), ('fiveHole', 'Five Hole'))),
    ('Quickness', (('speed', 'Speed'), ('agility', 'Agility'), ('shotRecover', 'Shot Recovery'),
                   ('endurance', 'Endurance'))),
    ('Positioning', (('aggressiveness', 'Aggressiveness'), ('angles', 'Angles'), ('breakaway', 'Breakaway'),
                     ('vision', 'Vision'), ('poise', 'Poise'))),
    ('Rebound Control', (('reboundControl', 'Rebound Control'), ('durability', 'Durability'))),
    ('Puck Handling', (('passing', 'Passing'), ('pokeCheck', 'Poke Check'),
                       ('puckplayingFrequency', 'Puck Playing Frequency'))))
SKATER_TAGS = dict(eaattr.SKATER)
GOALIE_TAGS = {**eaattr.GOALIE, 'sticksideHigh': 'lIcv', 'fiveHole': 'RNMn', 'reboundControl': 'HKiS',
               'breakaway': 'quhN', 'vision': 'HXim', 'angles': 'Bgdf'}
# the summary ratings behind the card (skill_*): they follow the average change of the card's attributes
SKATER_BEHIND = ('VREL', 'rEzf', 'Ttmh', 'hzGi', 'sWRi', 'yqvu')
GOALIE_BEHIND = ('NSSF', 'vkBe', 'dhJI')

# a new player's record: nothing of the template's career, contract, beard and portrait
BLANK = ('fwFd', 'WlYF', 'mHoV', 'kKhd', 'zutv', 'CCKM', 'ROYS', 'ytAj', 'zQrx', 'SvcL', 'VpIM', 'FwSS', 'BXgY', 'DECd',
         'IhDG', 'AQdN', 'tmHg', 'oUIh', 'qgwv', 'NDxv', 'Upwy', 'tTfW', 'ccjU', 'vgWu', 'ofxH')
GENERIC_HEAD = 60000        # heads from here on are nobody's
HEADS = {'S': 60019, 'G': 60111}


def today():
    return datetime.date.today()


def card(group):
    return GOALIE_CARD if group == 'G' else SKATER_CARD


def tags(group):
    return GOALIE_TAGS if group == 'G' else SKATER_TAGS


def types(group):
    return {code: name for i in TYPE_CHOICES[group] for code, name in [(GOALIE_TYPES if group == 'G' else TYPES)[i]]}


def roles(group):
    return {i: word for i, word in enumerate(ROLES[group]) if word}


def potential(value):
    return 'HIGH' if value == 1 else 'MED' if 2 <= value <= 4 else 'LOW'


def birth(world, w):
    g = world.bio
    return f"{g(w, 'qFnd') + 1900:04d}-{min(12, g(w, 'JKLp') + 1):02d}-{g(w, 'Kswi') + 1:02d}"


def age(born, on=None):
    y, m, d = map(int, born.split('-'))
    now = on or today()
    return now.year - y - ((now.month, now.day) < (m, d))


def _date(text):
    try:
        ok = datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        raise EditError('The birth date must be a real date, year-month-day.') from None
    if not BIRTH[0] <= ok.isoformat() <= BIRTH[1]:
        raise EditError(f'The birth date must be between {BIRTH[0]} and {BIRTH[1]}.')
    return ok


def known_birth(born):
    """Whether `born` says when somebody was born: a real date, and not the blank 1900-01-01."""
    try:
        return datetime.date.fromisoformat(born).isoformat() > BIRTH[0]
    except (TypeError, ValueError):
        return False


def set_birth(world, w, text):
    d = _date(text)
    world.set_bio(w, 'qFnd', d.year - 1900)
    world.set_bio(w, 'JKLp', d.month - 1)
    world.set_bio(w, 'Kswi', d.day - 1)


# --- reading ---------------------------------------------------------------------------------------
def rights_club(world, w):
    """The NHL club that holds the NHL rights of a player who plays outside the NHL and the AHL (Detroit for Michael Hage
    in the OHL), or 0. On an NHL or AHL club the same field names the club he plays for or its parent, and the all-time
    teams are not today's players: 0 there, and for a free agent."""
    number, owner = world.club(w), world.bio(w, 'dbBW')
    if number == 0 or not 1 <= owner <= 32 or 1 <= number <= AHL_LAST or world.league(number).key == 'classic':
        return 0
    return owner


def row(world, w, on=None):
    """A PlayerRow. `on`: his roster row where it is not his club's (a national team's)."""
    g, number = world.bio, world.club(w)
    position, born = world.position(w), birth(world, w)
    group, mine = W.group(position), on or world.club_row(w)
    owner, rights = g(w, 'dbBW'), rights_club(world, w)
    d = {'id': w, 'first': world.first(w), 'last': world.last(w), 'name': world.name(w), 'number': g(w, 'sVRt'),
         'position': position, 'group': group, 'age': age(born), 'birth_year': int(born[:4]), 'type': '',
         'type_name': '', 'role': None, 'role_name': '', 'potential': '', 'overall': None,
         'letter': LETTERS.get(mine['mCcl'], '') if mine else '', 'hand': 'R' if g(w, 'GRkp') else 'L', 'team': number,
         'team_code': W.CODES.get(number, ''), 'team_name': world.team_name(number),
         'parent': '' if 1 <= number <= 32 else W.CODES.get(owner, ''),
         'rights': world.team_name(rights) if rights else '', 'dressed': bool(mine and mine['hSZj']),
         'rostered': mine is not None, 'gold': 0, 'silver': []}
    if w in world.rated:
        style = (GOALIE_TYPES if group == 'G' else TYPES).get(world.rating(w, 'QgFs'), ('', ''))
        role = world.rating(w, 'QoMA')
        gold, *silver = [world.rating(w, t) for t in world.ability_tags()]
        d.update(type=style[0], type_name=style[1], role=role, role_name=roles(group).get(role, f'Role {role}'),
                 potential=potential(world.rating(w, 'mBef')), overall=world.overall(w), gold=gold,
                 silver=[c for c in silver if c])
    return d


def abilities(group):
    codes = eaattr.GK_CODES if group == 'G' else eaattr.XF_CODES
    return [{'code': c, 'name': n, 'description': xfdata.entry(c)['description']} for c, n in
            sorted(codes.items(), key=lambda t: t[1])]


def _choices(d):
    return [{'value': v, 'label': n} for v, n in d.items()]


def fields(group):
    """The card's fields without values, in order."""
    positions = {'F': ('C', 'LW', 'RW'), 'D': ('LD', 'RD'), 'G': ('G',)}[group]

    def f(key, section, label, kind, **kw):
        return {'key': key, 'section': section, 'label': label, 'kind': kind, **kw}
    out = [f('first', 'bio', 'First name', 'text', max_bytes=24), f('last', 'bio', 'Last name', 'text', max_bytes=24),
           f('number', 'bio', 'Number', 'int', low=NUMBER[0], high=NUMBER[1]),
           f('position', 'bio', 'Position', 'choice', options=_choices({p: p for p in positions})),
           f('hand', 'bio', 'Catches' if group == 'G' else 'Shoots', 'choice', options=_choices({'L': 'Left', 'R': 'Right'})),
           f('birth', 'bio', 'Birth date', 'date', low=BIRTH[0], high=BIRTH[1]),
           f('height', 'bio', 'Height', 'int', low=HEIGHT[0], high=HEIGHT[1], unit='in'),
           f('weight', 'bio', 'Weight', 'int', low=WEIGHT[0], high=WEIGHT[1], unit='lb'),
           f('overall', 'card', 'Overall', 'int', low=OVERALL[0], high=OVERALL[1]),
           f('type', 'card', 'Type', 'choice', options=_choices(types(group))),
           f('role', 'card', 'Role', 'choice', options=_choices(roles(group))),
           f('potential', 'card', 'Potential', 'choice', options=_choices({p: p.title() for p in POTENTIAL})),
           f('letter', 'card', 'Letter', 'choice', options=_choices({'': 'None', 'C': 'C', 'A': 'A'}))]
    for title, names in card(group):
        out += [f(key, 'attributes', label, 'int', low=ATTRIBUTE[0], high=ATTRIBUTE[1], group=title) for key, label in names]
    return out


def values(world, w):
    """{field key: value} of a player with ratings."""
    d, group = row(world, w), world.group(w)
    out = {k: d[k] for k in ('first', 'last', 'number', 'position', 'hand', 'overall', 'type', 'role', 'potential', 'letter')}
    out.update(birth=birth(world, w), height=world.bio(w, 'ypBQ') + 54, weight=world.bio(w, 'sNZW') + 120)
    out.update({key: world.rating(w, tag) for key, tag in tags(group).items()})
    return out


def attrs_of(world, w):
    """His card attributes by key."""
    return {k: world.rating(w, t) for k, t in tags(world.group(w)).items()}


def franchise_overall(world, w, new=None):
    """The overall Franchise shows for him: the game works it out from the attributes (`new` overrides some)."""
    return O.value(O.kind_of(world.group(w)), {**attrs_of(world, w), **(new or {})})


def write_overall(world, w, target, movable=None, base=None, profile=None):
    """Write attributes that give `target` in Franchise, and the overall with them. Returns the overall achieved.
    This is the only place that writes the overall without writing it from attributes already on the card."""
    kind = O.kind_of(world.group(w))
    now = attrs_of(world, w)
    if movable is None:
        movable = O.default_movable(kind, world.position(w))
    attrs, achieved = O.solve(kind, {**now, **(base or {})}, target, movable=movable, profile=profile)
    set_attributes(world, w, {k: v for k, v in attrs.items() if v != now[k]})
    world.set_rating(w, 'hFLF', achieved)
    return achieved


def _for_overall(world, w, new=None):
    """Attributes as the legacy overall formula names them (it was fitted on the roster tool's goalie labels)."""
    group, new = world.group(w), new or {}
    by_tag = {tags(group)[k]: v for k, v in new.items()}
    return {k: by_tag.get(t, world.rating(w, t)) for k, t in (eaattr.GOALIE if group == 'G' else eaattr.SKATER).items()}


def legacy_overall_after(world, w, new):
    """Only for rating_refresh.py (not used by the app): the old `ovr_calc` delta. Franchise does not use it."""
    return ovr_calc.apply_delta(world.overall(w), world.position(w), _for_overall(world, w), _for_overall(world, w, new))


def overall_after(world, w, new):
    """His overall after setting the attributes in `new`: what Franchise works out from them."""
    return franchise_overall(world, w, new)


def overall_check(world, w, overall=None, new=None):
    """(what Franchise makes of his attributes, a sentence when the overall is far from it or None)"""
    derived = franchise_overall(world, w, new)
    shown = world.overall(w) if overall is None else overall
    off = f'Franchise will show about {derived}: the game works the overall out from the attributes.' \
        if abs(shown - derived) >= 2 else None
    return derived, off


LEGEND = 95            # a stored overall from here up, with the formula rounding to 99, is not touched


def franchise_check(world, ids=None):
    """Rated players whose stored overall is 2 or more from what Franchise works out from their attributes. Left out:
    a card the formula rounds to 99 (not a clamp: raw 98.7 and 98.9) while the stored overall is 95 or more (EA's legend cards, e.g. Lemieux and
    Gretzky): the formula was not fitted up there and nothing shows Franchise disagrees with EA. Needs an in-game check."""
    out = []
    for w in (sorted(world.rated) if ids is None else ids):
        if w not in world.rated:
            continue
        stored, franchise = world.overall(w), franchise_overall(world, w)
        if abs(stored - franchise) >= 2 and not (franchise >= O.MAX_OVR and stored >= LEGEND):
            out.append({'id': w, 'name': world.name(w), 'team': world.team_name(world.club(w)), 'stored': stored,
                        'franchise': franchise})
    return out


# --- editing ---------------------------------------------------------------------------------------
def _int(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise EditError(f'{label} must be a whole number from {low} to {high}.')
    return value


def _name(value, label):
    text = ' '.join(str(value or '').split())
    if not text or any(ord(c) < 32 for c in text):
        raise EditError(f'{label} is needed.')
    if len(text.encode('utf-8')) > 24:
        raise EditError(f'{label} is too long: the game keeps 24 letters, an accented letter counts as two.')
    return text


def set_attributes(world, w, new):
    """Write attributes; the summary ratings behind the card follow the average change."""
    group = world.group(w)
    change = [v - world.rating(w, tags(group)[k]) for k, v in new.items()]
    for k, v in new.items():
        world.set_rating(w, tags(group)[k], v)
    change = [c for c in change if c]
    if change:
        mean = sum(change) / len(change)
        for tag in GOALIE_BEHIND if group == 'G' else SKATER_BEHIND:
            world.set_rating(w, tag, max(1, min(99, round(world.rating(w, tag) + mean))))


def set_letter(world, w, letter):
    """Give or take a letter. A new C takes it from the captain. Returns the captain who lost it, or None."""
    mine = world.club_row(w)
    if mine is None:
        raise EditError(f'{world.name(w)} is on no club, so he wears no letter.')
    if letter and world.group(w) == 'G':
        raise EditError('A goalie wears no letter.')
    lost = None
    if letter:
        others = {p: r for p, r in world.members(world.club(w)).items() if p != w and r['mCcl']}
        if letter == 'C':
            lost = next((p for p, r in others.items() if r['mCcl'] == 1), None)
            if lost is not None:
                others.pop(lost)['mCcl'] = 0
        if len(others) >= 3:
            raise EditError(f'{world.team_name(world.club(w))} already has {len(others)} letters. Take one off first.')
    mine['mCcl'] = {'': 0, 'C': 1, 'A': 2}[letter]
    return lost


def edit(world, w, changes):
    """Write a card's changes. Returns [sentence] of what changed. Raises EditError."""
    if w not in world.rated:
        raise EditError(f'{world.name(w)} has no ratings in this roster, so he cannot be edited.')
    group, was = world.group(w), values(world, w)
    known = {f['key']: f for f in fields(group)}
    new = {}
    for key, value in changes.items():
        if key in ('gold', 'silver'):
            continue
        f = known.get(key)
        if f is None:
            raise EditError(f'A {"goalie" if group == "G" else "skater"} has no {key}.')
        if f['kind'] == 'int':
            value = _int(value, f['low'], f['high'], f['label'])
        elif f['kind'] == 'choice':
            if value not in [o['value'] for o in f['options']]:
                raise EditError(f"{f['label']}: {value!r} is not one of the choices.")
        elif f['kind'] == 'text':
            value = _name(value, f['label'])
        else:
            value = _date(value).isoformat()
        if value != was[key]:
            new[key] = value
    typed_attributes = any(k in tags(group) for k in new)      # then the overall follows them; the typed one is not written
    said = [f"{known[k]['label']} {_say(known[k], was[k])} -> {_say(known[k], v)}" for k, v in new.items()
            if not (k == 'overall' and typed_attributes)]
    if 'first' in new or 'last' in new:
        world.set_name(w, new.get('first'), new.get('last'))
    if 'number' in new:
        club = world.club(w)
        worn = world.worn(club, but=w).get(new['number']) if club else None
        if worn is not None:
            raise EditError(f"#{new['number']} is worn by {world.name(worn)}. Pick a free number.")
        world.set_number(w, new['number'])
    attributes = {k: v for k, v in new.items() if k in tags(group)}
    if attributes:
        set_attributes(world, w, attributes)
        before, after = was['overall'], franchise_overall(world, w)
        world.set_rating(w, 'hFLF', after)
        if before != after:
            said.append(f'Overall {before} -> {after}')
        if 'overall' in new and new['overall'] != after:
            said.append(f"The typed overall {new['overall']} would not hold in Franchise; it is {after} from these attributes")
    elif 'overall' in new:
        got = write_overall(world, w, new['overall'])
        said.append(f'Ratings moved to give overall {got}')
    if 'position' in new:
        world.set_bio(w, 'gkKW', W.POSITION_CODES[new['position']])
        world.set_bio(w, 'vjla', W.OLD_POSITIONS[new['position']])
    if 'hand' in new:
        world.set_bio(w, 'GRkp', int(new['hand'] == 'R'))
    if 'birth' in new:
        set_birth(world, w, new['birth'])
    if 'height' in new:
        world.set_bio(w, 'ypBQ', new['height'] - 54)
    if 'weight' in new:
        world.set_bio(w, 'sNZW', new['weight'] - 120)
    if 'type' in new:
        world.set_style(w, _style(group, new['type']))
    if 'role' in new:
        world.set_rating(w, 'QoMA', new['role'])
    if 'potential' in new:
        world.set_rating(w, 'mBef', POTENTIAL_VALUE[new['potential']])
    if 'letter' in new:
        lost = set_letter(world, w, new['letter'])
        if lost is not None:
            said.append(f'{world.name(lost)} no longer wears the C')
    if 'gold' in changes or 'silver' in changes:
        said += _set_abilities(world, w, changes)
    return said


def _say(f, value):
    if f['kind'] == 'choice':
        return next((o['label'] for o in f['options'] if o['value'] == value), value) or 'none'
    return value


def _style(group, code):
    return next(i for i in TYPE_CHOICES[group] if (GOALIE_TYPES if group == 'G' else TYPES)[i][0] == code)


def _set_abilities(world, w, changes):
    now = row(world, w)
    gold, silver = changes.get('gold', now['gold']) or 0, [c for c in changes.get('silver', now['silver']) if c]
    if (gold, silver) == (now['gold'], now['silver']):
        return []
    known = {a['code']: a['name'] for a in abilities(world.group(w))}
    codes = ([gold] if gold else []) + silver
    had = {now['gold'], *now['silver']}
    for c in codes:
        if c not in known and c not in had:
            raise EditError(f'{c} is not an ability this kind of player can have.')
    if len(set(codes)) != len(codes):
        raise EditError('The same ability is picked twice.')
    if len(silver) > len(eaattr.XF_SILVER):
        raise EditError(f'A player has at most {len(eaattr.XF_SILVER)} silver abilities.')
    for tag, c in zip(world.ability_tags(), [gold, *silver, *[0] * len(eaattr.XF_SILVER)]):
        world.set_rating(w, tag, c)
    names = [known.get(c, str(c)) for c in codes]
    return ['X-Factors: ' + (', '.join(names) if names else 'none')]


# --- new players -----------------------------------------------------------------------------------
def usual_role(group, overall):
    if group == 'G':
        return 2 if overall >= 88 else 3 if overall >= 80 else 4 if overall >= 72 else 5
    if group == 'D':
        return 2 if overall >= 88 else 3 if overall >= 78 else 4 if overall >= 70 else 5
    return 2 if overall >= 90 else 3 if overall >= 80 else 4 if overall >= 72 else 5


def usual_potential(years):
    return 'HIGH' if years <= 21 else 'MED' if years <= 25 else 'LOW'


def position_of(real):
    """The game's position of a player from a web list (C, L, R, D, G or F)."""
    p = real['position']
    if p == 'D':
        return 'RD' if real['hand'] == 'R' else 'LD'
    return {'L': 'LW', 'R': 'RW', 'F': 'C'}.get(p, p)


def create(world, spec):
    """Make a free agent from the most similar player of the game (body, equipment, balance of ratings). Returns his id."""
    position = spec.get('position')
    if position not in W.POSITION_CODES:
        raise EditError('Pick a position.')
    group = W.group(position)
    first, last = _name(spec.get('first'), 'First name'), _name(spec.get('last'), 'Last name')
    born = _date(spec.get('birth')).isoformat()
    overall = _int(spec.get('overall'), *OVERALL, 'Overall')
    hand = spec.get('hand') or 'L'
    template = min(world.templates(position), key=lambda t: (abs(t[0] - overall), t[1] != (hand == 'R'), t[2]), default=None)
    if template is None:
        raise EditError('This roster has nobody of that position to make a player from.')
    w = world.clone(template[2])
    for tag in BLANK:
        world.set_bio(w, tag, 0)
    world.set_bio(w, 'YKzW', 255)               # undrafted
    for tag in ('ywRO', 'dCnv'):                # a rookie
        world.set_bio(w, tag, 1)
    if world.bio(w, 'pPaD') < GENERIC_HEAD:     # never a real player's face
        for tag in ('pPaD', 'CbNl'):
            world.set_bio(w, tag, HEADS['G' if group == 'G' else 'S'])
    gear, at = world.gear_row(w)
    for tag in ('vwKT', 'DUUx'):                # what hilals' tool clears in a copied skater's equipment
        if tag in world.fields[gear]:
            world.put(gear, at, tag, 0)
    world.set_bio(w, 'dXSB', 0)
    world.set_bio(w, 'dbBW', 0)
    world.set_name(w, first, last)
    set_birth(world, w, born)
    world.set_bio(w, 'oENT', max(0, min(255, int(born[:4]) - 1881)))       # first signed: at 19
    world.set_birthplace(w, spec.get('birthplace') or '')
    if spec.get('country') in COUNTRY:
        world.set_bio(w, 'Lelh', COUNTRY[spec['country']])
    for tag in world.ability_tags():
        world.set_rating(w, tag, 0)
    write_overall(world, w, overall)
    world.set_rating(w, 'QoMA', usual_role(group, overall))
    world.set_rating(w, 'mBef', POTENTIAL_VALUE[usual_potential(age(born))])
    card = {k: spec[k] for k in ('hand', 'height', 'weight', 'type', 'role', 'potential', 'number')
            if spec.get(k) is not None}
    for k, (low, high) in (('height', HEIGHT), ('weight', WEIGHT)):
        if k in card and isinstance(card[k], int):
            card[k] = max(low, min(high, card[k]))
    edit(world, w, card)
    world.list_free(w)
    return w


def create_options():
    def span(t, **kw):
        return {'low': t[0], 'high': t[1], **kw}
    return {'positions': list(W.POSITION_CODES), 'hands': ['L', 'R'], 'potentials': list(POTENTIAL),
            'roles': {g: _choices(roles(g)) for g in 'FDG'}, 'types': {g: _choices(types(g)) for g in 'FDG'},
            'overall': span(OVERALL), 'height': span(HEIGHT, unit='in'), 'weight': span(WEIGHT, unit='lb'),
            'birth': span(BIRTH), 'number': span(NUMBER), 'name_max_bytes': 24}
