"""Time-shift: put a 2026-27 roster on NHL 24's fixed 2023-24 calendar, so the game's ages, draft years and draft
classes match the real season.

Why a shift at all. NHL 24's Franchise starts in 2023-24 and its calendar cannot be changed (CHANGELOG 0.1.23). The
roster update and the prospects update write *real* birth dates, so on the game calendar every real player is three
years younger than he really is, players drafted in the real 2024-2026 drafts carry draft years in the game's future,
and the real 2027 class (which 0.1.23 already writes into the game's 2024 draft, `YKzW=124`) shows up at 15 and 16.
Shifting every date-dependent field back by the same number of years fixes all three at once:

- birth date (`qFnd`/`JKLp`/`Kswi`): in-game age = real age;
- draft year (`YKzW`) of drafted players: years since the draft stay real, nobody is "drafted in the future";
- `oENT` (the year a player first signed: a year or two after the draft, or 19 years after birth on a new player);
- `GKKz`, the year a player can leave as a free agent (on the stock roster: birth year + 27 for those born January to
  June, + 28 for the rest, or sooner after seven seasons);
- the draft classes of the prospects update are already on the game calendar (2027 -> 2024 ... 2031 -> 2028) and are
  left alone, so the two never double-shift.

The offset. It is the prospects update's draft mapping (real 2027 class -> game 2024 = 3) and comes from there alone,
so draft ages and birth dates cannot disagree. It changes when the dataset's target class does, not with the date.

Idempotent without a marker in the save. The offset a roster is on is *measured*, not stored: real players with known
birth dates are found in the roster by name and month/day, and the year difference is how far that row is shifted. The
roster's calendar is the one the well-known NHL players are on (`ANCHORS`: they are on every full roster, and players
added later cannot outvote them). A plan only moves each row from where it is to where it should be, so a second run
plans nothing, the app's undo (which restores bytes) needs no bookkeeping, and `plan(world, 0)` takes a roster back to
the real calendar. A row that is measured on its own (a prospect added later with a real birth date) is moved by its
own amount, so a mixed roster is repaired, not shifted twice.

Fail closed. A plan with any value outside the save's limits (`players.BIRTH`, the 8-bit year fields) is blocked and
names every player; nothing is written. A roster whose offset cannot be measured (fewer than three references, or
references that disagree) is refused unless the caller says which calendar it is on.

Callers own saving, undo and backups, as with the prospects update; `apply_to_roster` wraps it in the app's undo step.
"""
from __future__ import annotations

import calendar
import collections
import copy
import datetime as _dt

from . import players, prospect_update, update
from .errors import EditError

GAME_SEASON_START = 2023            # NHL 24 Franchise: 2023-24, fixed
GAME_DATE = _dt.date(2023, 10, 10)  # opening night of the game's first season: in-game ages in reports
MAX_OFFSET = 10
MIN_REFERENCES = 3
AGREEMENT = 2 / 3                    # share of the references that must be on one calendar
UNDRAFTED = 255
BIRTH_TAGS = ('qFnd', 'JKLp', 'Kswi')
DRAFT_YEAR = 'YKzW'
AGE_YEAR = 'GKKz'                   # free-agency year - 1900
SIGNED_YEAR = 'oENT'                # first signed - 1900
DRAFTED_BY = ('vgWu', 'ccjU', 'tTfW')   # draft team / round / pick: all 0 on an undrafted prospect
YEAR_FIELD = (1920, 2100)           # a year field is only moved when it holds a plausible year
# Born before this: a historical player (the all-time teams go back to 1900, the first year the save can hold). Never
# moved, either way. The stock roster has nobody born 1922-1924, so a shift of 3 never carries anyone across.
HISTORIC_BEFORE = '1922-01-01'
MADE_IDS = 40000                    # a new player's id is above this (World.clone); the stock juniors' are not

