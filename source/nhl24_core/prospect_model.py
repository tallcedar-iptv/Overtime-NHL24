"""Prospect rating / potential model (2027 prospects update).

Offline, stdlib only.  Deterministic statistical baseline that consumes basic
box-score seasons (no advanced stats), NHLe league factors, age,
size, draft/consensus pedigree and optional WJC flags, and produces:
  - projected current overall (card overall)
  - projected peak overall (potential ceiling, used for tier selection)
  - potential tier (game `QoMA` / growthtier) in the existing Overtime role words
  - potential likelihood (game `mBef` / growthletter, collapsed to HIGH/MED/LOW -> 1/3/5)
  - player type (game `QgFs` / playerstyle), inferred conservatively
  - six skater / three goalie group ratings -> existing 25/19 card attribute mapping
  - draft-pool fields (isdraftable / draftyear) for created prospects

Deliberately conservative and deterministic.  No network and no I/O.  Group and
attribute mappings match centre_ice.attribute_targets (without `current`) / overall_of so ratings stay
compatible with the Overtime card model.
"""
from __future__ import annotations

import datetime as _dt
import math
import re

MODEL_VERSION = "prospects-0.3"
AS_OF = "2026-12-23"
# Current-overall calibration: stock draft-class players top out around 70-75 OVR (2024 class mean ~57), and the
# game's draft ranking follows current overall. The original prototype formula topped out in the mid-60s, so the
# 2027 class could not head the shifted 2024 draft board. +6 puts the recommended top 50 on the stock draft scale;
# peak/potential is unchanged and the pre-NHL current cap stays 85.
CURRENT_OVR_CALIBRATION = 6

# ---------------------------------------------------------------------------------------------------------------------
# NHLe factors
# The Frozen Tools (dobbersports.com) public NHLe calculator was reachable on 2026-12-23 and lists these factors
# (its page says "NHLe Calculator ... points/gp * factor * 84").  hockeystats.com/draft/nhle was also reachable but
# its NHLe table was client-rendered and not extracted here.  Factors marked ESTIMATE are fallbacks we add for leagues
# the public calculator does not list; they are not validated and must be replaced by hockeystats/frozenpool data or a
# versioned calibration table before production.
LEAGUE_FACTORS = {
    # By definition: an NHL point rate is its own NHL equivalent (it used to fall to UNKNOWN 0.30).
    "NHL": 1.0,
    # Public Frozen Tools table (observed 2026-12-23)
    "AHL": 0.486,
    "NCAA_BIG10": 0.333,
    "NCAA_CCHA": 0.319,
    "CZE": 0.469,
    "NCAA_ECAC": 0.280,
    "NCAA_HOCKEY_EAST": 0.393,
    "KHL": 0.804,
    "NCAA_NCHC": 0.439,
    "OHL": 0.323,
    "QMJHL": 0.284,
    "SHL": 0.596,
    "LIIGA": 0.452,
    "SWISS_NLA": 0.471,
    "NCAA_WCHA": 0.440,
    "WHL": 0.302,
    # ESTIMATE fallbacks (not in the public table above)
    "USHL": 0.32,
    "NTDP": 0.30,
    "BCHL": 0.22,
    "AJHL": 0.20,
    "NAHL": 0.16,
    "SWEDEN_J20": 0.25,
    "FINLAND_U20": 0.25,
    "DEL": 0.45,
    "ALLSVENSKAN": 0.40,
    "MESTIS": 0.35,
    "ECHL": 0.40,
    "USPORTS": 0.35,
    # ESTIMATE fallbacks from the canonical data module's league_strength seed (they used to live only in
    # prospect_data.LEAGUE_FACTORS, so the model rated these leagues at UNKNOWN 0.30 while the derived NHLe
    # features used the values below).
    "MHL": 0.22,
    "VHL": 0.36,
    "SLOVAK": 0.35,
    "ICEHL": 0.38,
    # ESTIMATE: Atlantic Hockey America is the weakest NCAA D-I conference in the public table's family
    # (ECAC 0.280, CCHA 0.319), and Czech U20 sits below Sweden J20 / Finland U20 (0.25 estimates).
    "NCAA_ATLANTIC": 0.24,
    "CZECH_U20": 0.22,
    # ESTIMATE: under-18 leagues sit well below the under-20 ones (0.25).
    "SWEDEN_U18": 0.12,
    "FINLAND_U18": 0.12,
    # A league nobody listed is taken as a weak one, so its scoring cannot lift a player.
    "UNKNOWN": 0.10,
}
LEAGUE_FACTOR_SOURCE = {
    "public": ["AHL", "NCAA_BIG10", "NCAA_CCHA", "CZE", "NCAA_ECAC", "NCAA_HOCKEY_EAST", "KHL", "NCAA_NCHC",
               "OHL", "QMJHL", "SHL", "LIIGA", "SWISS_NLA", "NCAA_WCHA", "WHL"],
    "url": "https://frozenpool.dobbersports.com/frozenpool_nhle.php",
    "observed": "2026-12-23",
    "note": "Frozen Tools calculator formula: round(pts / gp * factor * 84). Factors are point-rate multipliers.",
}

# Rough age-18 expected NHLe PPG in each league (for the 'first year in a new league vs league average' bonus).
# These are design priors, not fitted constants; replace with historical NHLe cohort medians when available.
LEAGUE_EXPECT_F = {
    "OHL": 0.24, "WHL": 0.21, "QMJHL": 0.24, "USHL": 0.18, "NTDP": 0.17,
    "NCAA_HOCKEY_EAST": 0.20, "NCAA_BIG10": 0.18, "NCAA_NCHC": 0.22, "NCAA_ECAC": 0.16,
    "NCAA_CCHA": 0.16, "NCAA_WCHA": 0.18, "SHL": 0.20, "LIIGA": 0.16, "KHL": 0.22,
    "SWISS_NLA": 0.18, "CZE": 0.18, "AHL": 0.28, "ECHL": 0.18, "DEL": 0.16,
    "ALLSVENSKAN": 0.17, "MESTIS": 0.14, "USPORTS": 0.13, "SD": 0.20, "UNKNOWN": 0.20,
}
LEAGUE_EXPECT_D_MULT = 0.55            # defencemen score fewer points; expectation scales down
GOALIE_LEAGUE_SV = {
    "OHL": 0.905, "WHL": 0.905, "QMJHL": 0.900, "USHL": 0.905, "NTDP": 0.910,
    "NCAA_HOCKEY_EAST": 0.905, "NCAA_BIG10": 0.905, "NCAA_NCHC": 0.905, "NCAA_ECAC": 0.905,
    "NCAA_CCHA": 0.905, "NCAA_WCHA": 0.905, "SHL": 0.910, "LIIGA": 0.912, "KHL": 0.918,
    "SWISS_NLA": 0.910, "CZE": 0.912, "AHL": 0.905, "ECHL": 0.905, "DEL": 0.910,
    "ALLSVENSKAN": 0.905, "MESTIS": 0.905, "USPORTS": 0.905, "UNKNOWN": 0.905,
}

