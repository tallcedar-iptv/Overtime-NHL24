"""The card's draft-class rows count the drafted players who go into the draft after all: those their club has no place
for, and those added from NHL.com."""
from nhl24_core import prospect_data
from overtime_roster.app.prospectupdate_ctl import _class_counts


def _back(p):
    return {**p, 'status': {**p['status'], 'back_in_draft': True}}


def test_drafted_players_back_in_the_draft_and_from_nhl_com_are_in_their_class():
    data = prospect_data.load_dataset()['prospects']
    drafted = [p for p in data if p['status']['roster_status'] == 'drafted_amateur']
    listed = {'prospect_id': 'nhl-9', 'draft_class_year': 2026, 'identity': {'name': 'New Man'},
              'status': {'roster_status': 'drafted_amateur', 'listed_only': True, 'back_in_draft': True,
                         'draft': {'year': 2026, 'round': 2, 'overall': 40, 'team': 'SEA'}}}
    changes = [{'prospect_id': drafted[0]['prospect_id'], 'action': 'add', 'prospect': _back(drafted[0])},
               {'prospect_id': drafted[1]['prospect_id'], 'action': 'add', 'prospect': drafted[1]},
               {'prospect_id': 'nhl-9', 'action': 'add', 'prospect': listed}]
    rows = _class_counts({'changes': changes, 'rights': {'kept': 1}, 'target_year': 2027}, '')
    assert [(r['year'], r['game_year'], r['add']) for r in rows] == [(2027, 2024, 2)]      # the one kept is in none
    rows = _class_counts({'changes': changes, 'target_year': 2027}, '')                  # rights off: all three
    assert [(r['year'], r['add']) for r in rows] == [(2027, 3)]