# Well-known NHL players and their birth dates: enough references to measure a roster's offset even with no
# prospects in it. A wrong date here cannot move anybody: a reference counts only where name and month/day agree,
# and the roster's offset is the agreed value of all references.
ANCHORS = (
    ('Connor', 'McDavid', '1997-01-13'), ('Sidney', 'Crosby', '1987-08-07'), ('Alex', 'Ovechkin', '1985-09-17'),
    ('Nathan', 'MacKinnon', '1995-09-01'), ('Auston', 'Matthews', '1997-09-17'), ('Leon', 'Draisaitl', '1995-10-27'),
    ('Nikita', 'Kucherov', '1993-06-17'), ('Cale', 'Makar', '1998-10-30'), ('Quinn', 'Hughes', '1999-10-14'),
    ('David', 'Pastrnak', '1996-05-25'), ('Connor', 'Bedard', '2005-07-17'), ('Jack', 'Hughes', '2001-05-14'),
    ('Victor', 'Hedman', '1990-12-18'), ('Steven', 'Stamkos', '1990-02-07'), ('Artemi', 'Panarin', '1991-10-30'),
    ('Andrei', 'Vasilevskiy', '1994-07-25'), ('Igor', 'Shesterkin', '1995-12-30'), ('Mitch', 'Marner', '1997-05-05'),
    ('Kirill', 'Kaprizov', '1997-04-26'), ('Mikko', 'Rantanen', '1996-10-29'), ('Brady', 'Tkachuk', '1999-09-16'),
    ('Matthew', 'Tkachuk', '1997-12-11'), ('Rasmus', 'Dahlin', '2000-04-13'), ('Connor', 'Hellebuyck', '1993-05-19'),
    ('Macklin', 'Celebrini', '2006-06-13'), ('Anze', 'Kopitar', '1987-08-24'), ('Evgeni', 'Malkin', '1986-07-31'),
    ('Brad', 'Marchand', '1988-05-11'), ('Roman', 'Josi', '1990-06-01'), ('Jack', 'Eichel', '1996-10-28'),
    ('Jason', 'Robertson', '1999-07-22'), ('Adam', 'Fox', '1998-02-17'),
)


# --- the calendar --------------------------------------------------------------------------------------------------
def draft_offset(dataset=None):
    """The prospects update's draft mapping as an offset: real target class - game draft year (2027 - 2024 = 3)."""
    scope = (dataset or {}).get('scope') or {}
    target = int(scope.get('target_draft_year') or 2027)
    return target - prospect_update.GAME_TARGET_DRAFT_YEAR


def default_offset(today=None, dataset=None):
    """The offset a roster is shifted by: the draft mapping, whatever the day (`today` is accepted and not used)."""
    return draft_offset(dataset)


def shift_date(text, years):
    """`text` moved by whole years; 29 February lands on the 28th in a year without one."""
    d = _dt.date.fromisoformat(text)
    year = d.year + years
    try:
        return d.replace(year=year).isoformat()
    except ValueError:
        return d.replace(year=year, day=28).isoformat()


def age_on(born, on):
    y, m, d = map(int, born.split('-'))
    return on.year - y - ((on.month, on.day) < (m, d))


# --- references: whom we know the real birth date of ---------------------------------------------------------------
def references(dataset=None, extra=(), anchors=True):
    """[{'first','last','birth','source'}]: the anchors, every prospect of `dataset` (the bundled seed when None) with
    an exact birth date, and `extra` (dicts or (first, last, birth) tuples) — e.g. a roster update's source list."""
    out = []
    if anchors:
        out += [{'first': f, 'last': l, 'birth': b, 'source': 'anchor'} for f, l, b in ANCHORS]
    if dataset is not False:
        if dataset is None:
            from . import prospect_data
            dataset = prospect_data.load_dataset()
        for p in dataset.get('prospects', []):
            ident = p.get('identity') or {}
            birth = ident.get('birth_date') or ''
            if len(birth) != 10 or not ident.get('name'):
                continue
            first, last = prospect_update._ident_names(ident)      # as the update writes him
            out.append({'first': first, 'last': last, 'birth': birth, 'source': 'prospect',
                        'prospect_id': p.get('prospect_id')})
    for item in extra or ():
        if isinstance(item, dict):
            out.append({'source': 'extra', **item})
        else:
            f, l, b = item
            out.append({'first': f, 'last': l, 'birth': b, 'source': 'extra'})
    return [r for r in out if len(str(r.get('birth') or '')) == 10]


def source_references(data):
    """The NHL and AHL lists a roster update has read, as references."""
    out = []
    for part in ('nhl', 'ahl'):
        for rows in ((data or {}).get(part) or {}).values():
            out += [{'first': p['first'], 'last': p['last'], 'birth': p['birth'], 'source': 'roster'}
                    for p in rows if len(p.get('birth') or '') == 10]
    return out


def _month_days(born):
    m, d = int(born[5:7]), int(born[8:10])
    return [(m, d), (2, 29)] if (m, d) == (2, 28) else [(m, d)]