# ---------------------------------------------------------------------------------------------------------------------
# Game schema mirrors (from source/nhl24_core/players.py, centre_ice.py and game DB meta)
POSITIONS = ("C", "LW", "RW", "LD", "RD", "G")
ROLE_WEIGHTS = {
    "F": {"shoot": 16, "puck": 16, "sense": 16, "skate": 20, "physical": 10, "defense": 22},
    "D": {"shoot": 9, "puck": 11, "sense": 10, "skate": 11, "physical": 9, "defense": 50},
    "G": {"reflex": 60, "control": 20, "athletics": 20},
}
SKATER_GROUPS = ("shoot", "puck", "sense", "skate", "physical", "defense")
GOALIE_GROUPS = ("reflex", "control", "athletics")
OVERALL_MIN, OVERALL_MAX = 40, 99
ZERO_NHL_GAMES_OVR_CAP = 85        # pre-NHL current overall caps in the 80s; potential stays the limit
OFFSET = 30

# Existing Overtime role words (players.ROLES).  The game stores QoMA values 1..10; Overtime currently edits 1..7 F,
# 1..6 D, 1..5 G.  We clamp prospect tiers to the editable range and flag the lower tiers in notes.
ROLE_WORDS = {
    "F": {1: "Franchise", 2: "Elite", 3: "Top 6 F", 4: "Top 9 F", 5: "Bottom 6 F", 6: "AHL Top 6 F", 7: "AHL Bottom 6 F"},
    "D": {1: "Franchise", 2: "Elite", 3: "Top 4 D", 4: "Top 6 D", 5: "7th D", 6: "AHL Top 2 D"},
    "G": {1: "Franchise", 2: "Elite", 3: "Starter", 4: "Fringe Starter", 5: "Backup"},
}
# Player style codes mirror players.TYPES / GOALIE_TYPES (game QgFs integer values).
TYPE_VALUES = {
    "F": {"GRN": 5, "PLY": 6, "SNP": 7, "PWF": 8, "TWF": 9, "ENF": 10},
    "D": {"DFD": 1, "OFD": 2, "END": 3, "TWD": 4},
    "G": {"STD": 0, "HYB": 1, "BUT": 2},
}
TYPE_NAMES = {
    "DFD": "Defensive defenceman", "OFD": "Offensive defenceman", "END": "Enforcer defenceman",
    "TWD": "Two-way defenceman", "GRN": "Grinder", "PLY": "Playmaker", "SNP": "Sniper",
    "PWF": "Power forward", "TWF": "Two-way forward", "ENF": "Enforcer",
    "STD": "Stand-up", "HYB": "Hybrid", "BUT": "Butterfly",
}

# --- existing centre_ice attribute mapping (copied verbatim for the prototype; production should import it) ----------
SKATER_ATTR_OFFSET = {
    "slapshotAccuracy": -1, "slapshotPower": 2, "wristshotAccuracy": -1, "wristshotPower": 1,
    "deking": 0, "handeye": -1, "passing": 1, "puckControl": 0,
    "acceleration": 0, "agility": 0, "balance": -2, "endurance": -1, "speed": 1,
    "aggression": 0, "bodyChecking": 1, "durability": -2, "fightingSkill": -4, "strength": 1,
    "discipline": -2, "offensiveAwareness": 1, "poise": 0,
    "defensiveAwareness": 1, "faceoffs": 0, "shotBlocking": 0, "stickChecking": 0,
}
GOALIE_ATTR_OFFSET = {
    "glovesideHigh": 0, "glovesideLow": 0, "sticksideHigh": 0, "sticksideLow": 0, "fiveHole": 0,
    "breakaway": 0, "shotRecover": 0, "reboundControl": 0, "angles": 0, "poise": 0,
    "aggressiveness": 0, "speed": 0, "agility": 0, "endurance": 0, "durability": 0, "pokeCheck": 0,
    "passing": 0, "puckplayingFrequency": 0, "vision": 0,
}
VISION_MIX = 0.5
_SKATER_ATTR_GROUP = {
    "slapshotAccuracy": "shoot", "slapshotPower": "shoot", "wristshotAccuracy": "shoot",
    "wristshotPower": "shoot", "deking": "puck", "handeye": "puck", "passing": "puck",
    "puckControl": "puck", "acceleration": "skate", "agility": "skate", "balance": "skate",
    "endurance": "skate", "speed": "skate", "aggression": "physical", "bodyChecking": "physical",
    "durability": "physical", "fightingSkill": "physical", "strength": "physical",
    "discipline": "sense", "offensiveAwareness": "sense", "poise": "sense",
    "defensiveAwareness": "defense", "faceoffs": "defense", "shotBlocking": "defense",
    "stickChecking": "defense",
}
_GOALIE_ATTR_GROUP = {
    "glovesideHigh": "reflex", "glovesideLow": "reflex", "sticksideHigh": "reflex",
    "sticksideLow": "reflex", "fiveHole": "reflex", "breakaway": "reflex", "shotRecover": "reflex",
    "reboundControl": "control", "angles": "control", "poise": "control",
    "aggressiveness": "athletics", "speed": "athletics", "agility": "athletics",
    "endurance": "athletics", "durability": "athletics", "pokeCheck": "athletics",
    "passing": "athletics", "puckplayingFrequency": "athletics",
}
# Attribute group profile offsets from player type (design values; applied around the overall).
TYPE_GROUP_OFFSETS = {
    "SNP": {"shoot": 4, "puck": -1, "sense": 2, "skate": 1, "physical": 0, "defense": -3},
    "PLY": {"shoot": -2, "puck": 4, "sense": 4, "skate": 1, "physical": -1, "defense": -2},
    "PWF": {"shoot": 2, "puck": 0, "sense": 1, "skate": -1, "physical": 5, "defense": 0},
    "GRN": {"shoot": -3, "puck": -2, "sense": -1, "skate": 0, "physical": 4, "defense": 2},
    "TWF": {"shoot": 0, "puck": 1, "sense": 2, "skate": 1, "physical": 0, "defense": 2},
    "ENF": {"shoot": -4, "puck": -3, "sense": -2, "skate": -1, "physical": 6, "defense": 1},
    "OFD": {"shoot": 3, "puck": 3, "sense": 2, "skate": 2, "physical": -1, "defense": -4},
    "DFD": {"shoot": -3, "puck": -2, "sense": 0, "skate": -1, "physical": 3, "defense": 5},
    "TWD": {"shoot": 0, "puck": 1, "sense": 1, "skate": 1, "physical": 1, "defense": 4},
    "END": {"shoot": -4, "puck": -3, "sense": -2, "skate": -2, "physical": 6, "defense": 0},
}
GOALIE_GROUP_OFFSETS = {
    "HYB": {"reflex": 2, "control": 0, "athletics": 0},
    "BUT": {"reflex": 1, "control": 1, "athletics": 0},
    "STD": {"reflex": 0, "control": 2, "athletics": -1},
}


# ---------------------------------------------------------------------------------------------------------------------
# Potential: the game's tier (QoMA, 1 best) and likelihood (mBef, 1 best to 6).  The Franchise draft board sorts by the
# tier first, then the likelihood and the overall.  A fitted replacement only has to keep these two signatures.

# Everybody is put on one scale first: his place, as a pick in an ordinary NHL draft (1 best).  It comes from his NHL
# pick, a public ranking or a junior draft pick, moved by how much he scores for that place and age.  The place then
# gives the current overall, the role and the likelihood for the years left to his draft.

