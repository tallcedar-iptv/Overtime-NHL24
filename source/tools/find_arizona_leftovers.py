"""List Arizona Coyotes colours and names that the Utah colour edits do not reach (read-only).

Usage (from the source folder):
  python tools/find_arizona_leftovers.py --game "C:\\path\\to\\NHL 24 game folder"
  python tools/find_arizona_leftovers.py --saves "C:\\...\\user\\home\\1000\\savedata\\CUSA37933"
  python tools/find_arizona_leftovers.py --db nhl_game.db [--db other.db] [--json out.json]

--game reads nhl_game and initial_experience the same way Setup's Utah step does (needs the Oodle DLL and
the game closed); --saves reads every RosterCustom save in that folder; --db reads loose database files.
Nothing is written to the game or the saves. Exit code 0 = nothing found, 1 = leftovers found,
2 = something could not be read.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from overtime_roster.app import utah_colours, utah_scan  # noqa: E402
from overtime_roster.app.suite_common import SuiteError  # noqa: E402


def _game_dbs(root):
    from overtime_roster.app import paths, suite_gen4b, suite_oodle, suite_t3db
    if not suite_oodle.available():
        suite_oodle.discover()
    if not suite_oodle.available():
        raise SuiteError(suite_oodle.status().get('problem') or 'The Oodle library is needed to read the game.')
    cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
    index = suite_gen4b.load_or_build_index(root, cache_dir=cache_dir)
    meta = suite_t3db.find_meta(root, index, write_cache=False).get('meta') or None
    for db_name in utah_colours.GAME_DBS:
        yield db_name, suite_t3db.read_game_db(root, index, db_name), meta


def _save_dbs(folder):
    from nhl24_core import slots
    for item in slots.list_slots(folder):
        if item.get('readable'):
            yield item.get('slot', ''), bytes(slots.read(item['folder']).db), None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game', help='NHL 24 game folder (01.00 + 1.60)')
    ap.add_argument('--saves', action='append', default=[], help='savedata folder with RosterCustom saves')
    ap.add_argument('--db', action='append', default=[], help='loose roster database file')
    ap.add_argument('--json', help='also write the findings to this JSON file')
    args = ap.parse_args(argv)
    if not (args.game or args.saves or args.db):
        ap.error('give --game, --saves or --db')
    sources = []
    try:
        if args.game:
            sources.extend(_game_dbs(os.path.abspath(args.game)))
        for folder in args.saves:
            sources.extend(_save_dbs(folder))
        for path in args.db:
            with open(path, 'rb') as f:
                sources.append((os.path.basename(path), f.read(), None))
    except (SuiteError, OSError) as exc:
        print(f'Could not read: {exc}')
        return 2
    findings = []
    for label, raw, meta in sources:
        try:
            findings.extend(utah_scan.scan_db(raw, meta=meta, label=label))
        except SuiteError as exc:
            print(f'{label}: could not be read ({exc})')
            return 2
    print(utah_scan.summary(findings))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(findings, f, indent=1)
    return 1 if findings else 0


if __name__ == '__main__':
    sys.exit(main())