def detect(world, refs):
    """Measure how far each referenced row is shifted. Returns {'offset', 'rows', 'births', 'votes', 'matched', 'odd',
    'agreement', 'prospect_rows', 'younger', 'reason'}: `rows` maps player id -> years (real year - stored year) and
    `births` the real birth dates it was found by; `younger` has the ids of those stored younger than a reference; `offset` is the roster's agreed value or None with a `reason`. The vote is the
    anchors' when there are enough of them, else every reference's; `odd` lists the voters not on the usual value."""
    index = collections.defaultdict(list)
    for r in refs:
        index[(update.norm(r['last']), int(r['birth'][5:7]), int(r['birth'][8:10]))].append(r)
    rows, births, prospect_rows, anchor_rows, seeded, younger = {}, {}, set(), set(), {}, set()
    for w in world.named():
        try:
            born = players.birth(world, w)
            year = int(born[:4])
        except (ValueError, KeyError, TypeError):
            continue
        last, first = update.norm(world.last(w)), update.norm(world.first(w))
        found, hits = set(), []
        for m, d in _month_days(born):
            for r in index.get((last, m, d), ()):
                if not update.same_first(first, update.norm(r['first'])):
                    continue
                k = int(r['birth'][:4]) - year
                if 0 <= k <= MAX_OFFSET:
                    found.add(k)
                    hits.append(r)
                elif k < 0:
                    younger.add(w)
        if len(found) == 1:
            rows[w] = found.pop()
            births[w] = {r['birth'] for r in hits}
            if any(r['source'] == 'prospect' for r in hits):
                prospect_rows.add(w)
                seeded[w] = {r['birth'] for r in hits if r['source'] == 'prospect'}
            if any(r['source'] == 'anchor' for r in hits):
                anchor_rows.add(w)
    voters = anchor_rows if len(anchor_rows) >= MIN_REFERENCES else set(rows)
    votes = collections.Counter(rows[w] for w in voters)
    matched = len(voters)
    out = {'rows': rows, 'births': births, 'votes': dict(votes), 'matched': matched, 'prospect_rows': prospect_rows,
           'anchor_rows': anchor_rows, 'younger': younger,
           'offset': None, 'agreement': 0.0, 'odd': [], 'reason': ''}
    if matched < MIN_REFERENCES:
        out['reason'] = (f'only {matched} player{"s" if matched != 1 else ""} with a known real birth date '
                         f'{"was" if matched == 1 else "were"} found (at least {MIN_REFERENCES} are needed)')
        return out
    offset, n = votes.most_common(1)[0]
    out['agreement'] = n / matched
    out['odd'] = sorted(w for w in voters if rows[w] != offset)
    if out['agreement'] < AGREEMENT:
        out['reason'] = ('the players with known birth dates disagree on the calendar: '
                         + ', '.join(f'{k} year{"s" if k != 1 else ""} back: {v}' for k, v in sorted(votes.items())))
        return out
    out['offset'] = offset
    # a prospect with the surname, birthday and a like first name of somebody else is a chance match unless he is on real
    # dates, on the roster's calendar or on the game's, or was made younger for his draft class
    for w in prospect_rows - anchor_rows:
        if rows[w] not in (0, offset, default_offset()) and not settled(world, w, out) and all(b in seeded.get(w, ()) for b in births[w]):
            del rows[w], births[w]
    out['prospect_rows'] = prospect_rows & set(rows)
    return out


def _odd_players(world, det, limit=8):
    """'Name (born y-m-d)' of the players who are not on the usual calendar."""
    names = [f'{world.first(w)} {world.last(w)} (born {players.birth(world, w)})' for w in det['odd'][:limit]]
    more = len(det['odd']) - len(names)
    return ', '.join(names) + (f' and {more} more' if more else '')


def _mixed(world, det, then):
    return EditError('This roster is partly time-shifted: some birth dates are real and some are moved back, so '
                     'nothing was changed. These players do not match the rest: ' + _odd_players(world, det)
                     + f'. Check their birth years on the Roster tab, then {then}.')


# --- planning ------------------------------------------------------------------------------------------------------
def _year_field(world, w, tag):
    return tag in world.fields['ubPc'] and world.bio(w, tag)


def _undrafted(world, w):
    return all(not (tag in world.fields['ubPc'] and world.bio(w, tag)) for tag in DRAFTED_BY)


def _rights_made(world, w):
    """Whether the prospects update wrote this player as an NHL club's unsigned prospect (its `rights` option): drafted
    in a year before the game's first draft, with a rights club, the option's fields (`prospect_update._rights_bio`),
    the update's flags and generic head, and nothing of a career. Not one on an NHL or AHL club: he has signed."""
    fields = world.fields['ubPc']
    ones = ('AEHM', 'QOur', 'dCnv', 'ywRO', 'kKYN', 'GowQ')
    if 1 <= world.club(w) <= 68 or not all(tag in fields for tag in (*ones, *DRAFTED_BY, 'BQVU', 'dbBW', 'pPaD', DRAFT_YEAR, SIGNED_YEAR)):
        return False
    return (0 < world.bio(w, DRAFT_YEAR) < prospect_update.GAME_TARGET_DRAFT_YEAR - 1900
            and world.bio(w, SIGNED_YEAR) == world.bio(w, DRAFT_YEAR) + 1
            and all(world.bio(w, tag) for tag in (*DRAFTED_BY, 'dbBW'))
            and all(world.bio(w, tag) == 1 for tag in ones) and world.bio(w, 'BQVU') == 0
            and world.bio(w, 'pPaD') in players.HEADS.values()
            and not any(world.bio(w, tag) for tag in players.BLANK if tag in fields and tag not in DRAFTED_BY))


