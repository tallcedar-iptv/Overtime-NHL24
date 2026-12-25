"""Time-shift an NHL 24 roster slot onto the game's 2023-24 calendar (see docs/TIMESHIFT.md).

Dry run by default: nothing is written, the report lists every change.

  python tools/timeshift.py SAVEDATA RosterCustom0                     # report, offset from the draft mapping (3)
  python tools/timeshift.py SAVEDATA RosterCustom0 --json report.json  # full report as JSON
  python tools/timeshift.py SAVEDATA RosterCustom0 --apply             # shift, add/update prospects, save (+backup)
  python tools/timeshift.py SAVEDATA RosterCustom0 --undo --apply      # back to real dates, save (+backup)

  --years N          target offset (default: the draft mapping, real 2027 class -> game 2024 = 3)
  --assume-current N the roster's current offset when it cannot be measured (0 = real dates)
  --no-prospects     shift only
  --dataset PATH     a canonical prospects dataset instead of the bundled seed
  --csv FOLDER       bulk import: upsert the four prospect CSV templates (prospects.csv, season_stats.csv,
                     rankings.csv, tournaments.csv; docs/PROSPECTS.md) on top of the dataset, so many more real
                     top prospects come in on the same run
  --backups DIR      where the save's backup goes (default: the app's backups folder)

The game must be closed to save. Exit code 0 = done / nothing to do, 1 = refused (blocked or not measurable), 2 = usage.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from nhl24_core import open_slot, prospect_data, timeshift as ts  # noqa: E402
from nhl24_core.errors import EditError  # noqa: E402


def summary(report, limit=25):
    shift = report['shift']
    lines = list(shift['notes'])
    for c in shift['changes'][:limit]:
        draft = (f", draft {c['draft_before']} -> {c['draft_after']}" if c['draft_before'] else '')
        lines.append(f"  {c['name']}: born {c['birth_before']} -> {c['birth_after']}, game age "
                     f"{c['game_age_before']} -> {c['game_age_after']}{draft}")
    if len(shift['changes']) > limit:
        lines.append(f"  ... {len(shift['changes']) - limit} more (use --json for all)")
    for b in shift['blocked']:
        lines.append(f"  BLOCKED {b['name']}: {b['reason']} ({b['before']} -> {b['after']})")
    for d in shift['duplicates']:
        lines.append(f"  CHECK players {d['ids']} would share birth date {d['birth']}")
    pros = report.get('prospects')
    if pros:
        lines += pros.get('notes') or []
    return '\n'.join(lines)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('savedata')
    a.add_argument('slot')
    a.add_argument('--years', type=int)
    a.add_argument('--assume-current', type=int)
    a.add_argument('--no-prospects', action='store_true')
    a.add_argument('--dataset')
    a.add_argument('--csv')
    a.add_argument('--json')
    a.add_argument('--apply', action='store_true')
    a.add_argument('--undo', action='store_true')
    a.add_argument('--backups')
    args = a.parse_args(argv)
    dataset = prospect_data.load_dataset(args.dataset)
    if args.csv:
        dataset = prospect_data.import_csv_folder(args.csv, base_dataset=dataset)
        problems = prospect_data.validate_dataset(dataset)
        if problems:
            print(f'Refused: the CSV folder does not make a valid dataset ({problems[0]})')
            return 1
    years = 0 if args.undo else args.years
    prospects = not (args.no_prospects or args.undo)
    roster = open_slot(args.savedata, args.slot)
    try:
        report = ts.dry_run(roster._world, years, dataset=dataset, prospects=prospects,
                            assume_current=args.assume_current)
    except EditError as e:
        print(f'Refused: {e}')
        return 1
    print(summary(report))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=1, default=lambda o: sorted(o) if isinstance(o, set) else str(o))
    if report['shift']['blocked']:
        return 1
    if not args.apply:
        print('Dry run: nothing was written. Add --apply to make these changes.')
        return 0
    try:
        out = ts.apply_to_roster(roster, years, dataset=dataset, prospects=prospects,
                                 assume_current=args.assume_current)
    except EditError as e:
        print(f'Refused: {e}')
        return 1
    if not out['changed']:
        print('Nothing to change.')
        return 0
    roster.save(backups=args.backups)
    print(out['message'], 'Saved; the previous roster is in the backups folder.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
