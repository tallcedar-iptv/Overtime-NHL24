"""Check how NHL 24 sorts its draft board, from positions you read in a new Franchise.

The draft-board order (nhl24_core/prospect_board.py) assumes one sort key for the game's board, BOARD_KEY: 'tier'
(role, then likelihood, then overall) or 'overall'. Nobody has published which. This tool compares board positions you
saw with what each key predicts for the same players and says which key fits.

1. Apply the prospects update with "Order real prospects by public rankings" OFF, save, load the roster in NHL 24 and
   start a new Franchise. Open the first draft's board (Central Scouting / draft rankings).
2. Fill in tools/draft_board_probe_sheet.csv: for each named player, the position he has on that board in the
   column seen_position (leave it blank if you cannot find him). Generated players in between do not matter.
3. Run from source/:  python tools/draft_board_probe.py tools/draft_board_probe_sheet.csv

Make a fresh sheet (for another dataset):  python tools/draft_board_probe.py --sheet my_sheet.csv
Nothing is read from the game and nothing is written but the sheet you ask for.
"""
from __future__ import annotations

import argparse
import csv
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from nhl24_core import prospect_board as pb  # noqa: E402
from nhl24_core import prospect_update as pu  # noqa: E402

SHEET = HERE / 'draft_board_probe_sheet.csv'
FIELDS = ['name', 'seen_position', 'if_tier', 'if_overall', 'age_at_draft']


def first_class_rows(dataset_path=None):
    """Board rows of the first draft class, with the model's own values (the board order off)."""
    plan = pu.load_plan(dataset_path=dataset_path)
    target = int((plan.get('scope') or {}).get('target_draft_year') or 2027)
    return [r for r in pb.board_rows(plan['entries'], target) if r['class'] == target]


def write_sheet(path, rows=None):
    rows = first_class_rows() if rows is None else rows
    tier = pb.expected_ranks(rows, 'H1 tier>likelihood>overall')
    ovr = pb.expected_ranks(rows, 'H2 overall')
    at = {r['name']: i for i, r in enumerate(rows)}
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, FIELDS, lineterminator='\n')
        w.writeheader()
        for name in pb.probe_players(rows):
            if name in at:
                i = at[name]
                w.writerow({'name': name, 'seen_position': '', 'if_tier': tier[i], 'if_overall': ovr[i],
                            'age_at_draft': rows[i]['age']})
    return path


def read_sheet(path):
    """{name: position seen} for the rows with a number in seen_position."""
    seen = {}
    with open(path, newline='', encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            text = (row.get('seen_position') or '').strip()
            if text:
                seen[row['name'].strip()] = float(text)
    return seen


def check(path, rows=None):
    """{'scores': [(hypothesis, tau), ...], 'pairs': {'tier': n, 'overall': n}, 'key': 'tier' | 'overall' | None,
    'players': n, 'current': BOARD_KEY}."""
    rows = first_class_rows() if rows is None else rows
    seen = read_sheet(path)
    known = {r['name'] for r in rows}
    seen = {n: p for n, p in seen.items() if n in known}
    scores = pb.probe(rows, seen) if len(seen) >= 3 else []
    return {'scores': scores, 'pairs': pb.decisive_pairs(rows, seen), 'players': len(seen),
            'key': pb.verdict(rows, seen) if scores else None, 'current': pb.BOARD_KEY}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('sheet', nargs='?', default=str(SHEET), help='the filled-in probe sheet (CSV)')
    ap.add_argument('--sheet', dest='new_sheet', help='write a fresh, empty probe sheet here and stop')
    args = ap.parse_args(argv)
    if args.new_sheet:
        print(f'Wrote {write_sheet(args.new_sheet)}. Fill in seen_position, then run this tool on it.')
        return 0
    res = check(args.sheet)
    if res['players'] < 3:
        print(f"Only {res['players']} players have a seen_position; fill in at least 3 (all 11 is best).")
        return 2
    print(f"{res['players']} players compared (Kendall tau-b, 1 = the same order):")
    for h, tau in res['scores']:
        print(f'  {h:28s} {tau:+.3f}' if tau == tau else f'  {h:28s}   n/a')
    pairs = res['pairs']
    print(f"Pairs the two keys disagree on: {pairs['tier']} went the 'tier' way, {pairs['overall']} the 'overall' way.")
    if res['key'] is None:
        print('No clear answer: neither key fits clearly better. Keep the board order off, and send the sheet in.')
        return 1
    if res['key'] == res['current']:
        print(f"The board sorts like BOARD_KEY = '{res['key']}', which is what prospect_board.py assumes already.")
    else:
        print(f"The board sorts like BOARD_KEY = '{res['key']}'. Change that one line in nhl24_core/prospect_board.py "
              f"(it is '{res['current']}' now).")
    return 0


if __name__ == '__main__':
    sys.exit(main())