def _update_made(world, w):
    """Whether the prospects update wrote this player, by what it leaves on him: undrafted, a class the game has not
    drafted, its flags and generic head, and no year first signed; or what its `rights` option leaves
    (`_rights_made`)."""
    fields = world.fields['ubPc']
    tags = ('AEHM', 'QOur', 'dCnv', 'ywRO', 'BQVU', 'kKYN')
    if not all(tag in fields for tag in (*tags, 'pPaD', DRAFT_YEAR, SIGNED_YEAR)):
        return False
    if _rights_made(world, w):
        return True
    return (prospect_update.GAME_TARGET_DRAFT_YEAR - 1900 <= world.bio(w, DRAFT_YEAR) < UNDRAFTED
            and _undrafted(world, w)
            and all(world.bio(w, tag) == 1 for tag in tags) and world.bio(w, SIGNED_YEAR) == 0
            and world.bio(w, 'pPaD') in players.HEADS.values())


def added_shifted(world, w, born):
    """A player the prospects update made, born on the game's calendar already (the draft class says how old he should
    be): one nobody has a real birth date for, from a CSV file that is not at hand now. He has an id of a made player
    and what the update leaves on one. Such a player is never moved."""
    return w > MADE_IDS and _update_made(world, w) and 1900 + world.bio(w, DRAFT_YEAR) - int(born[:4]) >= 17


def settled(world, w, det):
    """A draft prospect the prospects update made whose birth date gives exactly the draft class he is in, on another
    calendar than the measured one: the update made him younger for that class (`prospect_update._class_date`), which can
    even be his real birth date again. He is where the game needs him and is never moved, until he is on an NHL or AHL
    club."""
    # one made more than the shift younger is stored later than his real date (a 2023 draftee born before 15 September
    # is made four years younger) and has no measure. Without a known earlier date no measure says nothing: EA's own
    # juniors, who carry the same fields, have none and must move.
    if (det['rows'].get(w) == default_offset() or w not in det['rows'] and w not in det['younger']
            or w in det['anchor_rows'] or 1 <= world.club(w) <= 68):
        return False
    born = _born(world, w)
    return bool(born and _update_made(world, w) and _undrafted(world, w)
                and int(born[:4]) + 18 + (born[5:] > '09-15') == 1900 + world.bio(w, DRAFT_YEAR))


def _move(world, w, delta, det, real=False):
    """What moving player `w` back `delta` years (forward when negative) writes: None when his birth date cannot be
    read or he is a historical player, else {'bio', 'before', 'born', 'new_born', 'draft_before', 'blocked'}."""
    try:
        born = players.birth(world, w)
    except (ValueError, KeyError):
        return None
    if born < HISTORIC_BEFORE:
        return None
    if not real and w not in det['rows'] and added_shifted(world, w, born):
        return None                               # already where he should be
    name = f'{world.first(w)} {world.last(w)}'.strip()
    out = {'born': born, 'new_born': None, 'bio': {}, 'before': {}, 'draft_before': None, 'blocked': []}

    def block(field, before, after, reason):
        out['blocked'].append({'id': w, 'name': name, 'field': field, 'before': before, 'after': after,
                               'reason': reason})
    try:
        new_born = shift_date(born, -delta)
    except ValueError:
        block('birth', born, None, f'{born} is not a real date')
        return out
    # a 29 February that was stored as the 28th comes back when the real birth date is known
    year = int(new_born[:4])
    if (born[5:] == '02-28' and new_born[5:] == '02-28' and calendar.isleap(year)
            and any(b[5:] == '02-29' for b in det['births'].get(w, ()))):
        new_born = f'{year}-02-29'
    out['new_born'] = new_born
    lo, hi = players.BIRTH
    if not lo <= new_born <= hi:
        block('birth', born, new_born, f'birth date must stay between {lo} and {hi}')
    bio = {'qFnd': year - 1900, 'JKLp': int(new_born[5:7]) - 1, 'Kswi': int(new_born[8:10]) - 1}
    if DRAFT_YEAR in world.fields['ubPc']:
        draft = out['draft_before'] = world.bio(w, DRAFT_YEAR)
        keep = w in det['prospect_rows'] and _undrafted(world, w)
        if draft != UNDRAFTED and not keep:
            if 0 <= draft - delta < UNDRAFTED:
                bio[DRAFT_YEAR] = draft - delta
            else:
                block(DRAFT_YEAR, 1900 + draft, 1900 + draft - delta, 'draft year outside the save\'s range')
    for tag in (AGE_YEAR, SIGNED_YEAR):
        old = _year_field(world, w, tag)
        if old and YEAR_FIELD[0] <= 1900 + old <= YEAR_FIELD[1] and 0 <= old - delta <= 255:
            bio[tag] = old - delta
    out['bio'] = bio
    out['before'] = {tag: world.bio(w, tag) for tag in bio}
    return out


