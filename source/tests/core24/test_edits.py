"""B2 and B3 on real slots: every kind of edit is saved, read back, changed nothing else, and is undone to the byte."""
import json
import os

import pytest

import nhl24_core as core
from helpers import diff, sound
from nhl24_core import lineups, players, strategy
from nhl24_core.vendor.rostertool import lineup as their_lineup, rostermod, slotmap

LINE_FIELDS = set(lineups.TAGS) | set(lineups.THREES) | {lineups.DRESSED}
MOVE_TABLES = {'ubPc', 'eGlu', 'VoEQ', 'ZBac'}
BIO_MOVE = {'dXSB', 'dbBW', 'sVRt'}
ROW_MOVE = LINE_FIELDS | {'toWX', 'XSWT', 'dXSB', 'sVRt', 'QgFs', 'mCcl'}


def through_a_save(r, backups, make, undo_the_save=False):
    """Edit, check undo and redo, save, read the slot again, undo (and save that too).
    Returns (edit, the saved slot opened anew, what the edit changed in it)."""
    before, old = bytes(r._db), sound(r.folder)
    edit = make()
    assert edit['changed'] and edit['message']
    json.dumps(edit)
    after = bytes(r._db)
    assert after != before
    r.undo()
    assert bytes(r._db) == before and not r.dirty and r.can_redo
    r.redo()
    assert bytes(r._db) == after and r.dirty
    r.save(backups=backups)
    new = sound(r.folder)
    assert not r.dirty and r.can_undo
    again = core.open_slot(r.savedata, r.slot)
    assert again.problems()['blocking'] == [] and not again.dirty
    r.undo()
    assert bytes(r._db) == before
    if undo_the_save:
        r.save(backups=backups)
        assert sound(r.folder) == old
    return edit, again, diff(before, new)


def mtl(r):
    return r.team('MTL')['players']


def scratch(r, team, group='F'):
    return next(p for p in r.team(team)['players'] if p['group'] == group and not p['dressed'])


def units_of(r, team='MTL'):
    return {u['key']: u['players'] for u in r.lines(team)['units']}


CARDS = {
    'attribute': ({'speed': 77}, {'dSvy': None}),
    'overall': ({'overall': 71}, {'dSvy': None}),   # Franchise works the overall out from attributes, so they move too
    'role': ({'role': 4, 'potential': 'LOW'}, {'dSvy': {'QoMA', 'mBef'}}),
    'abilities': ({'gold': 6, 'silver': [1, 14]}, {'dSvy': {'JGFa', 'RRDb', 'ndGk', 'uSTl', 'sWCm', 'tPzs'}}),
    'type': ({'type': 'ENF'}, {'dSvy': {'QgFs'}, 'eGlu': {'QgFs'}}),
    'name': ({'first': 'Zoë', 'last': 'Überfall'}, {'ubPc': {'HdeP', 'QbMR', 'TBmW'}}),
    'body': ({'birth': '2001-02-28', 'height': 74, 'weight': 201}, {'ubPc': {'qFnd', 'JKLp', 'Kswi', 'ypBQ', 'sNZW'}}),
    'letter': ({'letter': 'C'}, {'eGlu': {'mCcl'}})}


def test_player_card(roster, backups):
    """Every part of a card, each on another player and checked by itself, then all of them through one save."""
    r, old = roster, sound(roster.folder)
    pool = [p for p in mtl(r) if p['group'] == 'F' and p['letter'] != 'C' and p['overall'] != 71 and p['gold'] != 6
            and p['type'] != 'ENF']
    done = {}
    for p, (what, (change, tables)) in zip(pool, CARDS.items(), strict=False):
        before = bytes(r._db)
        r.edit_player(p['id'], change)
        after = bytes(r._db)
        changed = diff(before, after)
        assert set(changed) == set(tables), what
        for tag, fields in tables.items():
            assert changed[tag]['added'] == changed[tag]['removed'] == 0
            assert fields is None or changed[tag]['fields'] <= fields
            if tag != 'eGlu':
                assert changed[tag]['rows'] == {p['id']}
        r.undo()
        assert bytes(r._db) == before, what
        r.redo()
        assert bytes(r._db) == after, what
        done[p['id']] = change
    assert len(done) == len(CARDS)
    r.save(backups=backups)
    assert set(diff(old, sound(r.folder))) == {'ubPc', 'dSvy', 'eGlu'}
    again = core.open_slot(r.savedata, r.slot)
    for w, change in done.items():
        got = again.player(w)
        values = {**{f['key']: f['value'] for f in got['fields']}, 'gold': got['gold'], 'silver': got['silver']}
        assert {k: values[k] for k in change} == change