# FITTED on the 2008 to 2019 NHL drafts: draft tables and career tables from the players' en.wikipedia.org articles
# (text CC BY-SA 4.0, read 2026-12-25) with the published league factors above.  x = ln(points a game x factor), the
# season before at half weight.
#   typical: x of a drafted player = a + b ln(place) + c age;   guess: ln(place) = a + b x + c age;
#   move: steps of ln(place) for one step of x above typical.
PLACE_FIT = {
    "F": {"typical": (-4.176, -0.210, 0.194), "guess": (-8.416, -1.203, 0.586), "move": 0.52},
    "D": {"typical": (-4.762, -0.216, 0.197), "guess": (-7.762, -0.760, 0.566), "move": 0.48},
}
# The same fit for players still outside the NHL one, two and three seasons after their draft: (typical, move).
PLACE_FIT_AFTER = {
    "F": {1: ((-2.322, -0.206, 0.096), 1.03), 2: ((-0.566, -0.193, 0.005), 1.79), 3: ((-1.653, -0.175, 0.049), 2.17)},
    "D": {1: ((-3.741, -0.216, 0.144), 0.74), 2: ((-3.622, -0.223, 0.138), 0.77), 3: ((-4.836, -0.417, 0.227), 0.71)},
}
# ESTIMATE, set by hand from here on.  The overall by place is the spread of the game's own classes one to four years
# out; it is written as the value before CURRENT_OVR_CALIBRATION.
PLACE_POINTS = (1, 5, 10, 32, 64, 100, 200)
PLACE_OVERALL = {0: (70, 66, 64, 61, 56, 52, 48), 1: (65, 60, 57, 54, 51, 49, 46), 2: (62, 60, 57, 53, 50, 48, 44),
                 3: (57, 56, 55, 51, 49, 47, 44)}
PLACE_ROLE = {0: ((2, 4), (3, 39), (4, 89), (5, 199)), 1: ((2, 5), (3, 20), (4, 55), (5, 145)),
              2: ((2, 6), (3, 14), (4, 40), (5, 165)), 3: ((2, 2), (3, 10), (4, 55), (5, 165))}
# What the game itself shows as the peak for each role and likelihood 1 to 6.
GAME_PEAK = {1: (95, 95, 95, 95, 95, 95), 2: (93, 91, 89, 88, 87, 87), 3: (86, 85, 83, 82, 81, 80),
             4: (80, 80, 79, 78, 78, 76), 5: (77, 77, 76, 75, 73, 65), 6: (74, 73, 71, 70, 69, 69)}
NO_PLACE = 250.0                        # a player with nothing to go on: the bottom of the scale
NO_PLACE_STEP = 0.7                     # on no list though scouts look at his age group: his scoring place, later by e^0.7
NO_PLACE_BEST = {0: 33.0, 1: 20.0, 2: 8.0, 3: 8.0}
GOALIE_STEP = 20.0                      # steps of ln(place) for 1.000 of save percentage above the league
OLDER_STEP, OLDER_MOST = 1.0, 4.0       # current overall for each year past 18


def potential_tier(place, to_draft):
    """The role code (QoMA) for a place, this many years before the draft."""
    return next((code for code, last in PLACE_ROLE[to_draft] if place < last + 0.5), 6)


def potential_likelihood(tier, place, to_draft, sure):
    """How likely he is to reach the role: 1 (best) to 6.  One step lower when his place or his stats are thin."""
    if tier == 2 and place < 1.5 and sure and to_draft == 0:
        return 1
    if tier >= 6:
        return 5 if sure else 6
    first = {2: 1}.get(tier) or dict(PLACE_ROLE[to_draft])[tier - 1] + 1
    share = math.log(place / first) / math.log((dict(PLACE_ROLE[to_draft])[tier] + 0.5) / first)
    return int(_clip(2 + math.floor(3 * _clip(share, 0.0, 0.999)) + (0 if sure else 1), 2, 6))


# A junior league's draft is evidence of its own, never an NHL ranking.  Three leagues of like size draft the same
# age group, so pick p is worth about place 3p, stretched by the league's public scoring factor against the OHL's.
# Import picks are older players from many countries and get a longer stretch.
JUNIOR_PLACE = 3.0
JUNIOR_STRETCH = {"OHL": 1.0, "WHL": 0.323 / 0.302, "QMJHL": 0.323 / 0.284, "CHL_IMPORT": 1.5}
JUNIOR_WEIGHT = 0.5                     # its share of the bonus an NHL ranking of that place gives


def junior_place(player):
    """(place, label) of his junior draft pick on the scale of a public list, or (None, "")."""
    junior = player.get("junior_draft") or {}
    pick, league = junior.get("overall"), str(junior.get("league") or "").upper()
    if not isinstance(pick, int) or isinstance(pick, bool) or pick < 1 or league not in JUNIOR_STRETCH:
        return None, ""
    return max(1.0, JUNIOR_PLACE * pick * JUNIOR_STRETCH[league]), f"{league} {junior.get('year')} draft pick {pick}"


def _place(player):
    """(place, label): his NHL pick, else his place on the public lists, else his junior draft pick."""
    pick, rank = (player.get("draft") or {}).get("pick"), player.get("consensus_rank")
    for value, label in ((pick, "NHL draft pick"), (rank, "public ranking")):
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return float(value), label
    return junior_place(player)


def _place_bonus(place):
    return (4.0 if place <= 5 else 3.0 if place <= 15 else 2.0 if place <= 32 else 1.0 if place <= 62
            else 0.0 if place <= 125 else -1.0)


def _years_to_draft(player, as_of):
    eligible = re.fullmatch(r"eligible_([0-9]{4})", str(player.get("status") or "").lower())
    return int(_clip(int(eligible.group(1)) - int(_season_of(as_of)[:4]) - 1, 0, 3)) if eligible else 0


def _likelihood_block(value):
    value = int(_clip(value, 1, 6))
    letter = "HIGH" if value == 1 else "MED" if value <= 4 else "LOW"      # as players.potential() reads mBef
    return {"value": letter, "word": letter.capitalize(), "raw_field_value": value, "raw_field": "mBef"}


# ---------------------------------------------------------------------------------------------------------------------
# Helpers
def group_of(position: str) -> str:
    return "G" if position == "G" else "D" if position in ("LD", "RD", "D") else "F"


def _num(value, default=0.0):
    if value is None or isinstance(value, bool):
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _clip(value, low, high):
    return low if value < low else high if value > high else value


def _round_half_up(value):
    return int(math.floor(value + 0.5))


def _age(born: str, on: str):
    y, m, d = (int(x) for x in born.split("-"))
    now = _dt.date.fromisoformat(on)
    return now.year - y - ((now.month, now.day) < (m, d))


def _season_age(born: str, season: str) -> int:
    try:
        year = int(str(season)[:4])
    except (TypeError, ValueError):
        year = int(AS_OF[:4])
    return year - int(str(born)[:4])


def _season_gp(season):
    return _num(season.get("gp"))


def _nhl_games(player):
    """Regular-season NHL games in the seasons handed to the model."""
    return sum(_season_gp(s) for s in (player.get("seasons") or [])
               if str(s.get("league") or "").upper() == "NHL")


def _season_points(season):
    if season.get("pts") is not None:       # points whose goals and assists are not all known
        return _num(season.get("pts"))
    return _num(season.get("g")) + _num(season.get("a"))


def _season_ppg(season):
    gp = _season_gp(season)
    return _season_points(season) / gp if gp > 0 else 0.0


def _factor(league: str):
    key = str(league or "UNKNOWN").upper()
    if key in LEAGUE_FACTORS:
        return LEAGUE_FACTORS[key], key == "NHL" or key in LEAGUE_FACTOR_SOURCE["public"]
    return LEAGUE_FACTORS["UNKNOWN"], False


def _expect_nhle(league: str, group: str):
    key = str(league or "UNKNOWN").upper()
    base = LEAGUE_EXPECT_F.get(key, LEAGUE_EXPECT_F["UNKNOWN"])
    return base * (LEAGUE_EXPECT_D_MULT if group == "D" else 1.0)


