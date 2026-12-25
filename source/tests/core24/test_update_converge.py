"""One update is enough: planning again on the result proposes nothing but what was left unticked."""
import os
import random
from types import SimpleNamespace

import pytest

from nhl24_core.world import NUMBERS
from overtime_roster.app.rosterupdate_ctl import RosterUpdateCtl
from test_update import FILLER, all_ahl_lists, web  # noqa: F401  (web is a fixture)

NO_RATINGS = {'ratings': False}
SEEDS = int(os.environ.get('OT24_REAL_SEEDS', 3))


def farm_lists(r, web):
    """AHL lists that match the game's clubs, wired into the made-up web. {club number: its list}."""
    lists = all_ahl_lists(r)
    web.ahl_clubs, web.ahl = list(lists), lists
    return {n: lists[f"{r.team(n)['team']['name']} Synthetic"] for n in range(37, 69)}


def goalies(r, n):
    return [p for p in r.team(n)['players'] if p['group'] == 'G']


def birth(r, w):
    return next(f['value'] for f in r.player(w)['fields'] if f['key'] == 'birth')


def unlist(r, lists, n, p):
    """Take a game player off club n's AHL list; returns his row of the list."""
    born = birth(r, p['id'])
    row = next(x for x in lists[n] if x['birthdate'] == born and x['name'].endswith(p['last']))
    lists[n].remove(row)
    return row


def club_with_goalies(r, least=2, but=()):
    return next(n for n in range(37, 69) if n not in but and len(goalies(r, n)) >= least)


def keys(u):
    return [c['key'] for c in u['changes']]


def left(r):
    u = r.preview_update(NO_RATINGS, refresh=False)
    return [(c['key'], c['name'], c['text']) for c in u['changes']]


def only(r, key):
    """What is proposed again, without the lines that follow from the row itself."""
    return [k for k in keys(r.preview_update(NO_RATINGS, refresh=False)) if k == key or not k.startswith('lines:')]


def short_of_goalies(r, web, extra=()):
    """A club whose list has one goalie the game has, one more to come, and the game's other goalie on it unlisted."""
    lists = farm_lists(r, web)
    n = club_with_goalies(r)
    while len(goalies(r, n)) > 2:
        r.move_player(goalies(r, n)[-1]['id'], 0)
    lists = farm_lists(r, web)
    keep, spare = goalies(r, n)
    unlist(r, lists, n, spare)
    lists[n] += list(extra)
    return n, lists, keep, spare


def arrival(**kw):
    return {**FILLER, 'position': 'G', 'birthdate': '2001-02-03', 'name': 'Nouveau Gardien', **kw}


@pytest.mark.parametrize('row', [
    arrival(name='Maximilian Bartholomew-Featherstonehaughs'),     # a name the game cannot keep
    arrival(birthdate='1890-01-01'),                                # a date the game cannot keep
])
def test_a_goalie_who_cannot_be_made_frees_no_spot(roster, web, row):
    r = roster
    n, _lists, keep, spare = short_of_goalies(r, web, [row])
    u = r.preview_update(NO_RATINGS)
    assert not [c for c in u['changes'] if c['id'] == spare['id'] or c['key'].startswith('fill:')]
    assert not [c for c in u['changes'] if c['name'] == row['name']]
    assert any(row['name'] in x for x in u['notes'])
    r.apply_update()
    assert left(r) == []
    assert {keep['id'], spare['id']} <= {p['id'] for p in goalies(r, n)}


def test_a_goalie_the_player_moved_away_frees_no_spot(roster, web):
    r = roster
    lists = farm_lists(r, web)
    n = club_with_goalies(r)
    other = club_with_goalies(r, but={n})
    while len(goalies(r, n)) > 2:
        r.move_player(goalies(r, n)[-1]['id'], 0)
    lists = farm_lists(r, web)
    away = goalies(r, n)[1]
    r.move_player(away['id'], other)
    u = r.preview_update(NO_RATINGS)
    assert [c['key'] for c in u['conflicts']] == [f"move:{away['id']}"]
    r.apply_update()
    assert left(r) == []
    assert len(goalies(r, n)) >= 2


def test_an_unticked_arrival_keeps_the_one_he_would_replace(roster, web):
    r = roster
    n, lists, keep, spare = short_of_goalies(r, web)
    other = club_with_goalies(r, but={n})
    come = goalies(r, other)[1]
    lists[n].append(unlist(r, lists, other, come))
    u = r.preview_update(NO_RATINGS)
    assert f"move:{come['id']}" in keys(u) and f"release:{spare['id']}" in keys(u)
    before = set(keys(u))
    r.apply_update(skip=[f"move:{come['id']}"])
    again = keys(r.preview_update(NO_RATINGS, refresh=False))
    assert set(again) <= before
    assert f"move:{come['id']}" in again
    assert spare['id'] in {p['id'] for p in goalies(r, n)}