def test_number_hand_and_position(roster, backups):
    r = roster
    p = next(p for p in mtl(r) if p['position'] == 'LW')
    free = next(n for n in r.player(p['id'])['free_numbers'] if n != p['number'])
    hand = 'R' if p['hand'] == 'L' else 'L'
    _e, again, changed = through_a_save(
        r, backups, lambda: r.edit_player(p['id'], {'number': free, 'hand': hand, 'position': 'RW'}))
    got = again.player(p['id'])
    assert (got['number'], got['hand'], got['position']) == (free, hand, 'RW')
    assert changed.pop('ubPc')['fields'] == {'sVRt', 'GRkp', 'gkKW', 'vjla'}
    assert changed.pop('eGlu')['fields'] == {'sVRt'} and not changed


def test_every_attribute_is_its_own_field(roster):
    r = roster
    for group in 'FG':
        p = next(p for p in mtl(r) if p['group'] == group)
        old = {f['key']: f['value'] for f in r.player(p['id'])['fields']}
        for key in players.tags(group):
            r.edit_player(p['id'], {key: 50 if old[key] != 50 else 51, 'overall': old['overall']})
            now = {f['key']: f['value'] for f in r.player(p['id'])['fields']}
            assert {k for k in now if now[k] != old[k]} - {'overall'} == {key}
            assert now['overall'] == players.franchise_overall(r._world, p['id'])
            r.undo()


def test_the_overall_follows_the_attributes_as_previewed(roster):
    r = roster
    p = next(p for p in mtl(r) if p['group'] == 'F')
    look = r.preview_overall(p['id'], {'offensiveAwareness': 40, 'poise': 40})
    assert look['overall'] < p['overall'] and not r.can_undo
    r.edit_player(p['id'], {'offensiveAwareness': 40, 'poise': 40})
    assert r.player(p['id'])['overall'] == look['overall']


def test_refused_cards_leave_no_trace(roster):
    r = roster
    before = bytes(r._db)
    p = next(p for p in mtl(r) if p['group'] == 'F')
    other = next(q for q in mtl(r) if q['id'] != p['id'])
    for bad in ({'speed': 100}, {'speed': 0}, {'overall': 39}, {'overall': '80'}, {'speed': True}, {'nonsense': 1},
                {'angles': 50}, {'number': other['number']}, {'first': ''}, {'last': 'x' * 25}, {'birth': '2001-02-30'},
                {'position': 'G'}, {'type': 'DFD'}, {'gold': 200}, {'gold': 6, 'silver': [6]},
                {'silver': [1, 2, 3, 5, 6, 8]}, {'potential': 'high'}, {'role': 12}, {'speed': 60, 'height': 12}):
        with pytest.raises(core.EditError):
            r.edit_player(p['id'], bad)
        assert bytes(r._db) == before, bad
    with pytest.raises(core.EditError):
        r.edit_player(999999, {'speed': 50})
    assert not r.can_undo and r.edits() == []
    assert r.edit_player(p['id'], {'overall': p['overall']})['changed'] is False and not r.can_undo


def test_letters(roster):
    r = roster
    a, b, c, d = [p['id'] for p in mtl(r) if p['group'] != 'G'][:4]
    for p in mtl(r):
        if p['letter']:
            r.edit_player(p['id'], {'letter': ''})
    for w, letter in ((a, 'C'), (b, 'A'), (c, 'A')):
        r.edit_player(w, {'letter': letter})
    with pytest.raises(core.EditError):
        r.edit_player(d, {'letter': 'A'})
    r.edit_player(d, {'letter': 'C'})           # the C is handed on
    letters = {p['id']: p['letter'] for p in mtl(r)}
    assert [letters[w] for w in (a, b, c, d)] == ['', 'A', 'A', 'C']
    with pytest.raises(core.EditError):
        r.edit_player(next(p['id'] for p in mtl(r) if p['group'] == 'G'), {'letter': 'A'})


# --- moves -----------------------------------------------------------------------------------------
def rows_are_canonical(r):
    """The order the game itself writes: sorted by key, 40 to a team, no gaps."""
    for number, rows in r._world.teams.items():
        assert [row['toWX'] for row in rows] == [40 * (number - 1) + i for i in range(len(rows))]