def is_historic(world, w):
    try:
        return players.birth(world, w) < HISTORIC_BEFORE
    except (ValueError, KeyError):
        return False


def plan(world, offset=None, *, refs=None, dataset=None, assume_current=None, today=None, known=None):
    """Dry run: every change needed to put `world` on `offset` years back (default: the draft mapping).

    Nothing is written. The plan lists each player that moves with his birth date, in-game age and draft year before
    and after; `blocked` lists every value the save cannot hold (apply refuses then); `duplicates` names players who
    would share a name and birth date afterwards. `known` {player id: years} overrules what is measured for a player.

    On the way back to real dates the players the prospects update wrote stay on the game's calendar: Franchise drafts
    them by it, whatever calendar the rest are on."""
    target = default_offset(today, dataset) if offset is None else offset
    if not isinstance(target, int) or not 0 <= target <= MAX_OFFSET:
        raise EditError(f'The time shift must be a whole number of years from 0 to {MAX_OFFSET}.')
    refs = references(dataset) if refs is None else refs
    det = detect(world, refs)
    current = det['offset'] if det['offset'] is not None else assume_current
    if current is None:
        odd = f' These players do not match the rest: {_odd_players(world, det)}.' if det['odd'] else ''
        raise EditError('The roster\'s calendar could not be measured, so nothing was planned: '
                        f"{det['reason']}.{odd}")
    if not isinstance(current, int) or not 0 <= current <= MAX_OFFSET:
        raise EditError(f'The current calendar must be a whole number of years from 0 to {MAX_OFFSET}.')
    changes, blocked, feb29, historic = [], [], [], 0
    for w in sorted(world.named()):
        if settled(world, w, det):
            continue
        # the well-known players are on every roster, so another year on one was typed by hand
        own = (known or {}).get(w, None if w in det['anchor_rows'] else det['rows'].get(w))
        goal = target
        if not target and w in det['prospect_rows'] and w not in det['anchor_rows'] and _update_made(world, w):
            goal = default_offset()
        delta = goal - (current if own is None else own)
        if not delta:
            continue
        move = _move(world, w, delta, det)
        if move is None:
            historic += is_historic(world, w)
            continue
        blocked += move['blocked']
        born, new_born, bio = move['born'], move['new_born'], move['bio']
        if new_born is None:
            continue
        name = f'{world.first(w)} {world.last(w)}'.strip()
        if born[5:] == '02-29' and new_born[5:] != '02-29':
            feb29.append(name)
        draft_before = move['draft_before']
        drafted = draft_before not in (None, UNDRAFTED)
        changes.append({
            'id': w, 'name': name, 'club': world.club(w), 'reason': 'measured' if own is not None else 'roster',
            'years': -delta, 'birth_before': born, 'birth_after': new_born,
            'game_age_before': age_on(born, GAME_DATE), 'game_age_after': age_on(new_born, GAME_DATE),
            'draft_before': 1900 + draft_before if drafted else None,
            'draft_after': 1900 + bio.get(DRAFT_YEAR, draft_before) if drafted else None,
            'before': move['before'], 'bio': bio})
    duplicates = _duplicates(world, changes)
    notes = [f"Calendar now {current} year{'s' if current != 1 else ''} back"
             f"{' (measured from ' + str(det['matched']) + ' players)' if det['offset'] is not None else ' (as told)'}"
             f"; target {target} year{'s' if target != 1 else ''} back; {len(changes)} player"
             f"{'s' if len(changes) != 1 else ''} to move."]
    if historic:
        notes.append(f'{historic} historical player{"s" if historic != 1 else ""} born before '
                     f'{HISTORIC_BEFORE[:4]} {"are" if historic != 1 else "is"} left as '
                     f'{"they are" if historic != 1 else "is"}.')
    if feb29:
        notes.append(f'{len(feb29)} born on 29 February are written as the 28th, the new year has none: '
                     + ', '.join(feb29[:10]) + ('...' if len(feb29) > 10 else '')
                     + '. Undo puts the 29th back.')
    if blocked:
        notes.append(f'{len(blocked)} value{"s" if len(blocked) != 1 else ""} would not fit the save, so nothing '
                     'will be applied.')
    if duplicates:
        notes.append(f'{len(duplicates)} name/birth-date pair{"s" if len(duplicates) != 1 else ""} would be shared '
                     'by two players afterwards (a prospect added twice); check them.')
    return {'target_offset': target, 'current_offset': current, 'measured': det['offset'] is not None,
            'references': det['matched'], 'votes': det['votes'], 'agreement': round(det['agreement'], 3),
            'changes': changes, 'blocked': blocked, 'duplicates': duplicates, 'feb29': feb29,
            'counts': {'move': len(changes), 'blocked': len(blocked), 'historic': historic, 'kept_draft_class': sum(
                1 for c in changes if c['draft_before'] is not None and c['draft_before'] == c['draft_after'])},
            'notes': notes}