def _goalie_sv_base(league: str):
    return GOALIE_LEAGUE_SV.get(str(league or "UNKNOWN").upper(), GOALIE_LEAGUE_SV["UNKNOWN"])


# ---------------------------------------------------------------------------------------------------------------------
# Pedigree / draftable pool
def _pedigree(player):
    """(peak_ovr_bonus, label, known, is_draftable_default, draft_year_value) from draft/rank fields."""
    draft = player.get("draft") or {}
    status = str(player.get("status") or draft.get("status") or "").lower()
    pick = draft.get("pick")
    rnd = draft.get("round")
    year = draft.get("year")
    rank = player.get("consensus_rank", draft.get("consensus_rank"))
    known = False
    label = "unknown"
    bonus = 0.0
    if isinstance(rank, int) and not isinstance(rank, bool) and rank > 0:
        known, label = True, f"consensus #{rank}"
        bonus = 4.0 if rank <= 5 else 3.0 if rank <= 15 else 2.0 if rank <= 32 else 1.0 if rank <= 62 else 0.0 if rank <= 125 else -1.0
    if isinstance(pick, int) and not isinstance(pick, bool) and pick > 0:
        known = True
        label = f"{year} round {rnd or '?'} pick {pick}"
        pbonus = 4.0 if pick <= 5 else 3.0 if pick <= 15 else 2.0 if pick <= 32 else 1.0 if pick <= 62 else 0.0 if pick <= 125 else -1.0 if pick <= 224 else -2.0
        bonus = pbonus          # the actual draft slot wins over a ranking if both are present
    elif isinstance(rnd, int) and not isinstance(rnd, bool) and rnd > 0 and not known:
        known, label = True, f"{year} round {rnd}"
        bonus = 2.0 if rnd == 1 else 1.0 if rnd == 2 else 0.0 if rnd <= 4 else -1.0
    junior, junior_label = junior_place(player)
    if not known and junior is not None:
        known, label = True, junior_label
        bonus = JUNIOR_WEIGHT * max(0.0, _place_bonus(junior))
    if not known and status not in ("eligible", "undrafted", ""):
        known = True
        label = status
    # A created/undrafted prospect with no pick/rank is not punished beyond -1.5 (avoid throwing away unknowns).
    if not known:
        bonus = -1.5 if status in ("undrafted", "overage", "created") else 0.0
        label = "undrafted/no ranking"
    eligible = re.fullmatch(r"eligible_([0-9]{4})", status)       # any draft class: eligible_2027 to eligible_2031
    draftable = bool(eligible) or status in ("eligible", "draftable")
    if draftable:
        dy = int(eligible.group(1)) - 1900 if eligible else (int(year) - 1900 if isinstance(year, int) else 127)
    elif isinstance(year, int) and year > 1900:
        dy = year - 1900
    else:
        dy = 255
    return bonus, label, known, draftable, dy


# ---------------------------------------------------------------------------------------------------------------------
# Confidence
def _confidence(player, group, seasons, kind, league_known):
    cur = seasons[0] if seasons else {}
    prev = seasons[1] if len(seasons) > 1 else None
    gp_cur, gp_prev = _season_gp(cur), _season_gp(prev) if prev else 0.0
    need = 15 if group == "G" else 20
    reasons = []
    if not seasons or gp_cur <= 0:
        return "skipped", "no season stats"
    if gp_cur < 10 and gp_prev < 10:
        return "skipped", "fewer than 10 games in either of the two seasons"
    if not league_known:
        reasons.append("unknown league factor")
    if not _pedigree(player)[2]:
        reasons.append("no draft slot or ranking")
    if prev is None or gp_prev < 10:
        reasons.append("only one usable season")
    elif gp_cur < need or gp_prev < need:
        reasons.append("one season under the games threshold")
    if group == "G":
        reasons.append("goalie box stats are noisy without shot quality")
    if group in ("D", "G"):
        reasons.append("defence/athleticism not observed in box stats")
    age_cur = _season_age(player.get("birth_date") or "2000-01-01", cur.get("season") or "")
    if age_cur <= 17:
        reasons.append("very young: long projection horizon")
    if age_cur >= 22:
        reasons.append("overage: limited projection horizon")
    total_gp = gp_cur + gp_prev
    if not reasons and total_gp >= (70 if group == "G" else 50):
        return "high", "two seasons with enough games, known league and pedigree"
    # medium if we have two seasons or one full season with known league
    if gp_prev >= 10 and gp_cur >= 15 or gp_cur >= 30:
        return "medium", "; ".join(reasons)
    return "low", "; ".join(reasons) or "thin sample"


# ---------------------------------------------------------------------------------------------------------------------
# Skater model
GROWTH_F = ((17, 1.55), (18, 1.42), (19, 1.28), (20, 1.16), (21, 1.07), (22, 1.00), (99, 0.95))
GROWTH_D = ((17, 1.45), (18, 1.35), (19, 1.22), (20, 1.12), (21, 1.04), (22, 0.98), (99, 0.93))
READINESS = ((17, 0.85), (18, 0.95), (19, 1.05), (20, 1.15), (21, 1.25), (99, 1.35))


def _table(table, age):
    for limit, value in table:
        if age <= limit:
            return value
    return table[-1][1]


def _age_mult(age):
    # Younger players producing at the same NHLe are more impressive; older overagers less so.
    return _clip(1.0 + (19 - age) * 0.04, 0.88, 1.12)


def _soft_cap(ovr, knee=92.0, top=97.0):
    if ovr <= knee:
        return ovr
    return min(top, knee + (ovr - knee) * 0.5)