def only_moved(changed, ids):
    assert set(changed) <= MOVE_TABLES
    assert changed['ubPc']['fields'] <= BIO_MOVE and changed['ubPc']['rows'] <= set(ids)
    assert changed['eGlu']['fields'] <= ROW_MOVE


def test_move_to_another_club(roster, backups):
    r = roster
    p = next(p for p in mtl(r) if p['group'] == 'D' and p['dressed'])
    a, b = len(mtl(r)), len(r.team('TOR')['players'])
    _e, again, changed = through_a_save(r, backups, lambda: r.move_player(p['id'], 'TOR'))
    got = next(q for q in again.team('TOR')['players'] if q['id'] == p['id'])
    assert not got['dressed'] and got['overall'] == p['overall'] and got['letter'] == ''
    assert len(mtl(again)) == a - 1 and len(again.team('TOR')['players']) == b + 1
    only_moved(changed, [p['id']])
    rows_are_canonical(again)
    for team in ('MTL', 'TOR'):
        assert again.lines(team)['readable'] and not again.team(team)['team']['problems']


def test_an_emptied_club_is_seen(roster, backups):
    r = roster
    for p in r.team('SEA')['players']:
        r.release(p['id'])
    for again in (lambda: None, r._world.flush, lambda: r.discard if r.can_redo else None, lambda: r._edit(
            'player', lambda w: (_ for _ in ()).throw(core.EditError('no')))):
        try:
            again()
        except core.EditError:
            pass
        assert any(p['team'] == 32 for p in r.problems()['blocking'])
        assert 'SEA' in {t['code'] for t in r.teams()}
    with pytest.raises(core.SaveError) as e:
        r.save(backups=backups)
    assert e.value.code == 'problems'


def test_a_free_agent_is_listed_once(roster):
    r = roster
    free = r._world
    two = next((w for w in free.named() if free.club(w) == 0 and sum(k not in free.row_of_key for k in free.keys_of.get(w, ())) > 1
                and w in free.rated), None) or r.team(0)['players'][0]['id']
    r._edit('move', lambda w: (w._new_key(two), w.list_free(two)) and ('two keys', [], []))
    r.move_player(two, 'MTL')
    w = r._world
    assert not [k for k in w.keys_of[two] if k in w.free]
    r.release(two)
    w = r._world
    assert len([k for k in w.keys_of[two] if k in w.free]) == 1


def test_names_with_an_underscore_stay_visible(roster):
    r = roster
    p = mtl(r)[0]
    r.edit_player(p['id'], {'last': 'Snake_Case'})
    assert [x['id'] for x in r.search('snakecase')['players']] == [p['id']]


def test_the_newcomer_s_number_gives_way(roster):
    r = roster
    p, q = next((p, q) for p in mtl(r) for q in r.team('TOR')['players'] if p['number'] == q['number'])
    r.move_player(p['id'], 'TOR')
    numbers = {x['id']: x['number'] for x in r.team('TOR')['players']}
    assert numbers[q['id']] == q['number'] != numbers[p['id']]


def test_release_and_sign(roster, backups):
    r = roster
    p = scratch(r, 'MTL')
    _e, again, changed = through_a_save(r, backups, lambda: r.release(p['id']))
    got = again.player(p['id'])
    assert got['team'] == 0 and not got['rostered'] and p['id'] in {q['id'] for q in again.team(0)['players']}
    only_moved(changed, [p['id']])
    assert changed['eGlu']['removed'] == 1 and changed['VoEQ']['added'] == 1 and 'ZBac' not in changed
    again.move_player(p['id'], 50)              # signed by the farm club
    assert again.player(p['id'])['team_name'] == 'Laval' and again.player(p['id'])['parent'] == 'MTL'


def test_trades(roster, backups):
    r = roster
    p = next(p for p in mtl(r) if p['group'] == 'F' and p['dressed'])
    q = next(q for q in r.team('TOR')['players'] if q['group'] == 'F' and q['dressed'])
    was = units_of(r)
    _e, again, changed = through_a_save(r, backups, lambda: r.trade(p['id'], q['id']), undo_the_save=True)
    assert units_of(again) == {k: [q['id'] if w == p['id'] else w for w in row] for k, row in was.items()}
    only_moved(changed, [p['id'], q['id']])
    assert 'VoEQ' not in changed

    two = [x['id'] for x in mtl(r) if x['group'] == 'D'][:2]
    one = [next(x['id'] for x in r.team('BOS')['players'] if x['group'] == 'F')]
    _e, again, changed = through_a_save(r, backups, lambda: r.trade(two, one))
    assert {x['id'] for x in again.team('BOS')['players']} >= set(two)
    assert again.player(one[0])['team_code'] == 'MTL'
    only_moved(changed, two + one)
    rows_are_canonical(again)


