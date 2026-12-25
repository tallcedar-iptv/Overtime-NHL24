"""Time-shift: put a 2026-27 roster on NHL 24's fixed 2023-24 calendar, so the game's ages, draft years and draft
classes match the real season.

Why a shift at all. NHL 24's Franchise starts in 2023-24 and its calendar cannot be changed (CHANGELOG 0.1.23). The
roster update and the prospects update write *real* birth dates, so on the game calendar every real player is three
years younger than he really is, players drafted in the real 2024-2026 drafts carry draft years in the game's future,
and the real 2027 class (which 0.1.23 already writes into the game's 2024 draft, `YKzW=124`) shows up at 15 and 16.
Shifting every date-dependent field back by the same number of years fixes all three at once:

- birth date (`qFnd`/`JKLp`/`Kswi`): in-game age = real age;
- draft year (`YKzW`) of drafted players: years since the draft stay real, nobody is "drafted in the future";
- `GKKz` (the prospects update writes it as birth year + 28, so it follows the birth year);
- the draft classes of the prospects update are already on the game calendar (2027 -> 2024, 2028 -> 2025) and are
  left alone, so the two never double-shift.

The offset. The game's season starts in 2023; the real season starts in the calendar year of the last draft (July on).
On 2026-12-25 that is 2026, so the offset is **3**. It becomes 4 when the real 2027-28 season starts (after the 2027
draft). It has to equal the prospects update's draft mapping (real 2027 class -> game 2024 = 3), or draft ages break,
so `import_prospects` refuses a mismatch.

Idempotent without a marker in the save. The offset a roster is on is *measured*, not stored: real players with known
birth dates (a short list of well-known NHL players plus every prospect in the dataset) are found in the roster by name
and month/day, and the year difference is how far that row is shifted. A plan only moves each row from where it is to
where it should be, so a second run plans nothing, the app's undo (which restores bytes) needs no bookkeeping, and
`plan(world, 0)` takes a roster back to the real calendar. A row that is measured on its own (a prospect added later
with a real birth date) is moved by its own amount, so a mixed roster is repaired, not shifted twice.

Fail closed. A plan with any value outside the save's limits (`players.BIRTH`, the 8-bit year fields) is blocked and
names every player; nothing is written. A roster whose offset cannot be measured (fewer than three references, or
references that disagree) is refused unless the caller says which calendar it is on.

Callers own saving, undo and backups, as with the prospects update; `apply_to_roster` wraps it in the app's undo step.
"""
from __future__ import annotations

import collections
import copy
import datetime as _dt

from . import players, prospect_update, update
from .errors import EditError

GAME_SEASON_START = 2023            # NHL 24 Franchise: 2023-24, fixed
GAME_DATE = _dt.date(2023, 10, 10)  # opening night of the game's first season: in-game ages in reports
MAX_OFFSET = 10
MIN_REFERENCES = 3
AGREEMENT = 0.8
UNDRAFTED = 255
BIRTH_TAGS = ('qFnd', 'JKLp', 'Kswi')
DRAFT_YEAR = 'YKzW'
AGE_YEAR = 'GKKz'                   # prospects update: birth year + 28 - 1900
DRAFTED_BY = ('vgWu', 'ccjU', 'tTfW')   # draft team / round / pick: all 0 on an undrafted prospect
YEAR_FIELD = (1950, 2100)           # a year field is only moved when it holds a plausible year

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
def real_season_start(today=None):
    """The calendar year the real season started in: the season turns over in July, after the draft."""
    today = today or _dt.date.today()
    return today.year if today.month >= 7 else today.year - 1


def default_offset(today=None):
    """Years between the real season and the game's: 3 for 2026-27, 4 from July 2027."""
    return real_season_start(today) - GAME_SEASON_START


def draft_offset(dataset=None):
    """The prospects update's draft mapping as an offset: real target class - game draft year (2027 - 2024 = 3)."""
    scope = (dataset or {}).get('scope') or {}
    target = int(scope.get('target_draft_year') or 2027)
    return target - prospect_update.GAME_TARGET_DRAFT_YEAR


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
            first, last = prospect_update._split_name(ident['name'])
            out.append({'first': first, 'last': last, 'birth': birth, 'source': 'prospect',
                        'prospect_id': p.get('prospect_id')})
    for item in extra or ():
        if isinstance(item, dict):
            out.append({'source': 'extra', **item})
        else:
            f, l, b = item
            out.append({'first': f, 'last': l, 'birth': b, 'source': 'extra'})
    return [r for r in out if len(str(r.get('birth') or '')) == 10]


