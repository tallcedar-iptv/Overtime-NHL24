"""python -m overtime_roster [--browser] [--port N] [--no-open]"""
import argparse
import sys

from . import APP_NAME, VERSION


def main(argv=None):
    p = argparse.ArgumentParser(prog='overtime_roster', description=f'{APP_NAME} {VERSION}')
    p.add_argument('--browser', action='store_true', help='run as a local web page in your browser')
    p.add_argument('--port', type=int, default=0, help='port for --browser (default: any free port)')
    p.add_argument('--no-open', action='store_true', help="with --browser: don't open the browser, print the URL")
    a = p.parse_args(argv)
    from .window.main import main as run
    return run(browser=a.browser, port=a.port, open_browser=not a.no_open)


if __name__ == '__main__':
    sys.exit(main())
