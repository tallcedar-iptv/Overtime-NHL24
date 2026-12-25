"""The realistic ratings model beside the Centre Ice preset (nhl24_core/ratings_model.py)."""
import json
import random

import nhl24_core.centre_ice as ci
import nhl24_core.ratings_model as rm
from test_centre_ice_raw import FakeWorld, _data, _mp_row

EDGE = {'speed': 22.4, 'bursts': 40, 'shot': 88, 'avgshot': 53, 'dzone': 0.40}


def _league(n=25, seed=7, special=None):
    """n centres, n wingers and n defencemen on NHL clubs, with spread-out stats; `special` overrides by id."""
    rnd = random.Random(seed)
    specs, cur, prev, edge, placed = [], [], [], {}, {}
    w = 0
    for pos in ('C', 'LW', 'LD'):
        for _ in range(n):
            w += 1
            pid = 9000 + w
            goals = max(0, int(rnd.gauss(12 if pos != 'LD' else 4, 5)))
            kw = dict(goals=goals, xg=max(0.5, goals + rnd.gauss(0, 2)), shots=max(10, int(rnd.gauss(90, 25))),
                      ice=int(rnd.gauss(55000, 9000)), gp=60, I_F_hits=max(0, int(rnd.gauss(50, 25))),
                      I_F_primaryAssists=max(0, int(rnd.gauss(12, 5))), I_F_secondaryAssists=max(0, int(rnd.gauss(9, 4))))
            spec_edge = dict(EDGE, speed=rnd.gauss(22.4, 0.7), bursts=max(0, int(rnd.gauss(40, 20))))
            over = (special or {}).get(w, {})
            kw.update(over.get('mp', {}))
            spec_edge.update(over.get('edge', {}))
            kw['I_F_points'] = kw['goals'] + kw['I_F_primaryAssists'] + kw['I_F_secondaryAssists']
            cur.append(_mp_row(pid=pid, **kw))
            prev.append(_mp_row(pid=pid, season=2025, **kw))
            edge[str(pid)] = spec_edge
            specs.append({'id': w, 'pos': pos, 'club': 1 + (w % 32), 'overall': over.get('overall', 84)})
            placed[w] = ({'nhl': pid, 'position': pos}, 1 + (w % 32))
    world = FakeWorld(specs)
    for wid in range(1, w + 1):
        card, _ = ci.attribute_targets('D' if wid > 2 * n else 'F', 'C', {g: 84 for g in ci.SKATER_GROUPS})
        tags = ci.players.tags('F')
        for key, value in card.items():
            world.set_rating(wid, tags[key], value)
    return world, placed, _data(skater_rows={2026: cur, 2025: prev}, edge=edge)


def test_centre_ice_preset_is_the_unchanged_engine():
    world, placed, data = _league()
    assert rm.plan(world, placed, data, preset='centre_ice') == ci.plan_estimated(world, placed, data)


def test_realistic_rows_keep_the_baseline_and_are_comparable():
    world, placed, data = _league()
    plan = rm.plan(world, placed, data, preset='realistic')
    rated = [r for r in plan['rows'] if r.get('model') == 'realistic']
    assert len(rated) == 75
    for r in rated:
        assert set(r['baseline_groups']) == set(ci.SKATER_GROUPS)
        kind = 'D' if r['position'] in ('LD', 'RD') else 'F'
        assert r['new_overall'] == ci.overall_of(kind, r['groups'])
        assert r['start'] - 6 <= r['new_overall'] <= r['start'] + 8
    summary = rm.compare(plan['rows'])
    assert summary['players'] == 75 and abs(summary['mean_change']) < 3
    json.dumps(plan)


def test_better_shooting_numbers_give_a_better_shoot_group():
    hot = {1: {'mp': {'goals': 35, 'xg': 30, 'shots': 230}, 'edge': {'shot': 98, 'avgshot': 60}}}
    world, placed, data = _league(special=hot)
    by = {r['id']: r for r in rm.plan(world, placed, data, preset='realistic')['rows']}
    others = [by[w]['groups']['shoot'] for w in range(2, 26)]
    assert by[1]['groups']['shoot'] > max(others)


def test_little_ice_time_stays_close_to_the_card():
    hot = {1: {'mp': {'goals': 30, 'xg': 28, 'shots': 200}}, 2: {'mp': {'goals': 3, 'xg': 2.8, 'shots': 20, 'ice': 6000, 'gp': 6}}}
    world, placed, data = _league(special=hot)
    by = {r['id']: r for r in rm.plan(world, placed, data, preset='realistic')['rows']}
    # same scoring rate per minute, a tenth of the ice time: much less movement away from the card (84)
    assert abs(by[2]['groups']['shoot'] - 84) < abs(by[1]['groups']['shoot'] - 84)


def test_age_curve_lowers_an_older_skater_on_skating(monkeypatch):
    world, placed, data = _league()
    strong = {'age': {'weight': 4.0}}           # the synthetic league has a narrow spread; make the shift visible

    def run(ages, cfg):
        monkeypatch.setattr(rm, '_player_age', lambda world, w: ages(w))
        return {r['id']: r for r in rm.plan(world, placed, data, preset='realistic', config_overrides=cfg)['rows']}
    old = run(lambda w: 35 if w == 1 else 25, strong)
    young = run(lambda w: 25, strong)
    assert old[1]['groups']['skate'] < young[1]['groups']['skate']
    off = {'age': {'weight': 0}}
    assert run(lambda w: 35 if w == 1 else 25, off)[1]['groups'] == run(lambda w: 25, off)[1]['groups']


def test_config_overrides_merge_over_the_defaults():
    cfg = rm.config({'caps': {'rise': 3}, 'seasons': {'recency': [1.0, 0.0, 0.0]}})
    assert cfg['caps'] == {'rise': 3, 'drop': 6}
    assert cfg['seasons']['recency'] == [1.0, 0.0, 0.0] and cfg['seasons']['min_minutes'] == 60.0
    assert rm.REALISTIC['caps']['rise'] == 8


def test_blend_seasons_weights_recency_and_minutes():
    a = {'_min': 1000.0, '_gp': 70, 'goals60': 2.0, 'toi_g': 20.0, 'speed': 23.0}
    b = {'_min': 1000.0, '_gp': 70, 'goals60': 1.0, 'toi_g': 10.0, 'speed': 21.0}
    feats, exposure = rm.blend_seasons([a, b, None], [1.0, 0.5, 0.25])
    assert abs(feats['goals60'] - (2.0 + 0.5) / 1.5) < 1e-9
    assert feats['speed'] == 23.0            # Edge numbers: current season only
    assert exposure == 1500.0


def test_small_league_falls_back_to_centre_ice_constants():
    world, placed, data = _league(n=5)
    plan = rm.plan(world, placed, data, preset='realistic')
    rated = [r for r in plan['rows'] if r.get('model') == 'realistic']
    assert len(rated) == 15 and all(1 <= v <= 99 for r in rated for v in r['groups'].values())