def _month_days(born):
    m, d = int(born[5:7]), int(born[8:10])
    return [(m, d), (2, 29)] if (m, d) == (2, 28) else [(m, d)]


def detect(world, refs):
    """Measure how far each referenced row is shifted. Returns {'offset', 'rows', 'votes', 'matched', 'agreement',
    'prospect_rows', 'reason'}: `rows` maps player id -> years (real year - stored year); `offset` is the roster's
    agreed value or None with a `reason`."""
    index = collections.defaultdict(list)
    for r in refs:
        index[(update.norm(r['last']), int(r['birth'][5:7]), int(r['birth'][8:10]))].append(r)
    rows, prospect_rows = {}, set()
    for w in world.named():
        try:
            born = players.birth(world, w)
            year = int(born[:4])
        except (ValueError, KeyError, TypeError):
            continue
        last, first = update.norm(world.last(w)), update.norm(world.first(w))
        found = set()
        is_prospect = False
        for m, d in _month_days(born):
            for r in index.get((last, m, d), ()):
                if not update.same_first(first, update.norm(r['first'])):
                    continue
                k = int(r['birth'][:4]) - year
                if 0 <= k <= MAX_OFFSET:
                    found.add(k)
                    is_prospect |= r['source'] == 'prospect'
        if len(found) == 1:
            rows[w] = found.pop()
            if is_prospect:
                prospect_rows.add(w)
    votes = collections.Counter(rows.values())
    matched = sum(votes.values())
    out = {'rows': rows, 'votes': dict(votes), 'matched': matched, 'prospect_rows': prospect_rows,
           'offset': None, 'agreement': 0.0, 'reason': ''}
    if matched < MIN_REFERENCES:
        out['reason'] = (f'only {matched} player{"s" if matched != 1 else ""} with a known real birth date '
                         f'{"was" if matched == 1 else "were"} found (at least {MIN_REFERENCES} are needed)')
        return out
    offset, n = votes.most_common(1)[0]
    out['agreement'] = n / matched
    if out['agreement'] < AGREEMENT:
        out['reason'] = ('the players with known birth dates disagree on the calendar: '
                         + ', '.join(f'{k} year{"s" if k != 1 else ""} back: {v}' for k, v in sorted(votes.items())))
        return out
    out['offset'] = offset
    return out


# --- planning ------------------------------------------------------------------------------------------------------
def _year_field(world, w, tag):
    return tag in world.fields['ubPc'] and world.bio(w, tag)


def _undrafted(world, w):
    return all(not (tag in world.fields['ubPc'] and world.bio(w, tag)) for tag in DRAFTED_BY)


