"""Contracts for NHL and AHL players whose record has none.

Without one, Franchise gives a player the $775,000 minimum for a year at most, so this summer's first overall pick is an
expiring free agent. The fields were read off well-known contracts of a stock roster (McDavid 2500 and 3, Matthews 2328
and 1, Bedard 190 and 3) and are carried into a Franchise as they are:

    kKhd   the cap hit in steps of $5,000        IhDG   the seasons left, this one included
    LoVD   1 on a two-way contract, every entry-level one among them        tmHg   1 on most signed players; meaning unknown

No real contract is read: no source gives them for free use. The length is an estimate from his age, which matches the
real deals looked up (Gavin McKenna, 18: three seasons). Players who have a contract are never touched.
"""
import datetime

from . import players

STEP = 5000
ENTRY_LEVEL = 180                   # $900,000, under the game's $950,000 limit for a rookie
SHORT = 180                         # an older player nobody has a contract for
ENTRY_AGE = 25                      # an entry-level contract is signed at 24 at the latest
YEARS = {18: 3, 19: 2, 20: 1, 21: 2, 22: 2}     # by age on 15 September of the season; signed at 18, or out of college at 21
FIELDS = ('kKhd', 'IhDG', 'LoVD', 'tmHg')


def season_start(today=None):
    day = today or players.today()
    return datetime.date(day.year - (day.month < 7), 9, 15)


def age_on(born, day):
    y, m, d = map(int, born.split('-'))
    return day.year - y - ((day.month, day.day) < (m, d))


def estimate(born, today=None):
    """{field: value} of the contract a player born then most likely has, and the sentence for the list."""
    age = age_on(born, season_start(today))
    entry = age < ENTRY_AGE
    years = YEARS.get(max(18, age), 1) if entry else 2
    hit = ENTRY_LEVEL if entry else SHORT
    text = f"{'Entry-level contract' if entry else 'Contract'}: {years} season{'s' if years != 1 else ''} at ${hit * STEP:,}"
    return {'kKhd': hit, 'IhDG': years, 'LoVD': int(entry), 'tmHg': 1}, text + ' (estimated)'


def needs(world, w, today=None):
    """Whether he is on an NHL club, or a young player an NHL club has in the AHL, without a contract. Older AHL players
    without one are on AHL contracts, as in the stock roster."""
    fields, club = world.fields['ubPc'], world.club(w)
    if not all(tag in fields for tag in FIELDS) or world.bio(w, 'kKhd') or not 1 <= club <= 68 or 33 <= club <= 36:
        return False
    return club <= 32 or bool(world.bio(w, 'dbBW')) and age_on(players.birth(world, w), season_start(today)) < ENTRY_AGE


def write(world, w, values):
    for tag, value in values.items():
        world.set_bio(w, tag, value)
    born = players.birth(world, w)
    free_agent = int(born[:4]) - 1900 + (27 if int(born[5:7]) <= 6 else 28)    # as on the stock roster
    if 'GKKz' in world.fields['ubPc'] and world.bio(w, 'GKKz') < free_agent <= 255:
        world.set_bio(w, 'GKKz', free_agent)        # a made player still has the one of the player he was copied from