def _skater(player, group, seasons, confidence):
    cur = seasons[0]
    prev = seasons[1] if len(seasons) > 1 else None
    league_cur = str(cur.get("league") or "UNKNOWN").upper()
    f_cur, known_cur = _factor(league_cur)
    ppg_cur = _season_ppg(cur)
    nhle_cur = ppg_cur * f_cur
    gp_cur = _season_gp(cur)

    prior_info = None
    if prev and _season_gp(prev) > 0:
        league_prev = str(prev.get("league") or "UNKNOWN").upper()
        f_prev, known_prev = _factor(league_prev)
        nhle_prev = _season_ppg(prev) * f_prev
        gp_prev = _season_gp(prev)
        prior_info = {"league": league_prev, "gp": gp_prev, "ppg": _season_ppg(prev), "nhle_ppg": nhle_prev,
                      "factor": f_prev}
        same_league = league_prev == league_cur
        changed = not same_league
        jumped_up = f_cur > f_prev * 1.15
    else:
        nhle_prev = None
        gp_prev = 0.0
        same_league = False
        changed = True          # first year in this league in our data
        jumped_up = False

    # Blend current and prior: 70/30 default, weighted by games; prior-only fallback for a lost season.
    if nhle_prev is not None and gp_prev >= 10:
        w_cur = _clip((0.70 * gp_cur) / (0.70 * gp_cur + 0.30 * gp_prev), 0.55, 0.85)
        if gp_cur < 10:
            w_cur, gp_cur_eff = 0.25, 10.0
        else:
            gp_cur_eff = gp_cur
        base_nhle = w_cur * nhle_cur + (1 - w_cur) * nhle_prev
        delta = nhle_cur - nhle_prev
    else:
        w_cur = _clip(gp_cur / (gp_cur + 12.0), 0.0, 0.9) if gp_cur > 0 else 0.0
        base_nhle = nhle_cur
        delta = None
        gp_cur_eff = gp_cur
        if nhle_prev is not None and gp_cur < 10:
            base_nhle = 0.5 * nhle_cur + 0.5 * nhle_prev

    # Exposure shrinkage to the league expectation when the sample is small.
    expect = _expect_nhle(league_cur, group)
    if gp_cur < 10 and gp_prev < 10:
        base_nhle = expect
    elif gp_cur < 20 and nhle_prev is None:
        base_nhle = expect + (base_nhle - expect) * (gp_cur / (gp_cur + 12.0))

    # Trend / adaptation: reward big positive swings and first-year adaptation above league average; damp negatives.
    adapt = 0.0
    if delta is not None and gp_cur >= 10 and gp_prev >= 10:
        pos = max(0.0, delta)
        neg = min(0.0, delta)
        if changed and jumped_up:
            # Up a level: reward carrying production up, do not punish a modest drop as hard.
            adapt = 0.20 * _clip(pos, 0.0, 0.35) + 0.10 * _clip(neg, -0.20, 0.0)
        elif changed:
            adapt = 0.15 * _clip(pos, 0.0, 0.35) + 0.075 * _clip(neg, -0.20, 0.0)
        else:
            adapt = 0.20 * _clip(pos, 0.0, 0.40) + 0.10 * _clip(neg, -0.20, 0.0)
    swing_vs_expect = nhle_cur - expect
    if changed and gp_cur >= 10:
        # First year in a new league: reward adaptation above the league/age average more than we punish below it.
        if swing_vs_expect > 0:
            adapt += 0.12 * _clip(swing_vs_expect, 0.0, 0.30)
        else:
            adapt += 0.06 * _clip(swing_vs_expect, -0.15, 0.0)

    age_cur = _season_age(player["birth_date"], cur.get("season", ""))
    adj = (base_nhle + adapt) * _age_mult(age_cur)
    # WJC is a small tournament sample: cap its influence to +-1.5 peak OVR later.
    wjc_adj = 0.0
    flags = player.get("flags") or {}
    wjc_gp = _num(flags.get("wjc_gp"))
    wjc_pts = _num(flags.get("wjc_pts"))
    if wjc_gp >= 4:
        wpp = wjc_pts / wjc_gp
        if wpp >= 1.0:
            wjc_adj = 1.5
        elif wpp >= 0.5:
            wjc_adj = 0.75
        elif wpp < 0.25:
            wjc_adj = -0.5

    ped_bonus, ped_label, ped_known, draftable, draft_year = _pedigree(player)
    height, weight = _num(player.get("height_in")), _num(player.get("weight_lb"))
    size_adj = 0.0
    if height >= 74 and weight >= 200:
        size_adj = 0.75
    elif height and height < 69 and weight and weight < 175:
        size_adj = -0.5
    if player.get("size_bonus") is not None:       # optional explicit scouting override (beta feature)
        size_adj = _num(player.get("size_bonus"), size_adj)

    growth = _table(GROWTH_F if group == "F" else GROWTH_D, age_cur)
    # Pedigree slightly lifts the development multiplier too (top picks get more chances/upside).
    growth = _clip(growth + 0.05 * _clip(ped_bonus, -2, 4), 0.88, 1.65)

    if group == "F":
        peak_nhl_ppg = adj * growth
        peak_raw = 62.0 + 30.0 * peak_nhl_ppg + ped_bonus + size_adj + wjc_adj
    else:
        peak_d_ppg = adj * growth
        peak_raw = 66.0 + 48.0 * peak_d_ppg + ped_bonus + size_adj + wjc_adj
    peak_ovr = _clip(_round_half_up(_soft_cap(peak_raw)), 45, 97)

    # Current/readiness overall: lower than peak, driven by current NHLe and age; game stock U21 OVR is mostly 50-70.
    readiness = _table(READINESS, age_cur)
    if group == "F":
        current_raw = 54.0 + CURRENT_OVR_CALIBRATION + 18.0 * adj * readiness + 0.5 * ped_bonus + 0.4 * size_adj
    else:
        current_raw = 54.0 + CURRENT_OVR_CALIBRATION + 26.0 * adj * readiness + 0.45 * ped_bonus + 0.3 * size_adj
    current_ovr = _clip(_round_half_up(current_raw), 40, 94)
    # Keep a sensible gap for very young players and never let current exceed peak.
    min_gap = 2 if age_cur >= 21 else 4
    current_ovr = min(current_ovr, peak_ovr - min_gap)
    current_ovr = max(OVERALL_MIN, current_ovr)

    detail = {
        "league": league_cur, "league_factor": f_cur, "league_factor_known": known_cur,
        "gp_cur": gp_cur, "ppg_cur": round(ppg_cur, 4), "nhle_ppg_cur": round(nhle_cur, 4),
        "prior": prior_info, "weight_cur": round(w_cur, 3),
        "base_nhle": round(base_nhle, 4), "adaptation_term": round(adapt, 4),
        "swing_vs_league_expect": round(swing_vs_expect, 4), "league_expect_nhle": round(expect, 4),
        "first_year_in_league": changed, "league_jump_up": jumped_up,
        "age_at_season": age_cur, "age_mult": round(_age_mult(age_cur), 3),
        "growth_mult": round(growth, 3), "pedigree": ped_label, "pedigree_bonus": ped_bonus,
        "wjc_adj": wjc_adj, "size_adj": size_adj,
        "adjusted_nhle_ppg": round(adj, 4),
        "peak_nhl_ppg": round(adj * growth, 4),
        "draftable_default": draftable, "draft_year_value": draft_year,
    }
    return current_ovr, peak_ovr, detail