def plan(world, offset=None, *, refs=None, dataset=None, assume_current=None, today=None):
    """Dry run: every change needed to put `world` on `offset` years back (default: `default_offset(today)`).

    Nothing is written. The plan lists each player that moves with his birth date, in-game age and draft year before
    and after; `blocked` lists every value the save cannot hold (apply refuses then); `duplicates` names players who
    would share a name and birth date afterwards."""
    target = default_offset(today) if offset is None else offset
    if not isinstance(target, int) or not 0 <= target <= MAX_OFFSET:
        raise EditError(f'The time shift must be a whole number of years from 0 to {MAX_OFFSET}.')
    refs = references(dataset) if refs is None else refs
    det = detect(world, refs)
    current = det['offset'] if det['offset'] is not None else assume_current
    if current is None:
        raise EditError('The roster\'s calendar could not be measured, so nothing was planned: '
                        f"{det['reason']}. Say which calendar it is on (0 = real dates) to go ahead.")
    if not isinstance(current, int) or not 0 <= current <= MAX_OFFSET:
        raise EditError(f'The current calendar must be a whole number of years from 0 to {MAX_OFFSET}.')
    lo, hi = players.BIRTH
    changes, blocked, feb29 = [], [], []
    for w in sorted(world.named()):
        try:
            born = players.birth(world, w)
        except (ValueError, KeyError):
            continue
        own = det['rows'].get(w)
        delta = target - (current if own is None else own)
        if not delta:
            continue
        name = f'{world.first(w)} {world.last(w)}'.strip()
        try:
            new_born = shift_date(born, -delta)
        except ValueError:
            blocked.append({'id': w, 'name': name, 'field': 'birth', 'before': born, 'after': None,
                            'reason': f'{born} is not a real date'})
            continue
        if not lo <= new_born <= hi:
            blocked.append({'id': w, 'name': name, 'field': 'birth', 'before': born, 'after': new_born,
                            'reason': f'birth date must stay between {lo} and {hi}'})
        if born[5:] == '02-29':
            feb29.append(name)
        bio = {'qFnd': int(new_born[:4]) - 1900, 'JKLp': int(new_born[5:7]) - 1, 'Kswi': int(new_born[8:10]) - 1}
        draft_before = draft_after = None
        if DRAFT_YEAR in world.fields['ubPc']:
            draft_before = world.bio(w, DRAFT_YEAR)
            keep = w in det['prospect_rows'] and _undrafted(world, w)
            if draft_before != UNDRAFTED and not keep:
                draft_after = draft_before - delta
                if not 0 <= draft_after < UNDRAFTED:
                    blocked.append({'id': w, 'name': name, 'field': DRAFT_YEAR, 'before': 1900 + draft_before,
                                    'after': 1900 + draft_after, 'reason': 'draft year outside the save\'s range'})
                else:
                    bio[DRAFT_YEAR] = draft_after
        old_age_year = _year_field(world, w, AGE_YEAR)
        if old_age_year and YEAR_FIELD[0] <= 1900 + old_age_year <= YEAR_FIELD[1]:
            new = old_age_year - delta
            if 0 <= new <= 255:
                bio[AGE_YEAR] = new
        before = {tag: world.bio(w, tag) for tag in bio}
        changes.append({
            'id': w, 'name': name, 'club': world.club(w), 'reason': 'measured' if own is not None else 'roster',
            'years': -delta, 'birth_before': born, 'birth_after': new_born,
            'game_age_before': age_on(born, GAME_DATE), 'game_age_after': age_on(new_born, GAME_DATE),
            'draft_before': None if draft_before in (None, UNDRAFTED) else 1900 + draft_before,
            'draft_after': None if draft_before in (None, UNDRAFTED) else 1900 + bio.get(DRAFT_YEAR, draft_before),
            'before': before, 'bio': bio})
    duplicates = _duplicates(world, changes)
    notes = [f"Calendar now {current} year{'s' if current != 1 else ''} back"
             f"{' (measured from ' + str(det['matched']) + ' players)' if det['offset'] is not None else ' (as told)'}"
             f"; target {target} year{'s' if target != 1 else ''} back; {len(changes)} player"
             f"{'s' if len(changes) != 1 else ''} to move."]
    if feb29:
        notes.append(f'{len(feb29)} born on 29 February land on the 28th: ' + ', '.join(feb29[:10]))
    if blocked:
        notes.append(f'{len(blocked)} value{"s" if len(blocked) != 1 else ""} would not fit the save, so nothing '
                     'will be applied.')
    if duplicates:
        notes.append(f'{len(duplicates)} name/birth-date pair{"s" if len(duplicates) != 1 else ""} would be shared '
                     'by two players afterwards (a prospect added twice); check them.')
    return {'target_offset': target, 'current_offset': current, 'measured': det['offset'] is not None,
            'references': det['matched'], 'votes': det['votes'], 'agreement': round(det['agreement'], 3),
            'changes': changes, 'blocked': blocked, 'duplicates': duplicates, 'feb29': feb29,
            'counts': {'move': len(changes), 'blocked': len(blocked), 'kept_draft_class': sum(
                1 for c in changes if c['draft_before'] is not None and c['draft_before'] == c['draft_after'])},
            'notes': notes}


def _duplicates(world, changes):
    after = {c['id']: c['birth_after'] for c in changes}
    seen = collections.defaultdict(list)
    for w in world.named():
        try:
            born = after.get(w) or players.birth(world, w)
        except (ValueError, KeyError):
            continue
        seen[(update.norm(world.first(w)), update.norm(world.last(w)), born)].append(w)
    moved = set(after)
    return [{'ids': ids, 'birth': key[2]} for key, ids in seen.items() if len(ids) > 1 and moved & set(ids)]


# --- applying ------------------------------------------------------------------------------------------------------
def apply(world, plan_or_offset=None, **kw):
    """Apply a plan (or plan first: `plan_or_offset` is then the offset). Returns {'changed','ids','count','notes'}.
    Refuses a blocked plan, and a stale one (a value changed since it was planned), before writing anything."""
    p = plan_or_offset if isinstance(plan_or_offset, dict) else plan(world, plan_or_offset, **kw)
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


