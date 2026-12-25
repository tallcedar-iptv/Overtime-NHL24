"""The prospects docs say where the prospects update puts a prospect, as prospect_update does (CHL/European clubs only)."""
import pathlib
import re

import pytest

from nhl24_core import prospect_update

DOCS = pathlib.Path(__file__).parents[2] / 'docs'


@pytest.mark.parametrize('name', ['PROSPECTS.md', 'PROSPECT_UPDATES.md'])
def test_docs_promise_no_national_team_fallback(name):
    text = ' '.join((DOCS / name).read_text(encoding='utf-8').split())
    assert not re.search(r'national (junior|teams? or leagues)|Top Prospects\)', text), name
    assert 'never a national team' in text.lower(), name


def test_code_places_prospects_on_chl_and_european_clubs_only():
    clubs = {n for key in (*prospect_update.CHL, *prospect_update.EUROPE)
             for n in range(*prospect_update.LEAGUE_TEAMS[key])}
    assert not clubs & set(range(264, 269))
    assert 'never a national team' in prospect_update.__doc__
