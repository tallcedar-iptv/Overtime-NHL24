#!/usr/bin/env python3
"""Print a names-free outline of an NHL 24 Franchise folder for reports.

Usage from source/:  python tools/franchise_outline.py path/to/BeAGM0

Prints the season date, the streams and their roles and sizes, database/table/CRC counts, club
and player counts, and how many facts are sure, likely or unknown.  No player, club or metadata
name is printed.  A damaged or unknown save prints one plain sentence and exits 1.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from nhl24_core import franchise  # noqa: E402

FACT_FIELDS = ('name', 'club', 'age', 'overall', 'contract_years', 'contract_amount',
               'draft_year', 'draft_round', 'draft_pick', 'draft_club', 'rights', 'id')


def outline(folder):
    """Lines of the names-free outline, without a trailing newline."""
    fr = franchise.open_folder(folder)
    sizes = [len(frame.decoded) for frame in fr.packed.inner]
    roles = fr.roles
    role_text = ', '.join(f'{name} frame {index}' for name, index in
                          (('records', roles.get('records')), ('database', roles.get('db'))) if index is not None)
    facts = {'sure': 0, 'likely': 0, 'unknown': 0}
    for player in fr.players:
        for name in FACT_FIELDS:
            facts[getattr(player, name).how] += 1
    clubs_with_players = len({p.club.value.number for p in fr.players if p.club.how == 'sure'})
    rights_with_players = len({p.rights.value.number for p in fr.players if p.rights.how != 'unknown'})
    lines = [
        f'Franchise save: {fr.slot}',
        f'Season date: {fr.season_date.isoformat()}',
        f'Inner streams: {len(sizes)} sizes {sizes}',
        f'Stream roles: {role_text}',
        f'Database: DB08 with {fr.roles.get("table_count", "?")} tables, CRCs sound',
        f'Clubs: {len(fr.clubs)}',
        f'Player records: {len(fr.players)}',
        f'Players with a club: {clubs_with_players} clubs, {sum(1 for p in fr.players if p.club.how != "unknown")} records',
        f'Players with rights: {rights_with_players} clubs, {sum(1 for p in fr.players if p.rights.how != "unknown")} records',
        f'Facts: sure {facts["sure"]}, likely {facts["likely"]}, unknown {facts["unknown"]}',
    ]
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description='Print a names-free outline of an NHL 24 Franchise folder.')
    parser.add_argument('folder', help='the BeAGM folder holding DATA and INDEX')
    args = parser.parse_args(argv)
    try:
        print('\n'.join(outline(args.folder)))
    except franchise.FranchiseError as exc:
        print(str(exc))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