def _duplicates(world, changes):
    after = {c['id']: c['birth_after'] for c in changes}
    seen, now = collections.defaultdict(list), {}
    for w in world.named():
        try:
            now[w] = players.birth(world, w)
        except (ValueError, KeyError):
            continue
        born = after.get(w) or now[w]
        seen[(update.norm(world.first(w)), update.norm(world.last(w)), born)].append(w)
    moved = set(after)
    return [{'ids': ids, 'birth': key[2]} for key, ids in seen.items() if len(ids) > 1 and moved & set(ids)
            and len({now[w] for w in ids}) > 1]              # two who share it today already are no news


# --- applying ------------------------------------------------------------------------------------------------------
def apply(world, plan_or_offset=None, partial=False, **kw):
    """Apply a plan (or plan first: `plan_or_offset` is then the offset). Returns {'changed','ids','count','notes'}.
    Refuses a blocked plan, and a stale one (a value changed since it was planned), before writing anything.
    `partial`: a player whose dates do not fit the save keeps his, and everybody else moves (the plan's 'blocked' says
    who)."""
    p = plan_or_offset if isinstance(plan_or_offset, dict) else plan(world, plan_or_offset, **kw)
    if p['blocked'] and partial:
        out = {b['id'] for b in p['blocked']}
        p = {**p, 'changes': [c for c in p['changes'] if c['id'] not in out], 'blocked': []}
    if p['blocked']:
        first = p['blocked'][0]
        raise EditError(f"The time shift was not applied: {len(p['blocked'])} value"
                        f"{'s' if len(p['blocked']) != 1 else ''} would not fit the save "
                        f"({first['name']}: {first['reason']}).")
    for c in p['changes']:
        if c['id'] not in world.at or any(world.bio(c['id'], t) != v for t, v in c['before'].items()):
            raise EditError(f"The time shift was not applied: {c['name']} changed since the plan was made. Plan again.")
    for c in p['changes']:
        for tag, value in c['bio'].items():
            world.set_bio(c['id'], tag, value)
    ids = [c['id'] for c in p['changes']]
    return {'changed': bool(ids), 'ids': ids, 'count': len(ids), 'notes': list(p['notes'])}


def undo_plan(world, **kw):
    """The plan that takes `world` back to real dates (offset 0)."""
    return plan(world, 0, **kw)


def _born(world, w):
    try:
        return players.birth(world, w)
    except (ValueError, KeyError):
        return None


def run_on_real_calendar(world, work, *, refs=None, dataset=None, assume_current=None):
    """Run `work(world)` (a roster update, an old-style prospects update) on real dates and put the roster back on its
    calendar afterwards. A player `work` did not change gets back exactly the values he had; one it changed or added
    with real dates is shifted like everybody else, as is one who already stood on real dates on the shifted roster.
    The anchors are never moved that last way: they are on every roster, so a real date on one was typed by hand."""
    refs = references(dataset) if refs is None else refs
    det = detect(world, refs)
    current = det['offset'] if det['offset'] is not None else assume_current
    if current is None:
        raise _mixed(world, det, 'try again')
    before, moved = set(world.named()), {}
    # one whose reference is already matched by a player on the roster's calendar only shares his name and birthday
    known = {(update.norm(world.last(w)), b) for w, k in det['rows'].items() if k == current for b in det['births'][w]}
    for w in sorted(before):
        if settled(world, w, det):
            continue
        own = det['rows'].get(w)
        delta = -(current if own is None else own)
        move = _move(world, w, delta, det) if delta else None
        if move and not move['blocked']:          # one that does not fit stays as he is
            moved[w] = (move['before'], move['bio'])
            for tag, value in move['bio'].items():
                world.set_bio(w, tag, value)
    still = {w: _born(world, w) for w in before if w not in moved}
    out = work(world)
    repaired, unfit = 0, []
    for w in sorted(world.named()):
        if w in moved:
            was, real = moved[w]
            if all(world.bio(w, tag) == value for tag, value in real.items()):
                for tag, value in was.items():
                    world.set_bio(w, tag, value)
                continue
        elif w in before and _born(world, w) == still[w]:
            if not current or det['rows'].get(w) != 0 or w in det['anchor_rows'] or settled(world, w, det):
                continue
            if any((update.norm(world.last(w)), b) in known for b in det['births'][w]):
                continue
            repaired += 1
        move = _move(world, w, current, det, real=w in still and _born(world, w) != still[w])
        if move is None:
            continue
        if move['blocked']:                 # he stays on the date he has; the others go on
            unfit.append(move['blocked'][0]['name'])
            continue
        for tag, value in move['bio'].items():
            world.set_bio(w, tag, value)
    if repaired and isinstance(getattr(out, 'notes', None), list):
        out.notes.append(f'{repaired} player{"s" if repaired != 1 else ""} with a real birth date on this '
                         f'time-shifted roster {"were" if repaired != 1 else "was"} moved back {current} years, like '
                         'the rest.')
    if unfit and isinstance(getattr(out, 'warnings', None), list):
        out.warnings.append(("These birth dates do not fit the roster's calendar, so they were left as they are", unfit))
    return out