def test_an_unticked_release_releases_nobody_else(roster, web):
    r = roster
    lists = farm_lists(r, web)
    n = next(n for n in range(37, 69) if sum(p['group'] == 'F' for p in r.team(n)['players']) > 13)
    lists = farm_lists(r, web)
    forwards = sorted((p for p in r.team(n)['players'] if p['group'] == 'F'), key=lambda p: (p['overall'], -p['id']))
    spare = forwards[:len(forwards) - 12 + 1]           # one more unlisted than can leave
    for p in spare:
        unlist(r, lists, n, p)
    u = r.preview_update(NO_RATINGS)
    gone = [c['id'] for c in u['changes'] if c['kind'] == 'release']
    assert gone
    r.apply_update(skip=[f'release:{gone[0]}'])
    assert all(r.player(p['id'])['team'] == n for p in spare if p['id'] not in gone[1:])
    assert only(r, f'release:{gone[0]}') == [f'release:{gone[0]}']


def test_an_unticked_departure_to_the_ahl_stays_on_the_nhl_club(roster, web):
    r = roster
    lists = farm_lists(r, web)
    code, number = 'DET', NUMBERS['DET']
    p = next(p for p in r.team(code)['players'] if p['group'] == 'F')
    born = birth(r, p['id'])
    web.move(p['id'], None)
    lists[37].append({**FILLER, 'name': p['name'], 'birthdate': born})
    u = r.preview_update(NO_RATINGS)
    assert f"release:{p['id']}" in keys(u)
    r.apply_update(skip=[f"release:{p['id']}"])
    assert r.player(p['id'])['team'] == number
    assert only(r, f"release:{p['id']}") == [f"release:{p['id']}"]


# --- many real lists at once -------------------------------------------------------------------------
def anchors(rows, skip, had=None):
    """The rating bases the app keeps after an update (rosterupdate_ctl._keep_bases)."""
    kept = {}
    app = SimpleNamespace(ctl=None, _all_bases=lambda: {'here': dict(had or {})}, _place=lambda s: 'here', _store_bases=kept.update)
    RosterUpdateCtl._keep_bases(app, None, rows, skip)
    return kept.get('here') or had or {}


def shake(r, web, seed):
    """A roster with hand edits, and lists that differ from it all over."""
    rng = random.Random(seed)
    for n in rng.sample(range(37, 69), 6):                      # short clubs, by hand
        for p in rng.sample(r.team(n)['players'], rng.randint(1, 4)):
            r.move_player(p['id'], 0)
    lists = farm_lists(r, web)
    for n in rng.sample(range(37, 69), 20):
        for _ in range(rng.randint(1, 4)):
            if not lists[n]:
                break
            row = lists[n].pop(rng.randrange(len(lists[n])))
            if rng.random() < .5:
                lists[rng.randrange(37, 69)].append(row)
        lists[n].append({**FILLER, 'name': f'Newman Comer{seed}x{n}', 'birthdate': f'200{rng.randint(1, 6)}-03-04',
                         'position': rng.choice(('C', 'D', 'G'))})
        if rng.random() < .3:
            lists[n].append(arrival(name=f'Long Unkeepable-Surname-Of-Goalie-{n:02d}xxxxxxxx'))
        if rng.random() < .3:                                   # the same man on two lists
            lists[rng.randrange(37, 69)].append(dict(rng.choice(lists[n])))
    codes = list(NUMBERS)
    for code in rng.sample(codes, 12):
        p = rng.choice([p for p in r.team(code)['players'] if p['group'] != 'G'])
        web.move(p['id'], rng.choice((None, *codes)) if rng.random() < .8 else None)
    return rng


@pytest.mark.parametrize('ratings', [False, True], ids=['rosters', 'ratings'])
@pytest.mark.parametrize('seed', range(SEEDS))
def test_random_lists_converge(roster, web, seed, ratings):
    r = roster
    rng = shake(r, web, seed)
    on = {'ratings': ratings}
    u = r.preview_update(on)
    skip = {k for k in keys(u) if rng.random() < .05} if seed % 2 else set()
    r.apply_update(skip=skip)
    bases = anchors(u['ratings'], skip) if ratings else None
    again = r.preview_update(on, refresh=False, bases=bases)
    if not skip:
        assert [(c['key'], c['text']) for c in again['changes']] == []
        return
    left = skip | set(keys(again))                              # what the app leaves unticked
    before = bytes(r._db)
    r.apply_update(skip=left)
    assert bytes(r._db) == before                               # the same update again changes nothing
    offered = set(keys(u))
    assert {k for k in left - offered if not k.startswith(('fill:', 'number:', 'release:'))} == set()


def test_one_update_is_enough_after_ratings_were_changed_by_hand(roster, web):
    """A rating the update kept, or worked out from one changed since the last update, is not changed again by the next."""
    r, on = roster, {'ratings': True}
    farm_lists(r, web)
    u = r.preview_update(on)
    r.apply_update()
    bases = anchors(u['ratings'], ())
    rated = [x for x in u['ratings'] if x['status'] == 'change']
    assert rated
    for x in rated[::3]:
        now = r.player(x['id'])['overall']
        r.edit_player(x['id'], {'overall': now - 8 if now > 60 else now + 8})
    u = r.preview_update(on, refresh=False, bases=bases)
    assert any(c['kind'] == 'rating' for c in u['changes'])
    r.apply_update()
    bases = anchors(u['ratings'], (), bases)
    assert [c['text'] for c in r.preview_update(on, refresh=False, bases=bases)['changes'] if c['kind'] == 'rating'] == []
