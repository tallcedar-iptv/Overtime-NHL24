"""Season age follows the NHL draft cutoff (September 15), so one draft class is one age."""
from nhl24_core import prospect_data as pd, prospect_model as pm
from tests.core24.test_prospect_data import _prospect


def test_season_age_uses_september_15_cutoff():
    # Same 2026 draft class (born 2007-09-16 .. 2008-09-15): all 17 in 2025-26.
    assert pm._season_age('2007-09-16', '2025-26') == 17
    assert pm._season_age('2007-12-20', '2025-26') == 17
    assert pm._season_age('2008-01-15', '2025-26') == 17
    assert pm._season_age('2008-09-15', '2025-26') == 17
    # The day before the cutoff belongs to the class above.
    assert pm._season_age('2007-09-15', '2025-26') == 18
    # Only a year known: year subtraction, as before.
    assert pm._season_age('2008', '2025-26') == 17


def _with_birth(born):
    p = _prospect()
    p['identity']['birth_date'] = born
    return pd.canonical_to_model_player(p)


def test_birth_month_no_longer_splits_a_draft_class():
    # Two players with identical stats in the same draft class (2027): one born in October, one in March.
    october = pm.evaluate_player(_with_birth('2008-10-21'), as_of='2026-12-23')
    march = pm.evaluate_player(_with_birth('2009-03-01'), as_of='2026-12-23')
    assert october['detail']['age_at_season'] == march['detail']['age_at_season'] == 17
    assert october['projected_peak_ovr'] == march['projected_peak_ovr']
    # Before this fix the October player was aged 18 and lost peak to the age multiplier.
    older = pm.evaluate_player(_with_birth('2008-09-15'), as_of='2026-12-23')
    assert older['detail']['age_at_season'] == 18
    assert older['projected_peak_ovr'] < october['projected_peak_ovr']


def test_seed_first_time_2027_eligibles_are_all_17_in_their_draft_season():
    ds = pd.load_dataset()
    ages, late = set(), 0
    for p in ds['prospects']:
        born = (p.get('identity') or {}).get('birth_date')
        if not born or not ('2008-09-16' <= born <= '2009-09-15'):
            continue
        ages.add(pm._season_age(born, '2026-27'))
        late += born <= '2008-12-31'
    assert ages == {17}
    # These late-2008 birthdays were aged 18 by year subtraction before the fix.
    assert late >= 10