def run_on_real_calendar(world, work, *, refs=None, dataset=None, assume_current=None):
    """Run `work(world)` (a roster update, an old-style prospects update) on real dates and put the roster back on its
    calendar afterwards; players `work` added with real birth dates are shifted with everybody else."""
    refs = references(dataset) if refs is None else refs
    back = plan(world, 0, refs=refs, assume_current=assume_current)
    current = back['current_offset']
    apply(world, back)
    out = work(world)
    apply(world, plan(world, current, refs=refs, assume_current=0))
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
    shifted player. A roster too small to measure is taken as unshifted; one whose references disagree is refused."""
    if not hasattr(world, 'named'):         # a stand-in without players' dates (tests): nothing to shift
        return work(world)
    refs = default_references() if refs is None else refs
    det = detect(world, refs)
    if det['offset'] is None and det['matched'] >= MIN_REFERENCES:
        raise EditError('This roster is partly time-shifted (' + det['reason'] + '). Run the time shift again to '
                        'put every player on one calendar, then update.')
    if not det['offset']:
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
                      assume_current=None, today=None):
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
    out = prospect_update.preview(world, dataset=dataset, as_of=as_of, birth_shift=-offset)
    out['time_shift'] = offset
    return out


def app_prospects_preview(world, csv_folder=None, refs=None):
    """The Patch tab's prospects Check: the plain preview on a roster on real dates, `prospects_preview` on a
    time-shifted one. Without this a shifted roster's prospects were matched on their real birth dates, so every
    existing prospect was missed and a second copy planned with an unshifted birth date. A roster whose references
    disagree is refused, as for the roster update (`on_real_dates`)."""
    dataset = prospect_update.load_dataset_with_csv(csv_folder=csv_folder) if csv_folder else None
    if not hasattr(world, 'named'):         # a stand-in without players' dates (tests): nothing to shift
        return prospect_update.preview(world, dataset=dataset)
    if refs is None:
        refs = default_references() if dataset is None else references(dataset)
    det = detect(world, refs)
    if det['offset'] is None and det['matched'] >= MIN_REFERENCES:
        raise EditError('This roster is partly time-shifted (' + det['reason'] + '). Run the time shift again to '
                        'put every player on one calendar, then check prospects.')
    if not det['offset']:
        return prospect_update.preview(world, dataset=dataset)
    if dataset is None:
        from . import prospect_data
        dataset = prospect_data.load_dataset()
    return prospects_preview(world, dataset, refs=refs, assume_current=det['offset'])


def import_prospects(world, plan_or_dataset=None, **kw):
    """Apply `prospects_preview` (or a plan from it) through the prospects update's own apply engine."""
    p = plan_or_dataset if isinstance(plan_or_dataset, dict) and 'changes' in plan_or_dataset else \
        prospects_preview(world, plan_or_dataset, **kw)
    return prospect_update.apply(world, p)


# --- all at once ---------------------------------------------------------------------------------------------------
def dry_run(world, offset=None, *, dataset=None, prospects=True, refs=None, assume_current=None, today=None):
    """The whole time shift as a report, on a copy: the shift plan and, when `prospects`, the prospects plan that
    would follow it. `world` is not changed."""
    if dataset is None and (prospects or refs is None):
        from . import prospect_data
        dataset = prospect_data.load_dataset()
    refs = references(dataset if dataset is not None else False) if refs is None else refs
    shift = plan(world, offset, refs=refs, assume_current=assume_current, today=today)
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


def apply_all(world, offset=None, *, dataset=None, prospects=True, refs=None, assume_current=None, today=None):
    """Shift, then add/update the prospects. Returns {'shift': ..., 'prospects': ...}."""
    if dataset is None and (prospects or refs is None):
        from . import prospect_data
        dataset = prospect_data.load_dataset()
    refs = references(dataset if dataset is not None else False) if refs is None else refs
    p = plan(world, offset, refs=refs, assume_current=assume_current, today=today)
    shift = apply(world, p)
    target = p['target_offset']
    pros = import_prospects(world, dataset, offset=target, refs=refs,
                            assume_current=None if p['measured'] else target) if prospects else None
    return {'shift': shift, 'prospects': pros}


def apply_to_roster(roster, offset=None, **kw):
    """`apply_all` as one undo step of an open Roster (the app's undo/redo and save backups apply)."""
    seen = {}

    def work(world):
        out = apply_all(world, offset, **kw)
        seen.update(out)
        moved = out['shift']['count']
        added = len((out['prospects'] or {}).get('added') or ())
        updated = len((out['prospects'] or {}).get('updated') or ())
        ids = out['shift']['ids'] + list((out['prospects'] or {}).get('ids') or ())
        return (f'Time shift: {moved} player{"s" if moved != 1 else ""} moved, {added} prospect'
                f'{"s" if added != 1 else ""} added, {updated} updated.', [], ids)
    edit = roster._edit('timeshift', work)
    return {**edit, **seen}