def test_refused_moves(roster):
    r = roster
    before = bytes(r._db)
    a, b = mtl(r)[0]['id'], mtl(r)[1]['id']
    leaf = r.team('TOR')['players'][0]['id']
    for call in (lambda: r.trade(a, b), lambda: r.trade([], b), lambda: r.trade([a, a], leaf),
                 lambda: r.move_player(a, 320), lambda: r.move_player(a, 'XYZ'), lambda: r.move_player(a, 5000),
                 lambda: r.move_player(a, 400), lambda: r.move_player(-1, 'TOR')):
        with pytest.raises(core.EditError):
            call()
        assert bytes(r._db) == before
    assert r.move_player(a, 'MTL')['changed'] is False


def test_a_club_that_cannot_dress_is_not_saved(roster, backups):
    r = roster
    goalies = [p['id'] for p in mtl(r) if p['group'] == 'G']
    for g in goalies:
        r.release(g)
    blocking = r.problems()['blocking']
    assert blocking and 'Montreal' in blocking[0]['message'] and blocking[0]['team'] == 16
    with pytest.raises(core.SaveError) as e:
        r.save(backups=backups)
    assert e.value.code == 'problems' and e.value.problems == blocking and not os.path.exists(backups)
    for g in goalies:
        r.undo()
    assert r.problems()['blocking'] == []


@pytest.mark.parametrize('position', ['C', 'LD', 'G'])
@pytest.mark.parametrize('team', [0, 'MTL'])
def test_create(roster, backups, position, team):
    r, made = roster, []
    free = next(n for n in range(98, 0, -1) if n not in {p['number'] for p in mtl(r)})
    spec = {'first': 'Jean-Guy', 'last': 'Tréma', 'position': position, 'birth': '2005-06-07', 'overall': 81, 'team': team,
            'hand': 'R', 'height': 75, 'weight': 210, **({'number': free} if team else {})}
    count = r.info()['players']

    def make():
        made.append(r.create_player(spec))
        return made[0]
    _e, again, changed = through_a_save(r, backups, make)
    got = again.player(made[0]['id'])
    assert (got['first'], got['last'], got['position'], got['overall'], got['hand']) == \
        ('Jean-Guy', 'Tréma', position, 81, 'R')
    values = {f['key']: f['value'] for f in got['fields']}
    assert (values['birth'], values['height'], values['weight']) == ('2005-06-07', 75, 210)
    assert got['gold'] == 0 and got['silver'] == [] and again.info()['players'] == count + 1
    assert got['team_code'] == (team or '') and (not team or got['number'] == free)
    ratings, gear = ('mHuy', 'fMVl') if position == 'G' else ('dSvy', 'xmja')
    assert set(changed) == {'ubPc', ratings, gear, 'ZBac', 'eGlu' if team else 'VoEQ'}
    for tag in changed:
        assert changed[tag]['added'] == 1 and changed[tag]['removed'] == 0
        assert not changed[tag]['fields'] or tag == 'eGlu'
    assert again.search('tréma')['total'] == 1


def test_refused_new_players(roster):
    r = roster
    good = {'first': 'A', 'last': 'B', 'position': 'C', 'birth': '2005-06-07', 'overall': 70}
    before = bytes(r._db)
    for bad in ({'position': 'X'}, {'overall': 20}, {'birth': ''}, {'first': ' '}, {'team': 400}, {'shoe': 12},
                {'team': 'MTL', 'number': mtl(r)[0]['number']}, {'type': 'BUT'}):
        with pytest.raises(core.EditError):
            r.create_player({**good, **bad})
        assert bytes(r._db) == before, bad


