"""Skate group kept from the card when NHL Edge has no numbers (centre_ice._predict_skater)."""
import nhl24_core.centre_ice as ci
from test_centre_ice_raw import _mp_row


def test_skate_group_comes_from_the_card_when_edge_has_no_numbers():
    edge = {'speed': 24.2, 'bursts': 120, 'shot': 92, 'avgshot': 55, 'dzone': 0.42}
    club = {'gamesPlayed': 40, 'plusMinus': 4, 'powerPlayGoals': 3, 'shots': 90}
    with_edge = ci.skater_season_features(_mp_row(), edge, club)
    no_edge = ci.skater_season_features(_mp_row(), None, club)
    rec = {'role': 'F', 'gp': 40, 'start': 90, 'prev': None}
    fast, _, _ = ci._predict_skater(dict(rec, cur=with_edge))
    flat, _, _ = ci._predict_skater(dict(rec, cur=no_edge))
    kept, _, _ = ci._predict_skater(dict(rec, cur=no_edge, card_skate=95))
    assert kept['skate'] == 95 and flat['skate'] < 95
    # Edge numbers, when there, still win over the card.
    assert ci._predict_skater(dict(rec, cur=with_edge, card_skate=60))[0]['skate'] == fast['skate']
    # A card read back gives the group the flat mapping wrote.
    card, _ = ci.attribute_targets('F', 'C', {'shoot': 80, 'puck': 81, 'sense': 82, 'skate': 93,
                                              'physical': 84, 'defense': 85})
    assert ci.card_groups('F', card)['skate'] == 93


def test_card_groups_count_faceoffs_only_for_a_centre():
    card, _ = ci.attribute_targets('F', 'C', {g: 84 for g in ci.SKATER_GROUPS})
    card = dict(card, faceoffs=40)      # EA gives wingers and defencemen low face-off values
    assert ci.card_groups('F', card, 'LW')['defense'] == 84
    assert ci.card_groups('F', card, 'C')['defense'] < 84