# ---------------------------------------------------------------------------------------------------------------------
# Goalie model
def _goalie(player, seasons, confidence):
    cur = seasons[0]
    prev = seasons[1] if len(seasons) > 1 else None
    league_cur = str(cur.get("league") or "UNKNOWN").upper()
    base_sv = _goalie_sv_base(league_cur)
    gp_cur = _season_gp(cur)
    sv_raw = cur.get("sv_pct")
    missing_sv = sv_raw is None
    sv_cur = base_sv if missing_sv else _num(sv_raw, base_sv)
    if sv_cur > 1.0:
        sv_cur /= 100.0
    # Shrink save percentage toward the league mean by an estimated shot volume (~30 shots/game).
    # A missing save percentage means the league baseline, not 0.0 (0.0 would rate a goalie as if every shot scored).
    shots = max(0.0, _num(cur.get("shots_against"), gp_cur * 30.0))
    k_sv = 300.0
    sv_shrunk = (sv_cur * shots + base_sv * k_sv) / (shots + k_sv) if shots > 0 else base_sv
    sv_prev_shrunk = None
    if prev and _season_gp(prev) > 0:
        prev_raw = prev.get("sv_pct")
        sv_prev = base_sv if prev_raw is None else _num(prev_raw, base_sv)
        if sv_prev > 1.0:
            sv_prev /= 100.0
        shots_prev = max(0.0, _num(prev.get("shots_against"), _season_gp(prev) * 30.0))
        sv_prev_shrunk = (sv_prev * shots_prev + base_sv * k_sv) / (shots_prev + k_sv)
    if sv_prev_shrunk is not None and gp_cur >= 10:
        sv_use = 0.70 * sv_shrunk + 0.30 * sv_prev_shrunk
    else:
        sv_use = sv_shrunk
    # z-like scale: a .015 save% edge is about +1.25 at prospect level.
    sv_z = _clip((sv_use - base_sv) / 0.012, -2.5, 2.5)
    age_cur = _season_age(player["birth_date"], cur.get("season", ""))
    ped_bonus, ped_label, ped_known, draftable, draft_year = _pedigree(player)
    height = _num(player.get("height_in"))
    size_adj = 1.0 if height >= 75 else 0.0
    age_adj = 2.0 if age_cur <= 18 else 1.0 if age_cur == 19 else 0.0 if age_cur == 20 else -1.5
    flags = player.get("flags") or {}
    wjc_gp = _num(flags.get("wjc_gp"))
    wjc_adj = _num(flags.get("wjc_adj"), 0.0)
    if wjc_gp >= 3 and flags.get("wjc_sv_pct") is not None:
        # Tournament SV% is a short sample: shrink it hard toward the league baseline and cap its peak effect.
        wjc_sv = _num(flags.get("wjc_sv_pct"), base_sv)
        if wjc_sv > 1.0:
            wjc_sv /= 100.0
        wjc_shots = max(0.0, _num(flags.get("wjc_shots_against"), wjc_gp * 25.0))
        wjc_shrunk = (wjc_sv * wjc_shots + base_sv * 120.0) / (wjc_shots + 120.0) if wjc_shots > 0 else base_sv
        wjc_adj = _clip((wjc_shrunk - base_sv) / 0.012, -1.5, 2.0)
    peak_raw = 81.0 + 5.0 * sv_z + ped_bonus + size_adj + age_adj + wjc_adj
    peak_ovr = _clip(_round_half_up(_soft_cap(peak_raw, knee=90.0, top=96.0)), 45, 96)
    readiness = _table(READINESS, age_cur)
    current_raw = 56.0 + CURRENT_OVR_CALIBRATION + 5.0 * sv_z * readiness + 0.4 * ped_bonus + 0.3 * size_adj + (2.0 if age_cur <= 19 else 0.0) + 0.4 * wjc_adj
    current_ovr = _clip(_round_half_up(current_raw), 40, 92)
    min_gap = 2 if age_cur >= 21 else 4
    current_ovr = min(current_ovr, peak_ovr - min_gap)
    current_ovr = max(OVERALL_MIN, current_ovr)
    detail = {
        "league": league_cur, "league_factor": LEAGUE_FACTORS.get(league_cur, LEAGUE_FACTORS["UNKNOWN"]),
        "league_factor_known": False, "gp_cur": gp_cur, "sv_pct_cur": round(sv_cur, 4),
        "sv_pct_missing": missing_sv,
        "sv_league_base": base_sv, "sv_shrunk": round(sv_shrunk, 4), "sv_used": round(sv_use, 4),
        "sv_z": round(sv_z, 3), "age_at_season": age_cur, "pedigree": ped_label,
        "pedigree_bonus": ped_bonus, "size_adj": size_adj, "age_adj": age_adj, "wjc_adj": wjc_adj,
        "draftable_default": draftable, "draft_year_value": draft_year,
    }
    return current_ovr, peak_ovr, detail


def ages_ok(age):
    return age <= 19


# ---------------------------------------------------------------------------------------------------------------------
# Type
NO_SPLIT_SHARE = {"F": 0.36, "D": 0.45}     # goals per point when only the points are known: a two-way player


def _infer_type(player, group, seasons):
    if group == "G":
        return "HYB"
    cur = seasons[0]
    prev = seasons[1] if len(seasons) > 1 else {}
    goals = _num(cur.get("g")) + _num(prev.get("g"))
    assists = _num(cur.get("a")) + _num(prev.get("a"))
    known = goals + assists
    pts = _season_points(cur) + _season_points(prev)
    gp = _season_gp(cur) + (_season_gp(prev) if prev else 0.0)
    gshare = goals / known if known > 0 else NO_SPLIT_SHARE[group] if pts > 0 else 0.5
    pim_pg = (_num(cur.get("pim")) + _num(prev.get("pim"))) / gp if gp > 0 else 0.0
    height, weight = _num(player.get("height_in")), _num(player.get("weight_lb"))
    big = height >= 74 and weight >= 205
    huge = height >= 76 and weight >= 215
    ppg = pts / gp if gp > 0 else 0.0
    if group == "F":
        if huge and pim_pg >= 1.5 and ppg < 0.35:
            return "ENF"
        if big and gshare >= 0.40:
            return "PWF"
        if gshare >= 0.50:
            return "SNP"
        if gshare <= 0.32:
            return "PLY"
        if ppg < 0.30 and (pim_pg >= 1.0 or big):
            return "GRN"
        return "TWF"
    # D
    if ppg < 0.25 and pim_pg >= 2.0:
        return "END"
    if ppg >= 0.25 and gshare < 0.45:
        return "OFD"
    if ppg < 0.12 and big:
        return "DFD"
    return "TWD"