# --- lines -----------------------------------------------------------------------------------------
def test_every_line_type(roster, backups):
    """Each unit changed and checked by itself, then all of them through one save."""
    r, old = roster, sound(roster.folder)
    for key in [u.key for u in lineups.UNITS]:
        units, before = units_of(r), bytes(r._db)
        new = list(units[key])
        if key in ('F', 'D', 'G'):
            new[0], new[1] = new[1], new[0]
        else:
            new[-1] = next(w for w in units['F'] + units['D'] if w not in new)
        r.set_lines('MTL', {key: new})
        assert units_of(r) == {**units, key: new}               # this unit, and no other
        after = bytes(r._db)
        changed = diff(before, after)
        assert set(changed) == {'eGlu'} and changed['eGlu']['fields'] <= LINE_FIELDS, key
        r.undo()
        assert bytes(r._db) == before, key
        r.redo()
        assert bytes(r._db) == after, key
    r.save(backups=backups)
    changed = diff(old, sound(r.folder))
    assert set(changed) == {'eGlu'} and changed['eGlu']['fields'] <= LINE_FIELDS
    again = core.open_slot(r.savedata, r.slot)
    assert units_of(again) == units_of(r) and again.problems()['blocking'] == []


def test_the_roster_tool_reads_the_same_lines(roster):
    r = roster
    r.set_lines('MTL', r.auto_lines('MTL')['units'])
    d, units = rostermod.DB(bytearray(r._db)), units_of(r)
    model = type('Model', (), {'d': d})()
    assert their_lineup.check_team(model, 15) == []
    team = their_lineup.Team(model, 15)
    holder = {tag: row for row in team.rows() for tag in team.flags(row)}
    key_of = {d.get(d.L, d.lf, i, 'vfEq'): d.get(d.L, d.lf, i, 'ykFq') for i in range(d.L.n)}
    for mode, _label, _names, tags in slotmap.MODES:
        mine = units[{'EVF': 'F', 'EVD': 'D'}.get(mode, mode)]
        assert [key_of[team.g(holder[t], 'XSWT')] for t in tags] == mine, mode


def test_dressing_a_scratch_hands_on_the_special_teams(roster):
    r = roster
    units, new = units_of(r), scratch(r, 'MTL')['id']
    star = units['F'][1]
    r.set_lines('MTL', {'F': [new if w == star else w for w in units['F']]})
    now = units_of(r)
    for k, row in now.items():
        assert star not in row and None not in row and len(set(row)) == len(row)
        if star in units[k] and k != 'F':
            assert new in row
    assert r.problems()['blocking'] == []


def test_refused_lines(roster):
    r = roster
    units = units_of(r)
    out, stranger = scratch(r, 'MTL')['id'], r.team('TOR')['players'][0]['id']
    before = bytes(r._db)
    f, pp = units['F'], units['PP1']
    for bad in ({'F': f[:11]}, {'F': [f[0], f[0], *f[2:]]}, {'F': [stranger, *f[1:]]}, {'F': [units['G'][0], *f[1:]]},
                {'F': [units['D'][0], *f[1:]]}, {'PP1': [out, *pp[1:]]}, {'PP1': [pp[1], *pp[1:]]},
                {'G': [f[0], units['G'][1]]}, {'F': [None, *f[1:]]}, {'PP9': []}):
        with pytest.raises(core.EditError):
            r.set_lines('MTL', bad)
        assert bytes(r._db) == before, bad


def test_auto_lines_for_whole_leagues(roster):
    r = roster
    for league in ('nhl', 'ahl', 'shl'):
        for t in r.teams(league):
            if t['problems']:
                continue                        # two AHL clubs of one roster have a single goalie
            deal = r.auto_lines(t['number'])['units']
            assert all(len(set(row)) == len(row) for row in deal.values())
            r.set_lines(t['number'], deal)
            assert units_of(r, t['number']) == deal
            assert r.auto_lines(t['number'])['changed'] == []
    assert list(r.auto_lines('MTL', ['PP1'])['units']) == ['PP1']
    assert r.problems()['blocking'] == []