_DEFAULT_REFS = []


def default_references():
    """The anchors and the bundled seed's prospects, read once."""
    if not _DEFAULT_REFS:
        _DEFAULT_REFS.extend(references())
    return list(_DEFAULT_REFS)


def on_real_dates(world, work, refs=None):
    """`work(world)` on real dates when the roster is time-shifted, else as it is. For the roster update, whose matcher
    pairs real players with the game's by birth date (one year of slack) and would make a second copy of every
    shifted player; its ratings model also needs real ages. A roster too small to measure is taken as unshifted; one
    whose references disagree is refused."""
    if not hasattr(world, 'named'):         # a stand-in without players' dates (tests): nothing to shift
        return work(world)
    refs = default_references() if refs is None else refs
    det = detect(world, refs)
    if det['offset'] is None and det['matched'] >= MIN_REFERENCES:
        raise _mixed(world, det, 'check for the update again')
    # on a roster with real dates the prospects the update added still stand on the game's calendar
    if det['offset'] is None or (det['offset'] == 0 and not any(det['rows'].values())):
        return work(world)
    return run_on_real_calendar(world, work, refs=refs)


# --- prospects on the shifted calendar -----------------------------------------------------------------------------
def shift_dataset(dataset, years):
    """A copy of a canonical prospects dataset with every exact birth date moved by `years` (model inputs untouched
    elsewhere: use `prospects_preview`, which evaluates on real dates and writes shifted ones)."""
    out = copy.deepcopy(dataset)
    for p in out.get('prospects', []):
        ident = p.get('identity') or {}
        if len(ident.get('birth_date') or '') == 10:
            ident['birth_date'] = shift_date(ident['birth_date'], years)
    return out


def prospects_preview(world, dataset=None, dataset_path=None, as_of=None, *, offset=None, refs=None,
                      assume_current=None, today=None, board=None, rights=False, live=None):
    """The prospects update planned for a roster on `offset` (default: the dataset's draft offset). The model rates
    every prospect on his real birth date; the roster gets the shifted one, so existing prospects are matched (never
    added twice) and new ones arrive at their real age. Refuses a roster that is not on `offset` yet."""
    if dataset is None:
        from . import prospect_data
        dataset = prospect_data.load_dataset(dataset_path)
    need = draft_offset(dataset)
    offset = need if offset is None else offset
    if offset != need:
        raise EditError(f'The prospects update puts the real {need + prospect_update.GAME_TARGET_DRAFT_YEAR} class in '
                        f"the game's {prospect_update.GAME_TARGET_DRAFT_YEAR} draft ({need} years), so the roster "
                        f'must be shifted {need} years, not {offset}.')
    refs = references(dataset) if refs is None else refs
    det = detect(world, refs)
    current = det['offset'] if det['offset'] is not None else assume_current
    if current != offset:
        raise EditError(f"Shift the roster to {offset} years back before adding prospects "
                        f"(it is {'not measurable' if current is None else str(current) + ' years back'}).")
    out = prospect_update.preview(world, dataset=dataset, as_of=as_of, birth_shift=-offset, board=board,
                                  rights=rights, live=live, calendar=offset)
    out['time_shift'] = offset
    return out


