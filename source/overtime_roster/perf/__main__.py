"""The overlay without the app:

    py -3.12 -m overtime_roster.perf --pid 1234 --user-dir "C:\\...\\user" --build hajdeo     watch a running game
    py -3.12 -m overtime_roster.perf --summary [file]                                        the last session in words
"""
import argparse
import sys
import time

from . import sessions, start, status, stop, summarise


def main(argv=None):
    ap = argparse.ArgumentParser(prog='overtime_roster.perf')
    ap.add_argument('--pid', type=int)
    ap.add_argument('--user-dir', default='.')
    ap.add_argument('--build', default='nhl24')
    ap.add_argument('--view', default='compact', choices=('off', 'compact', 'detailed'))
    ap.add_argument('--corner', default='top-right')
    ap.add_argument('--key', default='F9')
    ap.add_argument('--always', action='store_true', help='also while another window is in front')
    ap.add_argument('--seconds', type=float, default=0, help='stop after this long')
    ap.add_argument('--summary', nargs='?', const='', help='a session log; without a name the newest')
    a = ap.parse_args(argv)
    if a.summary is not None:
        path = a.summary or next(iter(sessions()), None)
        print(summarise(path)['text'] if path else 'There is no session yet.')
        return 0
    if not a.pid:
        ap.error('--pid or --summary is needed')
    started = start(a.pid, a.build, a.user_dir, {'view': a.view, 'corner': a.corner, 'key': a.key, 'only_in_front': not a.always})
    end = time.monotonic() + a.seconds if a.seconds else float('inf')
    try:
        while status()['running'] and time.monotonic() < end:
            time.sleep(.5)
    except KeyboardInterrupt:
        pass
    stop()
    now = status()
    print(now['error'] or now['ended'] or 'stopped', now['log'] or '')
    return 0 if started and not now['error'] else 1


if __name__ == '__main__':
    sys.exit(main())