def test_repair(roster, backups):
    r = roster
    for t in r.check_lines_health():
        assert t['repair'] and r.repair_preview(t['number'])['steps'], t
        r.repair_lines(t['number'])
    assert r.check_lines_health() == []
    with pytest.raises(core.EditError):
        r.repair_lines('MTL')

    def break_it(world):                        # two players on one spot, one spot empty, 21 dressed
        rows = world.teams[16]
        idle = next(row for row in rows if not row[lineups.DRESSED])
        idle['XvAa'] = idle[lineups.DRESSED] = 1
        next(row for row in rows if row['fGPW'])['fGPW'] = 0
        return 'broken', [], []
    r._edit('lines', break_it)
    broken = bytes(r._db)
    assert not r.lines('MTL')['readable'] and r.lines('MTL')['units'] == [] and r.problems()['blocking']
    with pytest.raises(core.SaveError):
        r.save(backups=backups)
    assert r.repair_lines('MTL')['changed'] and r.problems()['blocking'] == []
    r.save(backups=backups)
    sound(r.folder)
    assert core.open_slot(r.savedata, r.slot).lines('MTL')['readable']
    r.undo()
    assert bytes(r._db) == broken


def test_a_national_team_s_lines(roster, backups):
    r = roster
    state = r.lines(320)
    assert state['editable'] and state['team']['name'] == 'Canada' and state['readable']
    assert any(p['club'] == 'EDM' for p in state['players'])
    f = units_of(r, 320)['F']
    _e, again, changed = through_a_save(r, backups, lambda: r.set_lines(320, {'F': [f[1], f[0], *f[2:]]}))
    assert set(changed) == {'eGlu'} and units_of(again, 320)['F'][:2] == [f[1], f[0]]


# --- strategy --------------------------------------------------------------------------------------
@pytest.mark.parametrize('field', list(strategy.FIELDS))
def test_every_strategy_field(roster, backups, field):
    r, f = roster, strategy.FIELDS[field]
    old = r.strategy('MTL')
    new = f.top if old['values'][field] != f.top else 0
    if field in ('oz_forecheck', 'forward1_bias1'):          # the rest without the slow save
        _e, again, changed = through_a_save(r, backups, lambda: r.set_strategy('MTL', {field: new}))
    else:
        before = bytes(r._db)
        r.set_strategy('MTL', {field: new})
        again, changed = r, diff(before, bytes(r._db))
    now = again.strategy('MTL')
    assert now['values'] == {**old['values'], field: new} and field not in now['mixed']
    assert set(changed) == {'EeYo'} and changed['EeYo']['fields'] <= set(f.tags) and len(changed['EeYo']['rows']) == 1


def test_strategies_fit_this_save(roster):
    r = roster
    for table in strategy.TABLES:
        for f in strategy.FIELDS.values():
            for tag in f.tags:
                assert f.top < 1 << r._world.fields[table][tag][3], (table, f.field)
    assert strategy.Strategies(r._world.d).out_of_range() == []
    for bad in ({'oz_forecheck': 4}, {'forward1_bias1': 11}, {'pk': 1}, {'pp_pressure': 1}, {'oz_forecheck': None}, {'oz_forecheck': True}):
        with pytest.raises(core.EditError):
            r.set_strategy('MTL', bad)
    assert r.strategy(161)['available'] is False
    with pytest.raises(core.EditError):
        r.set_strategy(161, {'oz_forecheck': 1})


def test_custom_teams_strategies(roster, backups):
    """IEZE, the custom teams' own table: team numbers 401 and on."""
    r = roster
    number = next(n for n in range(401, 523) if r.strategy(n)['available'])
    new = (r.strategy(number)['values']['oz_forecheck'] + 1) % 4
    _e, again, changed = through_a_save(r, backups, lambda: r.set_strategy(number, {'oz_forecheck': new}))
    assert again.strategy(number)['values']['oz_forecheck'] == new and set(changed) == {'IEZE'}


# --- CSV, undo -------------------------------------------------------------------------------------
def test_csv(roster, backups):
    r = roster
    text = r.export_csv()
    assert r.preview_csv(text) == {'players': 0, 'changes': [], 'errors': []}
    lines = text.split('\n')
    head, row, broken = (line.split(',') for line in lines[:3])
    row[head.index('ovr')], broken[head.index('ovr')] = '55', '120'
    edited = '\n'.join([lines[0], ','.join(row), ','.join(broken), '4,No,Body' + ',' * (len(head) - 3)])
    look = r.preview_csv(edited)
    assert look['players'] == 1 and len(look['errors']) == 2 and not r.can_undo
    _e, again, changed = through_a_save(r, backups, lambda: r.import_csv(edited))
    assert again.player(int(row[0]))['overall'] == 55 and set(changed) <= {'dSvy', 'mHuy'}
    with pytest.raises(core.EditError):
        r.preview_csv('a,b\n1,2\n')