# ---------------------------------------------------------------------------------------------------------------------
# Groups and attribute mapping
def overall_of(role, groups):
    weights = ROLE_WEIGHTS[role]
    total = sum(w * groups[k] for k, w in weights.items())
    return max(OVERALL_MIN, min(OVERALL_MAX, (total + OFFSET) // 100))


def groups_for_projection(group, position, current_ovr, type_code, confidence):
    """Group ratings around the projected current overall, tilted by player type."""
    order = GOALIE_GROUPS if group == "G" else SKATER_GROUPS
    offsets = GOALIE_GROUP_OFFSETS.get(type_code, GOALIE_GROUP_OFFSETS["HYB"]) if group == "G" else \
        TYPE_GROUP_OFFSETS.get(type_code, TYPE_GROUP_OFFSETS["TWF"])
    scale = {"high": 1.0, "medium": 0.75, "low": 0.5, "skipped": 0.25}.get(confidence, 0.5)
    base = {g: max(1, min(99, int(round(current_ovr + offsets.get(g, 0) * scale)))) for g in order}
    # Solve a uniform shift so the proven overall formula lands on current_ovr.
    delta = 0
    while overall_of(group, base) != current_ovr and abs(delta) < 99:
        step = 1 if overall_of(group, base) < current_ovr else -1
        base = {g: max(1, min(99, base[g] + step)) for g in order}
        delta += 1
    return {g: base[g] for g in order}


def attribute_targets(group, pos, groups):
    """Same as centre_ice.attribute_targets without `current` (ESTIMATED offsets); production should call the repo function."""
    raw = {}
    if group == "G":
        for key in GOALIE_ATTR_OFFSET:
            if key == "vision":
                continue
            raw[key] = max(1, min(99, _round_half_up(groups[_GOALIE_ATTR_GROUP[key]] + GOALIE_ATTR_OFFSET[key])))
        vision = VISION_MIX * groups["reflex"] + (1 - VISION_MIX) * groups["control"]
        raw["vision"] = max(1, min(99, _round_half_up(vision)))
    else:
        for key in SKATER_ATTR_OFFSET:
            if key == "faceoffs" and pos != "C":
                continue
            raw[key] = max(1, min(99, _round_half_up(groups[_SKATER_ATTR_GROUP[key]] + SKATER_ATTR_OFFSET[key])))
    return raw


# ---------------------------------------------------------------------------------------------------------------------
# The youngest players
YOUNG_AGE = 16                  # age in the season's first year, as _season_age counts it


def _season_of(as_of: str) -> str:
    day = _dt.date.fromisoformat(str(as_of)[:10])
    start = day.year if day.month >= 7 else day.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def _scoring(seasons, group):
    """ln of his points a game on the NHL scale, this season and the one before at half weight, or None."""
    games = points = 0.0
    for weight, row in zip((1.0, 0.5), seasons):
        if str(row.get("league") or "").upper() in LEAGUE_FACTORS and str(row.get("league")).upper() != "UNKNOWN":
            games += weight * _season_gp(row)
            points += weight * _season_points(row) * _factor(row.get("league"))[0]
    return math.log(max(points / games, 0.01)) if games >= 10 and group != "G" else None


def _placed(player, group, seasons, age, as_of):
    """(current, peak, tier, likelihood, detail) from his place and his scoring."""
    to_draft = _years_to_draft(player, as_of)
    place, label = _place(player)
    years = age
    if player.get("birth_date"):
        years = (_dt.date.fromisoformat(str(as_of)[:10]) - _dt.date.fromisoformat(player["birth_date"])).days / 365.25
    x, base = _scoring(seasons, group), math.log(place or NO_PLACE)
    junior = label not in ("NHL draft pick", "public ranking")
    if group == "G":
        rows = [r for r in seasons if _season_gp(r) >= 5 and _num(r.get("sv_pct")) > 0]
        if rows:
            base -= _clip(GOALIE_STEP * (_num(rows[0]["sv_pct"]) - _goalie_sv_base(rows[0].get("league"))), -0.5, 0.5)
    elif x is not None:
        fit = PLACE_FIT[group]
        if junior:
            guess = _clip(sum(k * v for k, v in zip(fit["guess"], (1.0, x, years))), 0.0, 5.7)
            base = guess + NO_PLACE_STEP if place is None else (base + guess) / 2
        else:
            typical, move = fit["typical"], fit["move"]
            drafted = int(_num((player.get("draft") or {}).get("real_year"))) if label == "NHL draft pick" else 0
            if drafted:
                after = int(_season_of(as_of)[:4]) + 1 - drafted
                typical, move = PLACE_FIT_AFTER[group].get(min(after, 3), (typical, move))
            base -= move * _clip(x - sum(k * v for k, v in zip(typical, (1.0, base, years))), -1.0, 1.0)
    value = _clip(math.exp(base), 1.0, NO_PLACE)
    if place is None:
        value = max(value, NO_PLACE_BEST[to_draft])
    sure = not junior and (x is not None or (group == "G" and bool(seasons)))
    tier = potential_tier(value, to_draft)
    likely = potential_likelihood(tier, value, to_draft, sure)
    if group == "G":
        tier = min(tier, max(ROLE_WORDS["G"]))         # the game has no goalie role below Backup
    points, spread = PLACE_POINTS, PLACE_OVERALL[to_draft]
    k = next((n for n in range(1, len(points)) if value <= points[n]), len(points) - 1)
    share = min(1.0, math.log(value / points[k - 1]) / math.log(points[k] / points[k - 1]))
    current = spread[k - 1] + (spread[k] - spread[k - 1]) * share + CURRENT_OVR_CALIBRATION
    current += min(OLDER_MOST, max(0.0, OLDER_STEP * (years - 19.0)))
    current = int(_clip(_round_half_up(current), OVERALL_MIN, ZERO_NHL_GAMES_OVR_CAP))
    return current, max(current, GAME_PEAK[tier][likely - 1]), tier, likely, {
        "place": round(value, 1), "place_from": label or ("scoring" if x is not None else "nothing: age baseline"),
        "years_to_draft": to_draft, "scoring": None if x is None else round(x, 3)}


def _rated_on_place(player, name, position, group, age, seasons, as_of):
    """A player whose stats cannot be read: 16 or younger with little or only youth hockey, or older with fewer than
    10 games but a known place.  A modest rating and low likelihood; his stats are not used."""
    bonus, label, _known, draftable, draft_year = _pedigree(player)
    current, peak, tier, likely, placed = _placed(player, group, [], age, as_of)
    likelihood = _likelihood_block(likely)
    type_code = str(player.get("type_override") or ("HYB" if group == "G" else "TWD" if group == "D" else "TWF"))
    groups = groups_for_projection(group, position, current, type_code, "low")
    pool = bool(player.get("draftable_override", True if player.get("created") else draftable))
    draft = player.get("draft") or {}
    reason = ("16 or younger with too little hockey to read" if age <= YOUNG_AGE else "too few games to read") \
        + ": rated on age and draft place only"
    return {
        "id": player.get("id"), "name": name, "position": position, "group": group,
        "age": _age(player["birth_date"], as_of),
        "status": "ok", "confidence": "low", "confidence_reason": reason,
        "projected_current_ovr": current, "projected_peak_ovr": peak,
        "potential_tier": {"code": tier, "name": ROLE_WORDS[group].get(tier, f"Role {tier}"), "raw_field": "QoMA"},
        "potential_letter": likelihood,
        "player_type": {"code": type_code, "name": TYPE_NAMES.get(type_code, type_code), "raw_field": "QgFs",
                        "raw_field_value": TYPE_VALUES[group][type_code], "source": "default"},
        "draftable_pool": {"isdraftable": pool, "draft_year_field": int(draft_year),
                           "draft_year_calendar": int(draft_year) + 1900 if draft_year != 255 else None,
                           "draft_round": int(draft.get("round") or 0), "draft_position": int(draft.get("pick") or 0),
                           "draft_team": draft.get("team") or ""},
        "groups": groups, "attribute_targets": attribute_targets(group, position, groups),
        "game_fields": {"overall": current, "role": tier, "potential": likelihood["value"], "type": type_code,
                        "isdraftable": pool, "draftyear": int(draft_year)},
        "detail": {**placed, "young_rule": True, "age_at_season": age, "pedigree": label, "pedigree_bonus": bonus,
                   "gp_cur": _season_gp(seasons[0]) if seasons else 0.0, "nhl_games": 0.0,
                   "league": str(seasons[0].get("league")) if seasons else "", "league_factor_known": False,
                   "draftable_default": draftable, "draft_year_value": draft_year},
        "notes": [reason], "warnings": ["low confidence: little hockey to go on"],
        "model_version": MODEL_VERSION,
    }


# ---------------------------------------------------------------------------------------------------------------------
# Public entry point
def evaluate_player(player: dict, as_of: str = AS_OF) -> dict:
    """Evaluate one prospect input dict.  Deterministic; does not mutate input."""
    name = player.get("name") or player.get("id") or "Unknown"
    club_league = str(player.get("club_league") or "").upper()
    if club_league in ("NHL", "AHL"):
        return {"id": player.get("id"), "name": name, "position": player.get("position"),
                "status": "out_of_scope", "confidence": "skipped",
                "reason": f"{club_league} club player: owned by the calibrated centre_ice model, never rewritten by prospects",
                "warnings": ["out of prospect scope"]}
    position = str(player.get("position") or "C").upper()
    if position == "D":
        position = "LD"
    if position == "F":
        position = "C"
    group = group_of(position)
    seasons = [s for s in (player.get("seasons") or []) if isinstance(s, dict) and _season_gp(s) > 0]
    seasons.sort(key=lambda s: str(s.get("season") or ""), reverse=True)
    seasons = seasons[:2]
    if player.get("birth_date"):
        young_age = _season_age(player["birth_date"], str(seasons[0].get("season")) if seasons else _season_of(as_of))
        if young_age <= YOUNG_AGE:
            listed = [s for s in seasons if str(s.get("league") or "").upper() in LEAGUE_FACTORS
                      and str(s.get("league")).upper() != "UNKNOWN"]
            if (not listed or listed[0] is not seasons[0]
                    or all(_season_gp(s) < 10 for s in listed)):
                return _rated_on_place(player, name, position, group, young_age, seasons, as_of)
            seasons = listed            # a youth league's scoring says nothing on this scale
    if not seasons and player.get("birth_date") and _place(player)[0] is not None:
        return _rated_on_place(player, name, position, group, young_age, seasons, as_of)
    if not seasons:
        return {"id": player.get("id"), "name": name, "position": position, "group": group, "status": "skipped",
                "confidence": "skipped", "reason": "no usable season stats",
                "warnings": ["no season stats; nothing written"]}
    league_known = _factor(str(seasons[0].get("league") or "UNKNOWN"))[1]
    confidence, conf_reason = _confidence(player, group, seasons, group, league_known)
    age = _age(player["birth_date"], as_of) if player.get("birth_date") else _season_age("2000-01-01", seasons[0].get("season", ""))
    notes, warnings = [], []
    if confidence == "skipped" and _place(player)[0] is not None:
        return _rated_on_place(player, name, position, group, age, seasons, as_of)
    if confidence == "skipped":
        _pb, _pl, _pk, draftable_s, draft_year_s = _pedigree(player)
        pool_s = bool(player.get("created") and draftable_s) or bool(player.get("isdraftable_override", draftable_s))
        out_s = {"id": player.get("id"), "name": name, "position": position, "group": group, "age": age,
                 "status": "skipped", "confidence": "skipped", "reason": conf_reason,
                 "warnings": ["skipped: " + conf_reason]}
        if player.get("created"):
            out_s["draftable_pool"] = {"isdraftable": True if player.get("draftable_override") is not False else False,
                                       "draft_year_field": draft_year_s if draft_year_s != 255 else 127,
                                       "note": "no ratings written; created prospect still defaults to the draftable pool"}
        return out_s
    ped_bonus, ped_label, ped_known, draftable, draft_year = _pedigree(player)
    if group == "G":
        current_ovr, peak_ovr, detail = _goalie(player, seasons, confidence)
    else:
        current_ovr, peak_ovr, detail = _skater(player, group, seasons, confidence)
    nhl_games = _nhl_games(player)
    detail["nhl_games"] = nhl_games
    detail["scoring_model"] = [current_ovr, peak_ovr]       # the older reading of the stats alone, for comparison
    current_ovr, peak_ovr, tier, likely, placed = _placed(player, group, seasons, age, as_of)
    detail.update(placed)
    if nhl_games <= 0:
        detail["zero_nhl_games_ovr_cap"] = ZERO_NHL_GAMES_OVR_CAP
    likelihood = _likelihood_block(likely)
    letter = likelihood["value"]
    type_code = str(player.get("type_override") or _infer_type(player, group, seasons))
    if type_code not in TYPE_VALUES[group]:
        type_code = "HYB" if group == "G" else ("TWD" if group == "D" else "TWF")
    groups = groups_for_projection(group, position, current_ovr, type_code, confidence)
    attrs = attribute_targets(group, position, groups)
    # Low confidence: cap potential tier and warn; do not pretend certainty.
    if confidence == "low":
        warnings.append("low confidence: shrunk toward prior; cap attribute movement (see apply rules)")
    if group in ("D", "G"):
        warnings.append(f"{group}: box-score model does not observe defence/goaltending technique")
    if group == "G" and detail.get("sv_pct_missing"):
        warnings.append("goalie save percentage missing; league baseline used")
    if not league_known:
        warnings.append(f"league factor for {detail.get('league')} is an unvalidated estimate")
    if not ped_known:
        warnings.append("no draft slot/ranking; pedigree prior weak")
    if detail.get("first_year_in_league"):
        notes.append("first year in this league: adaptation term applied against league expectation")
    # Draftable pool default: owner requirement says created prospects default to the draftable prospects pool.
    # Existing (non-created) players keep their stored draft state unless a switch asks to refresh it.
    draft = player.get("draft") or {}
    if player.get("created"):
        pool = bool(player.get("draftable_override", True))
        if not draftable and not draft.get("year") and pool:
            notes.append("created prospect: draftable pool default on (VrPQ=1, draft year 2027)")
        elif draft.get("year") and pool:
            notes.append("created prospect: draftable pool default on per owner request; real draft slot retained "
                         "(verify in game whether draftyear should be reset to the current class)")
    else:
        pool = bool(player.get("draftable_override", draftable))
    draft_year_out = draft_year if draft_year != 255 else (127 if pool else 255)
    if player.get("created") and pool and not draft.get("year"):
        draft_year_out = 127
    out = {
        "id": player.get("id"), "name": name, "position": position, "group": group, "age": age,
        "status": "ok", "confidence": confidence, "confidence_reason": conf_reason,
        "projected_current_ovr": current_ovr, "projected_peak_ovr": peak_ovr,
        "potential_tier": {
            "code": tier,
            "name": ROLE_WORDS[group].get(tier, f"Role {tier}"),
            "raw_field": "QoMA",
            "note": "game growthtier; lower tiers beyond the Overtime editable range are clamped in this prototype",
        },
        "potential_letter": likelihood,
        "player_type": {
            "code": type_code, "name": TYPE_NAMES.get(type_code, type_code),
            "raw_field": "QgFs", "raw_field_value": TYPE_VALUES[group][type_code],
            "source": "override" if player.get("type_override") else ("existing" if player.get("current_type") else "inferred"),
        },
        "draftable_pool": {
            "isdraftable": bool(pool),
            "draft_year_field": int(draft_year_out),
            "draft_year_calendar": (int(draft_year_out) + 1900) if int(draft_year_out) != 255 else None,
            "draft_round": int(draft.get("round") or 0),
            "draft_position": int(draft.get("pick") or 0),
            "draft_team": draft.get("team") or "",
            "note": ("created prospect defaults to draftable pool per owner request; real slot retained" if player.get("created") and draft.get("year")
                     else "created/eligible prospect: VrPQ=1, YKzW=year-1900 (e.g. 127 = 2027), round/pick/team 0" if pool
                     else "existing drafted player: keep draft state; no draft-pool change"),
        },
        "groups": groups,
        "attribute_targets": attrs,
        "game_fields": {
            "overall": current_ovr,
            "role": tier,
            "potential": letter,
            "type": type_code,
            "isdraftable": bool(pool),
            "draftyear": int(draft_year_out),
        },
        "detail": detail,
        "notes": notes, "warnings": warnings,
        "model_version": MODEL_VERSION,
    }
    return out


def evaluate(players, as_of: str = AS_OF):
    out = [evaluate_player(p, as_of) for p in players]
    counts = {}
    for r in out:
        counts[r.get("confidence", "skipped")] = counts.get(r.get("confidence", "skipped"), 0) + 1
    return {"model_version": MODEL_VERSION, "as_of": as_of,
            "nhle_factor_source": LEAGUE_FACTOR_SOURCE, "players": out,
            "summary": {"count": len(out), "confidence": counts}}


if __name__ == "__main__":
    import json
    import pathlib
    import sys
    here = pathlib.Path(__file__).resolve().parent
    src = here / "sample_prospects.json"
    dst = here / "sample_output.json"
    if len(sys.argv) >= 2:
        src = pathlib.Path(sys.argv[1])
    if len(sys.argv) >= 3:
        dst = pathlib.Path(sys.argv[2])
    data = json.loads(src.read_text(encoding="utf-8"))
    players = data["players"] if isinstance(data, dict) else data
    out = evaluate(players)
    dst.write_text(json.dumps(out, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    print(f"wrote {dst} ({len(out['players'])} players)")