def app_prospects_preview(world, csv_folder=None, refs=None, board=None, rights=False, live=None):
    """The Patch tab's prospects Check: the plain preview on a roster on real dates, `prospects_preview` on a
    time-shifted one. Without this a shifted roster's prospects were matched on their real birth dates, so every
    existing prospect was missed and a second copy planned with an unshifted birth date. A roster whose references
    disagree is refused, as for the roster update (`on_real_dates`). `board` and `rights`: `prospect_update.load_plan`'s
    options (None and False: off)."""
    dataset = prospect_update.load_dataset_with_csv(csv_folder=csv_folder) if csv_folder else None
    if not hasattr(world, 'named'):         # a stand-in without players' dates (tests): nothing to shift
        return prospect_update.preview(world, dataset=dataset, board=board, rights=rights, live=live)
    if refs is None:
        refs = default_references() if dataset is None else references(dataset)
    det = detect(world, refs)
    if det['offset'] is None and det['matched'] >= MIN_REFERENCES:
        raise _mixed(world, det, 'check prospects again')
    if not det['offset']:
        out = prospect_update.preview(world, dataset=dataset, board=board, rights=rights, live=live)
        if det['offset'] == 0:
            years = draft_offset(dataset)
            out['notes'].append(f'This roster has real birth dates, so in the game everybody but these prospects is '
                                f'{years} years young. Run the time shift to give players their real ages.')
        return out
    if dataset is None:
        from . import prospect_data
        dataset = prospect_data.load_dataset()
    return prospects_preview(world, dataset, refs=refs, assume_current=det['offset'], board=board,
                             rights=rights, live=live)


def import_prospects(world, plan_or_dataset=None, **kw):
    """Apply `prospects_preview` (or a plan from it) through the prospects update's own apply engine."""
    p = plan_or_dataset if isinstance(plan_or_dataset, dict) and 'changes' in plan_or_dataset else \
        prospects_preview(world, plan_or_dataset, **kw)
    return prospect_update.apply(world, p)


# --- all at once ---------------------------------------------------------------------------------------------------
def _with_prospects(offset, dataset, prospects):
    """Whether the prospects update runs with this shift: not on the way back to real dates; another offset than the
    draft mapping is refused before anything is written."""
    if not prospects or offset == 0:
        return False
    need = draft_offset(dataset)
    if offset is not None and offset != need:
        raise EditError(f'Prospects can only be added to a roster moved back {need} years, the difference between '
                        f'the real {need + prospect_update.GAME_TARGET_DRAFT_YEAR} draft and the game\'s '
                        f'{prospect_update.GAME_TARGET_DRAFT_YEAR} draft, not {offset}.')
    return True


def dry_run(world, offset=None, *, dataset=None, prospects=True, refs=None, assume_current=None, today=None):
    """The whole time shift as a report, on a copy: the shift plan and, when `prospects`, the prospects plan that
    would follow it. `world` is not changed."""
    if dataset is None and (prospects or refs is None):
        from . import prospect_data
        dataset = prospect_data.load_dataset()
    prospects = _with_prospects(offset, dataset, prospects)
    refs = references(dataset if dataset is not None else False) if refs is None else refs
    shift = plan(world, offset, refs=refs, dataset=dataset, assume_current=assume_current, today=today)
    report = {'shift': shift, 'prospects': None}
    if prospects and not shift['blocked']:
        twin = _copy(world)
        apply(twin, plan(twin, shift['target_offset'], refs=refs, assume_current=assume_current))
        report['prospects'] = prospects_preview(twin, dataset, offset=shift['target_offset'], refs=refs,
                                                assume_current=None if shift['measured'] else shift['target_offset'])
    return report


def _copy(world):
    from .world import World
    if isinstance(world, World):
        world.flush()
        return World(bytearray(world.db))
    return copy.deepcopy(world)


def apply_all(world, offset=None, *, dataset=None, prospects=True, refs=None, assume_current=None, today=None,
              known=None, partial=False):
    """Shift, then add/update the prospects. Returns {'shift': ..., 'prospects': ...}."""
    if dataset is None and (prospects or refs is None):
        from . import prospect_data
        dataset = prospect_data.load_dataset()
    prospects = _with_prospects(offset, dataset, prospects)
    refs = references(dataset if dataset is not None else False) if refs is None else refs
    p = plan(world, offset, refs=refs, dataset=dataset, assume_current=assume_current, today=today, known=known)
    shift = apply(world, p, partial=partial)
    target = p['target_offset']
    pros = import_prospects(world, dataset, offset=target, refs=refs,
                            assume_current=None if p['measured'] else target) if prospects else None
    return {'shift': shift, 'prospects': pros}


def apply_to_roster(roster, offset=None, *, message=None, **kw):
    """`apply_all` as one undo step of an open Roster (the app's undo/redo and save backups apply). `message`: the
    step's wording, a string or a function of the `apply_all` result."""
    seen = {}

    def work(world):
        out = apply_all(world, offset, **kw)
        seen.update(out)
        moved = out['shift']['count']
        added = len((out['prospects'] or {}).get('added') or ())
        updated = len((out['prospects'] or {}).get('updated') or ())
        ids = out['shift']['ids'] + list((out['prospects'] or {}).get('ids') or ())
        if message is not None:
            return (message(out) if callable(message) else message), [], ids
        return (f'Time shift: {moved} player{"s" if moved != 1 else ""} moved, {added} prospect'
                f'{"s" if added != 1 else ""} added, {updated} updated.', [], ids)
    edit = roster._edit('timeshift', work)
    return {**edit, **seen}