def test_undo_redo_and_discard_in_a_row(roster, backups):
    r = roster
    states = [bytes(r._db)]
    p, q = mtl(r)[0]['id'], scratch(r, 'MTL')['id']
    new = {'first': 'A', 'last': 'B', 'position': 'RW', 'birth': '2004-01-01', 'overall': 70, 'team': 'MTL'}
    for act in (lambda: r.edit_player(p, {'overall': 60}), lambda: r.release(q), lambda: r.create_player(new),
                lambda: r.set_strategy('MTL', {'opressure': 0 if r.strategy('MTL')['values']['opressure'] else 1}),
                lambda: r.set_lines('MTL', r.auto_lines('MTL')['units'])):
        assert act()['changed']
        states.append(bytes(r._db))
    assert [e['kind'] for e in r.edits()] == ['lines', 'strategy', 'create', 'release', 'player']
    for state in reversed(states[:-1]):
        r.undo()
        assert bytes(r._db) == state
    with pytest.raises(core.EditError):
        r.undo()
    for state in states[1:]:
        r.redo()
        assert bytes(r._db) == state
    with pytest.raises(core.EditError):
        r.redo()
    r.undo()
    r.undo()
    r.save(backups=backups)
    r.edit_player(p, {'overall': 61})
    assert not r.can_redo
    r.discard()
    assert bytes(r._db) == states[3] and not r.dirty and len(r.edits()) == 3
    r.undo()
    r.discard()                                 # back to the disk, which is past what was undone
    assert bytes(r._db) == states[3] and not r.dirty
    assert [e['kind'] for e in r.edits()] == ['create', 'release', 'player']        # and so are its steps
    r.undo()
    r.edit_player(p, {'potential': 'LOW' if r.player(p)['potential'] != 'LOW' else 'HIGH'})       # as many steps as saved
    r.discard()
    assert bytes(r._db) == states[3] and [e['kind'] for e in r.edits()] == ['create', 'release', 'player']
    r.undo()
    assert bytes(r._db) == states[2]
    r.redo()
    r.edit_player(p, {'overall': 62})
    r.save(backups=backups)
    assert core.open_slot(r.savedata, r.slot).player(p)['overall'] == 62


def test_typed_overall_moves_attributes(roster):
    r = roster
    for group in 'FDG':
        p = next(p for p in mtl(r) if p['group'] == group and p['overall'] < 90)
        before = players.attrs_of(r._world, p['id'])
        r.edit_player(p['id'], {'overall': p['overall'] + 5})
        assert r.player(p['id'])['overall'] == p['overall'] + 5
        assert players.franchise_overall(r._world, p['id']) == p['overall'] + 5
        assert any(v > before[k] for k, v in players.attrs_of(r._world, p['id']).items())


def test_franchise_check_and_fix(roster):
    r = roster
    w = next(p['id'] for p in mtl(r) if p['group'] == 'F' and p['overall'] < 80)
    base = len(players.franchise_check(r._world))
    r._edit('test', lambda wd: (wd.set_rating(w, 'hFLF', wd.overall(w) + 8) or ('x', [], [w])))
    stored = r._world.overall(w)
    assert bool(players.franchise_check(r._world, [w]))
    assert not any(p['rule'] == 'franchise_overall' for p in r.problems()['blocking'])
    assert any(p['rule'] == 'franchise_overall' for p in r.problems()['warnings'])
    quick = r.problems(odd=False)                       # the save and the trial previews only need the damage
    assert quick['blocking'] == r.problems()['blocking']
    assert not any(p['rule'] == 'franchise_overall' for p in quick['warnings'])
    r.franchise_fix(ids=[w])
    assert not bool(players.franchise_check(r._world, [w]))
    assert r._world.overall(w) == stored
    r.undo()
    assert bool(players.franchise_check(r._world, [w]))
    assert r.franchise_check()['count'] >= base


def test_franchise_fix_keeping_attributes(roster):
    r = roster
    w = next(p['id'] for p in mtl(r) if p['group'] == 'F' and p['overall'] < 80)
    r._edit('test', lambda wd: (wd.set_rating(w, 'hFLF', wd.overall(w) + 8) or ('x', [], [w])))
    attrs = players.attrs_of(r._world, w)
    r.franchise_fix(ids=[w], keep='attributes')
    assert players.attrs_of(r._world, w) == attrs
    assert r._world.overall(w) == players.franchise_overall(r._world, w)
