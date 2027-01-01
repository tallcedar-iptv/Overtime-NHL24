"""Today's hockey from the web: rosters and season numbers (NHL.com), letters (NHL.com's game reports), lines and who is
hurt (Daily Faceoff), AHL rosters (theahl.com's feed). Every page read is checked for the shape this module expects and
kept in the cache folder; a page that cannot be had comes from there, however old, and says so.
"""
import concurrent.futures
import csv
import datetime
import functools
import hashlib
import html
import io
import json
import math
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import slots
from .errors import Cancelled, SyncError

USER_AGENT = 'overtime-nhl24'
CACHE_VERSION = 2       # raise it when a parse_* function returns another shape: older pages are then read again
FRESH = 10 * 60             # seconds a download is good for before it is fetched again
WORKERS, TRIES, TIMEOUT = 6, 3, 25
WHOLE, BIGGEST = 60, 20 << 20    # seconds and bytes a page may take in all
RETRY = (429, 500, 502, 503, 504)
NHL = 'https://api-web.nhle.com/v1'
REPORT = 'https://www.nhl.com/scores/htmlreports/{season}/RO{game}.HTM'
FACEOFF = 'https://www.dailyfaceoff.com/teams/{slug}/line-combinations'
AHL = ('https://lscluster.hockeytech.com/feed/index.php?feed=statviewfeed&key=ccb91f29d6744675&client_code=ahl'
       '&site_id=0&league_id=4&lang=en')      # the key theahl.com's own pages send
MONEYPUCK = 'https://moneypuck.com/moneypuck/playerData/seasonSummary/{year}/regular/{kind}.csv'
SEARCH_HOST = 'search.d3.nhle.com'           # who holds which player (prospect_rights.py)
HOSTS = {u.split('/')[2] for u in (NHL, REPORT, FACEOFF, AHL, MONEYPUCK)} | {SEARCH_HOST}
SLUGS = {'ANA': 'anaheim-ducks', 'BOS': 'boston-bruins', 'BUF': 'buffalo-sabres', 'CGY': 'calgary-flames',
         'CAR': 'carolina-hurricanes', 'CHI': 'chicago-blackhawks', 'COL': 'colorado-avalanche',
         'CBJ': 'columbus-blue-jackets', 'DAL': 'dallas-stars', 'DET': 'detroit-red-wings', 'EDM': 'edmonton-oilers',
         'FLA': 'florida-panthers', 'LAK': 'los-angeles-kings', 'MIN': 'minnesota-wild', 'MTL': 'montreal-canadiens',
         'NSH': 'nashville-predators', 'NJD': 'new-jersey-devils', 'NYI': 'new-york-islanders',
         'NYR': 'new-york-rangers', 'OTT': 'ottawa-senators', 'PHI': 'philadelphia-flyers',
         'PIT': 'pittsburgh-penguins', 'SJS': 'san-jose-sharks', 'SEA': 'seattle-kraken', 'STL': 'st-louis-blues',
         'TBL': 'tampa-bay-lightning', 'TOR': 'toronto-maple-leafs', 'UTA': 'utah-mammoth', 'VAN': 'vancouver-canucks',
         'VGK': 'vegas-golden-knights', 'WSH': 'washington-capitals', 'WPG': 'winnipeg-jets'}
CLUBS = tuple(sorted(SLUGS))
# theahl.com's club names -> the game's, where the first words are not the same
AHL_NAMES = {'Hamilton': 'Bridgeport', 'Wilkes-Barre/Scranton': 'Wilkes-Barre'}
OUT = ('ir', 'out', 'ltir', 'suspended')       # Daily Faceoff's words for a player who does not play

_cache_dir = None
_CANCEL = threading.local()


def _cancelled():
    cb = getattr(_CANCEL, 'fn', None)
    return bool(cb and cb())


def use_cache_dir(folder):
    global _cache_dir
    _cache_dir = os.path.abspath(folder) if folder else None


def cache_dir():
    return _cache_dir or slots.app_dir('cache')


class NoCopy(OSError):
    """Working from the saved copies, and there is none of this page."""


class FormatError(ValueError):
    """A page came, but not in the shape this module reads."""


class _SameHosts(urllib.request.HTTPRedirectHandler):
    """A redirect is followed only to the hosts this module names, over HTTPS."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        to = urllib.parse.urlsplit(newurl)
        if to.scheme != 'https' or to.hostname not in HOSTS:
            raise FormatError(f'{urllib.parse.urlsplit(req.full_url).hostname} now points to another website')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _read(response):
    end, parts, size = time.monotonic() + WHOLE, [], 0
    while part := response.read1(1 << 16):
        if _cancelled():
            raise Cancelled('Cancelled.')
        size += len(part)
        if time.monotonic() > end or size > BIGGEST:
            raise TimeoutError('the page took too long')
        parts.append(part)
    return b''.join(parts)


@functools.lru_cache(maxsize=1)
def _context():
    """The certificates a download is checked against, read once: reading them took longer than most pages, and a
    roster update asks for more than a thousand."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError):
        return ssl.create_default_context()


def _get(url):
    """The bytes of a page (the one place that uses the network; tests replace it)."""
    if _cancelled():
        raise Cancelled('Cancelled.')
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_context()), _SameHosts())
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    for attempt in range(TRIES):
        if _cancelled():
            raise Cancelled('Cancelled.')
        try:
            with opener.open(request, timeout=TIMEOUT) as r:
                return _read(r)
        except urllib.error.HTTPError as e:
            if e.code not in RETRY or attempt == TRIES - 1:
                raise
            try:
                pause = min(20.0, float(e.headers.get('Retry-After')))
            except (TypeError, ValueError):
                pause = 1.5 * 2 ** attempt
            if _cancelled():
                raise Cancelled('Cancelled.')
            time.sleep(pause)


def _check(body):
    return hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()


class Web:
    """Reads pages through the cache. `refresh=False` never uses the network. `oldest` and `saved` say how old the
    oldest page used is and whether any came from an older copy because the download failed."""

    def __init__(self, refresh=True, clock=time.time, folder=None):
        self.refresh, self.clock = refresh, clock
        self.folder = os.path.abspath(folder) if folder else None
        self.used = {}              # (url, tag) -> the cache record this check read
        self._lock = threading.Lock()
        self.cancelled = None
        self._reset()

    def _reset(self):
        self.oldest, self.saved, self.error = None, False, None

    def _path(self, url, tag=''):
        # A page parsed two ways (the AHL bootstrap for clubs vs stats) needs two cache entries; otherwise one
        # parser's saved shape is handed to the other parser and a key such as 'seasons' is missing.
        key = url if not tag else url + '\0' + str(tag)
        return os.path.join(self.folder or cache_dir(), 'web', hashlib.sha1(key.encode()).hexdigest()[:20] + '.json')

    def _kept(self, url, tag=''):
        try:
            with open(self._path(url, tag), encoding='utf-8') as f:
                d = json.load(f)
            good = (d['version'] == CACHE_VERSION and d['url'] == url and d.get('tag', '') == tag
                    and d['check'] == _check(d['body']))
            return (float(d['at']), d['body']) if good else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _keep(self, url, at, body, tag=''):
        path = self._path(url, tag)
        tmp = f'{path}.{threading.get_ident()}.tmp'
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'version': CACHE_VERSION, 'url': url, 'tag': tag, 'at': at,
                           'check': _check(body), 'body': body}, f)
            os.replace(tmp, path)
        except OSError:
            pass                    # a full disk must not stop the update

    def read(self, url, parse, tag='', fresh=FRESH):
        """parse(bytes) of a page, from the cache while it is fresh (`fresh` seconds). Raises FormatError or OSError."""
        if self.cancelled and self.cancelled():
            raise Cancelled('Cancelled.')
        kept, now = self._kept(url, tag), self.clock()
        if kept and (not self.refresh or now - kept[0] < fresh):
            return self._serve(url, tag, *kept)
        if not self.refresh:
            raise NoCopy('there is no saved copy')
        try:
            try:
                old_cancel, _CANCEL.fn = getattr(_CANCEL, 'fn', None), self.cancelled
                try:
                    body = parse(_get(url))
                finally:
                    _CANCEL.fn = old_cancel
            except Cancelled:
                raise
            except FormatError:
                raise
            except (KeyError, TypeError, IndexError, AttributeError, UnicodeDecodeError, ValueError, OverflowError) as e:
                raise FormatError(f'{url.split("/")[2]} changed the page this reads ({type(e).__name__})') from e
        except (OSError, FormatError) as e:
            if not kept:
                raise
            with self._lock:
                self.saved, self.error = True, e
            return self._serve(url, tag, *kept)
        body = json.loads(json.dumps(body))         # the same shape now as when it comes from the cache
        self._keep(url, now, body, tag)
        return self._serve(url, tag, now, body)

    def _serve(self, url, tag, at, body):
        """Return one page and remember the record for an update file's pages."""
        self.used[(url, tag)] = {'version': CACHE_VERSION, 'url': url, 'tag': tag, 'at': at,
                                 'check': _check(body), 'body': body}
        return self._used(at, body)

    def _used(self, at, body):
        with self._lock:
            self.oldest = at if self.oldest is None else min(self.oldest, at)
        return body

    def each(self, jobs, step, cancelled=None):
        """{key: value or the exception} of {key: function}, several at once; step() in this thread after each."""
        is_cancelled = cancelled or self.cancelled or (lambda: False)
        out = {}
        pool = concurrent.futures.ThreadPoolExecutor(WORKERS, thread_name_prefix='update')
        waiting = {}
        try:
            for key, fn in jobs.items():
                if is_cancelled():
                    raise Cancelled('Cancelled.')
                waiting[pool.submit(fn)] = key
            while waiting:
                if is_cancelled():
                    raise Cancelled('Cancelled.')
                done, _ = concurrent.futures.wait(waiting, timeout=0.1,
                                                 return_when=concurrent.futures.FIRST_COMPLETED)
                for f in done:
                    key = waiting.pop(f)
                    e = f.exception()
                    if isinstance(e, Cancelled):
                        raise e
                    if e is not None and not isinstance(e, (OSError, FormatError)):
                        raise e
                    out[key] = e if e is not None else f.result()
                    step()
        finally:
            for f in waiting:
                f.cancel()
            pool.shutdown(wait=False, cancel_futures=True)
        return out


# --- the pages -------------------------------------------------------------------------------------
def _word(d, key):
    return ((d.get(key) or {}).get('default') or '').strip()


def parse_roster(raw):
    body, out = json.loads(raw), []
    for group in ('forwards', 'defensemen', 'goalies'):
        for p in body[group]:
            try:
                first, last = _word(p, 'firstName'), _word(p, 'lastName')
            except (KeyError, TypeError, AttributeError):
                continue
            if not (first and last):
                continue
            # a row the app cannot use keeps its name, with no birth date: leave_out_undated names it
            born, number = str(p.get('birthDate') or ''), str(p.get('id') or '')
            if p.get('positionCode') not in ('C', 'L', 'R', 'D', 'G') or not number.isdigit():
                born = ''
            out.append({'nhl': int(number) if number.isdigit() else f'{first} {last}', 'first': first, 'last': last,
                        'birth': born, 'number': p.get('sweaterNumber'), 'position': p.get('positionCode') or '?',
                        'hand': p.get('shootsCatches') or '', 'height': p.get('heightInInches'),
                        'weight': p.get('weightInPounds'), 'country': p.get('birthCountry') or '',
                        'birthplace': _word(p, 'birthCity')})
    if len(out) < 15:
        raise FormatError('api-web.nhle.com answered with an incomplete roster')
    if (bad := _short(out)):
        raise FormatError(f'api-web.nhle.com answered with a roster that has only {bad}')
    return out


def leave_out_undated(data):
    """Take the rows with no usable birth date out of the NHL and AHL lists of gather()'s `data`: nobody can be matched
    without one. Returns [(club, first, last)]."""
    out = []
    for kind in ('nhl', 'ahl'):
        for club, rows in data.get(kind, {}).items():
            good = []
            for p in rows:
                if _date_text(p.get('birth')):
                    good.append(p)
                else:
                    out.append((club, p.get('first', ''), p.get('last', '')))
            data[kind][club] = good
    return out


def _date_text(born):
    try:
        return datetime.date.fromisoformat(born).year > 1900
    except (TypeError, ValueError):
        return False


def _short(players):
    """What a club's list has too few of to be a whole one, or ''."""
    for name, where, least in (('goalies', 'G', 2), ('defencemen', 'D', 5), ('forwards', 'CLR', 9)):
        n = sum(p['position'] in where for p in players)
        if n < least:
            return f'{n} {name}'
    return ''


def check_clubs(rosters):
    """SyncError when the clubs' lists cannot all be right: releases would follow from a list that is wrong."""
    owner = {}
    for club in sorted(rosters):
        short = _short(rosters[club])
        same = {}
        for p in rosters[club]:
            if p['nhl'] in owner:
                same[owner[p['nhl']]] = same.get(owner[p['nhl']], 0) + 1
            owner.setdefault(p['nhl'], club)
        twin = next((c for c, n in same.items() if n >= 5), None)
        if short or twin:
            what = f'lists only {short}' if short else f'has the same players as {twin}'
            raise SyncError(f"Today's NHL rosters could not be used: NHL.com's list for {club} {what}. Nothing was changed. "
                            'Try again later.', 'format')


def parse_stats(raw):
    """A club's season numbers as its page gives them: {'season': int, 'skaters': {id: row}, 'goalies': {id: row}}.
    The numbers are kept as the page has them; `_combine` adds up the clubs of a player who was traded."""
    body = json.loads(raw)
    sk, gl = body.get('skaters'), body.get('goalies')
    if not isinstance(sk, list) or not isinstance(gl, list):
        raise FormatError('api-web.nhle.com answered with season numbers in a shape the app does not read')
    try:
        season = int(body.get('season'))
    except (TypeError, ValueError):
        season = 0
    out = {'season': season, 'skaters': {}, 'goalies': {}}
    for kind, rows in (('skaters', sk), ('goalies', gl)):
        for p in rows:
            if not isinstance(p, dict):
                continue
            pid = p.get('playerId')
            if not isinstance(pid, int) or isinstance(pid, bool):
                continue
            row = {k: v for k, v in p.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
            if isinstance(p.get('positionCode'), str):
                row['positionCode'] = p['positionCode']
            out[kind][str(pid)] = row
    return out


_SUM = ('gamesPlayed', 'goals', 'assists', 'points', 'shots', 'penaltyMinutes', 'powerPlayGoals', 'shorthandedGoals',
        'gameWinningGoals', 'overtimeGoals', 'plusMinus', 'wins', 'losses', 'overtimeLosses', 'goalsAgainst', 'saves',
        'shotsAgainst', 'shutouts', 'gamesStarted', 'timeOnIce')
_MEAN = ('avgTimeOnIcePerGame', 'avgShiftsPerGame', 'faceoffWinPctg', 'savePercentage', 'goalsAgainstAverage')


def _combine(a, b):
    """One player's rows of two clubs in the same season added up: totals add, per-game numbers weigh by games."""
    out = dict(a)
    for k in _SUM:
        if k in a or k in b:
            out[k] = (a.get(k) or 0) + (b.get(k) or 0)
    wa, wb = (a.get('gamesPlayed') or 0), (b.get('gamesPlayed') or 0)
    for k in _MEAN:
        if k in a and k in b:
            out[k] = (a[k] * wa + b[k] * wb) / (wa + wb) if wa + wb else (a[k] + b[k]) / 2
        elif k in b:
            out[k] = b[k]
    if out.get('shotsAgainst'):
        out['savePercentage'] = (out.get('saves') or 0) / out['shotsAgainst']
    if out.get('timeOnIce'):
        out['goalsAgainstAverage'] = (out.get('goalsAgainst') or 0) * 3600 / out['timeOnIce']
    return out


def parse_edge(raw):
    """One skater's NHL Edge numbers: top skating speed (mph), 20+ mph bursts, top and average shot speed (mph) and
    defensive-zone share (0-1). FormatError when the page has none of them."""
    body = json.loads(raw)
    sk, sh = body.get('skatingSpeedDetails'), body.get('shotSpeedDetails')
    if not isinstance(sk, dict) or not isinstance(sh, dict):
        raise FormatError('api-web.nhle.com answered with NHL Edge numbers in a shape the app does not read')

    def speed(d, key):
        v = (d.get(key) or {}).get('imperial') if isinstance(d.get(key), dict) else None
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None

    bursts = sum(v for k in ('burstsOver22', 'bursts20To22')
                 if isinstance((v := sk.get(k)), (int, float)) and not isinstance(v, bool))
    zt = body.get('zoneTimeDetails') if isinstance(body.get('zoneTimeDetails'), dict) else {}
    dzone = zt.get('defensiveZonePctg')
    out = {'speed': speed(sk, 'maxSkatingSpeed'), 'bursts': bursts, 'shot': speed(sh, 'topShotSpeed'),
           'avgshot': speed(sh, 'avgShotSpeed'),
           'dzone': dzone if isinstance(dzone, (int, float)) and not isinstance(dzone, bool) else None}
    if out['speed'] is None and out['shot'] is None:
        raise FormatError('NHL Edge has no numbers for this player')
    return out


def parse_schedule(raw):
    """The club's last finished game that counted: [season, game id] or None."""
    done = [g for g in json.loads(raw)['games'] if g['gameState'] in ('OFF', 'FINAL') and g['gameType'] in (2, 3)]
    if not done:
        return None
    g = max(done, key=lambda g: (g['gameDate'], g['id']))
    return [g['season'], g['id']]


def parse_report(raw):
    """[[number, name in capitals, 'C' or 'A']] of both clubs in a game's roster report."""
    text = html.unescape(raw.decode('latin1'))
    rows = re.findall(r'<td[^>]*>\s*(\d+)\s*</td>\s*<td[^>]*>\s*\w+\s*</td>\s*<td[^>]*>\s*([^<>()]+?)\s*\((C|A)\)\s*</td>', text)
    found = [[int(n), name, letter] for n, name, letter in rows]
    if not found or 'teamHeading' not in text:
        raise FormatError("www.nhl.com's game report has no letters in it")
    return found


def parse_lines(raw):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', raw.decode('utf-8', 'replace'), re.S)
    if not m:
        raise FormatError('www.dailyfaceoff.com changed the page this reads')
    c = json.loads(m[1])['props']['pageProps']['combinations']
    players = [{'name': p['name'], 'spot': p['positionIdentifier'] or '', 'unit': p['groupIdentifier'] or '',
                'hurt': (p.get('injuryStatus') or '').lower()} for p in c['players']]
    if sum(p['unit'][:1] in 'fdg' and p['unit'] != '' for p in players) < 15:
        raise FormatError('www.dailyfaceoff.com lists no full lineup')
    return {'updated': (c.get('updatedAt') or '')[:10], 'source': c.get('sourceName') or '', 'players': players}


def _feed(raw):
    text = raw.decode('utf-8', 'replace').strip()
    return json.loads(text[1:-1] if text[:1] == '(' else text)


def parse_ahl_clubs(raw):
    body = _feed(raw)
    clubs = [[str(t['id']), t['name']] for t in body['teams'] if str(t['id']) != '-1']
    if len(clubs) < 20:
        raise FormatError("theahl.com's feed lists no clubs")
    return {'season': str(body['current_season_id']), 'clubs': clubs}


def parse_ahl_roster(raw):
    out = []
    for block in _feed(raw)['roster']:
        for section in block['sections']:
            group = {'Forwards': 'F', 'Defenders': 'D', 'Goalies': 'G'}.get(section['title'])
            for item in section['data'] if group else ():
                r = item['row']
                first, _, last = r['name'].strip().partition(' ')
                pos = (r.get('position') or group).split('/')[0].upper()
                pos = {'LW': 'L', 'RW': 'R', 'LD': 'D', 'RD': 'D', 'W': 'F'}.get(pos, pos)
                feet, _, inches = (r.get('height_hyphenated') or '').partition('-')
                num, w = str(r.get('tp_jersey_number') or ''), str(r.get('w') or '')
                out.append({'first': first, 'last': last, 'birth': r.get('birthdate') or '',
                            'number': int(num) if num.isdigit() else None,
                            'position': pos if pos in ('C', 'L', 'R', 'D', 'G', 'F') else group,
                            'hand': r.get('shoots') or r.get('catches') or '',
                            'height': int(feet) * 12 + int(inches) if feet.isdigit() and inches.isdigit() else None,
                            'weight': int(w) if w.isdigit() else None, 'country': '', 'birthplace': ''})
    if len(out) < 10:
        raise FormatError("theahl.com's feed has an incomplete roster")
    return out


# --- AHL season stats (theahl.com hockeytech statviewfeed) ------------------------------------------
# The AHL feed returns JSONP `(...)`.  The players view needs `season=<id>` to select a past season (season_id is
# accepted only for the current one); goalie stats live behind `position=goalies`.  Rows are compacted to the fields
# the Centre Ice AHL ratings model reads.
MIN_AHL_SKATERS, MIN_AHL_GOALIES, MIN_AHL_TEAMS = 50, 10, 2
_AHL_SKATER_FIELDS = ('player_id', 'name', 'position', 'team_code', 'games_played', 'goals', 'assists', 'points',
                      'shots', 'plus_minus', 'penalty_minutes', 'power_play_goals', 'short_handed_goals')
_AHL_GOALIE_FIELDS = ('player_id', 'name', 'team_code', 'games_played', 'minutes_played', 'saves', 'shots',
                      'save_percentage', 'goals_against', 'goals_against_average', 'wins', 'losses', 'ot_losses',
                      'shutouts')
_AHL_SKATER_NUM = ('games_played', 'goals', 'assists', 'points', 'shots', 'plus_minus', 'penalty_minutes',
                   'power_play_goals', 'short_handed_goals')
_AHL_GOALIE_NUM = ('games_played', 'saves', 'shots', 'save_percentage', 'goals_against', 'goals_against_average',
                   'wins', 'losses', 'ot_losses', 'shutouts')


def _ahl_json(raw, what):
    try:
        body = _feed(raw)
    except (ValueError, TypeError):
        raise FormatError(f"theahl.com's feed changed the {what} (not JSON)") from None
    if not isinstance(body, (dict, list)) or (isinstance(body, dict) and 'error' in body):
        raise FormatError(f"theahl.com's feed changed the {what}")
    return body


def _ahl_rows(body, what):
    """Rows of the statviewfeed `sections[0].data` shape."""
    if isinstance(body, list) and body and isinstance(body[0], dict) and 'sections' in body[0]:
        sections = body[0]['sections']
    elif isinstance(body, dict) and 'sections' in body:
        sections = body['sections']
    else:
        raise FormatError(f"theahl.com's feed changed the {what}")
    if not isinstance(sections, list) or not sections:
        raise FormatError(f"theahl.com's feed has no {what} sections")
    out = []
    for section in sections:
        data = section.get('data') if isinstance(section, dict) else None
        if not isinstance(data, list):
            raise FormatError(f"theahl.com's feed changed the {what} rows")
        for item in data:
            row = item.get('row') if isinstance(item, dict) else None
            if isinstance(row, dict):
                out.append(row)
    return out


def _ahl_int(row, key, what):
    if key not in row:
        raise FormatError(f"theahl.com's feed changed the {what} (missing {key})")
    text = str(row.get(key) if row.get(key) is not None else '').strip()
    if text in ('', '-', 'NA', 'null'):
        return 0
    try:
        value = float(text)
    except (TypeError, ValueError):
        raise FormatError(f"theahl.com's feed changed the {what} ({key} is not a number)") from None
    if not math.isfinite(value):
        raise FormatError(f"theahl.com's feed changed the {what} ({key} is not a number)")
    return int(round(value))


def _ahl_float(row, key, what):
    if key not in row:
        raise FormatError(f"theahl.com's feed changed the {what} (missing {key})")
    text = str(row.get(key) if row.get(key) is not None else '').strip()
    if text in ('', '-', 'NA', 'null'):
        return 0.0
    try:
        value = float(text)
    except (TypeError, ValueError):
        raise FormatError(f"theahl.com's feed changed the {what} ({key} is not a number)") from None
    if not math.isfinite(value):
        raise FormatError(f"theahl.com's feed changed the {what} ({key} is not a number)")
    return value


def _ahl_minutes(row, what):
    """The goalie feed writes ice time as MM:SS (or HH:MM:SS); return minutes as a float."""
    if 'minutes_played' not in row:
        raise FormatError(f"theahl.com's feed changed the {what} (missing minutes_played)")
    text = str(row.get('minutes_played') if row.get('minutes_played') is not None else '').strip()
    if not text or text in ('-', 'NA', 'null'):
        return 0.0
    if ':' not in text:
        try:
            value = float(text)
        except (TypeError, ValueError):
            raise FormatError(f"theahl.com's feed changed the {what} (minutes_played is not a time)") from None
        if not math.isfinite(value):
            raise FormatError(f"theahl.com's feed changed the {what} (minutes_played is not a time)")
        return value
    try:
        parts = [int(p) for p in text.split(':')]
    except (TypeError, ValueError):
        raise FormatError(f"theahl.com's feed changed the {what} (minutes_played is not a time)") from None
    if len(parts) == 2:
        return parts[0] + parts[1] / 60.0
    if len(parts) == 3:
        return parts[0] * 60.0 + parts[1] + parts[2] / 60.0
    raise FormatError(f"theahl.com's feed changed the {what} (minutes_played is not a time)")


def parse_ahl_bootstrap(raw):
    """The AHL feed's bootstrap: current regular season id, the regular seasons (newest first) and the clubs."""
    body = _ahl_json(raw, 'bootstrap page')
    if not isinstance(body, dict):
        raise FormatError("theahl.com's feed changed the bootstrap page")
    try:
        current = int(str(body.get('current_season_id')).strip())
    except (TypeError, ValueError):
        raise FormatError("theahl.com's feed changed the bootstrap page (no current season)") from None
    raw_seasons = body.get('regularSeasons')
    if not isinstance(raw_seasons, list) or not raw_seasons:
        raise FormatError("theahl.com's feed changed the bootstrap page (no regular seasons)")
    seasons = []
    for item in raw_seasons:
        if not isinstance(item, dict):
            continue
        try:
            sid = int(str(item.get('id')).strip())
        except (TypeError, ValueError):
            continue
        if sid > 0 and sid not in seasons:
            seasons.append(sid)
    if not seasons or current <= 0:
        raise FormatError("theahl.com's feed changed the bootstrap page (no regular seasons)")
    seasons = [current] + [s for s in seasons if s != current]
    raw_teams = body.get('teamsNoAll') if isinstance(body.get('teamsNoAll'), list) else body.get('teams')
    if not isinstance(raw_teams, list):
        raise FormatError("theahl.com's feed changed the bootstrap page (no teams)")
    teams = []
    for t in raw_teams:
        if not isinstance(t, dict):
            continue
        tid = str(t.get('id') or '').strip()
        name = t.get('name') if isinstance(t.get('name'), str) else ''
        if tid in ('', '-1') or not name.strip():
            continue
        code = t.get('team_code') if isinstance(t.get('team_code'), str) else ''
        teams.append({'id': tid, 'name': name.strip(), 'code': code.strip().upper()})
    if len(teams) < MIN_AHL_TEAMS:
        raise FormatError("theahl.com's feed lists no full set of clubs")
    return {'current_season': str(current), 'seasons': seasons, 'teams': teams}


def parse_ahl_stats_skaters(raw, season=None):
    """The AHL players view (position=skaters) -> {'season': int, 'players': {str(id): compact skater row}}."""
    what = 'skater stats'
    rows = _ahl_rows(_ahl_json(raw, what), what)
    out = {}
    for row in rows:
        for key in _AHL_SKATER_FIELDS:
            if key not in row:
                raise FormatError(f"theahl.com's feed changed the {what} (missing {key})")
        try:
            pid = int(str(row.get('player_id')).strip())
        except (TypeError, ValueError):
            raise FormatError(f"theahl.com's feed changed the {what} (player_id is not a number)") from None
        if pid <= 0 or str(pid) in out:
            raise FormatError(f"theahl.com's feed answered with a duplicate or invalid player id in the {what}")
        pos = str(row.get('position') or '').strip().upper()
        if pos == 'G':
            continue                       # the skaters view also carries goalie rows; goalie stats come from the goalie view
        if pos not in ('C', 'LW', 'RW', 'F', 'D'):
            raise FormatError(f"theahl.com's feed changed the {what} (position is not a hockey position)")
        name = str(row.get('name') or '').strip()
        if not name:
            raise FormatError(f"theahl.com's feed changed the {what} (a player has no name)")
        league_team = str(row.get('team_code') or '').strip().upper()
        if not league_team:
            raise FormatError(f"theahl.com's feed changed the {what} (a player has no team)")
        compact = {'player_id': pid, 'name': name, 'position': pos, 'team_code': league_team}
        for key in _AHL_SKATER_NUM:
            compact[key] = _ahl_int(row, key, what)
        out[str(pid)] = compact
    if len(out) < MIN_AHL_SKATERS:
        raise FormatError(f"theahl.com's feed answered with incomplete {what} ({len(out)} skaters)")
    try:
        season_id = int(season) if season is not None else 0
    except (TypeError, ValueError):
        season_id = 0
    return {'season': season_id, 'players': out}


def parse_ahl_stats_goalies(raw, season=None):
    """The AHL players view (position=goalies) -> {'season': int, 'players': {str(id): compact goalie row}}."""
    what = 'goalie stats'
    rows = _ahl_rows(_ahl_json(raw, what), what)
    out = {}
    for row in rows:
        for key in _AHL_GOALIE_FIELDS:
            if key not in row:
                raise FormatError(f"theahl.com's feed changed the {what} (missing {key})")
        try:
            pid = int(str(row.get('player_id')).strip())
        except (TypeError, ValueError):
            raise FormatError(f"theahl.com's feed changed the {what} (player_id is not a number)") from None
        if pid <= 0 or str(pid) in out:
            raise FormatError(f"theahl.com's feed answered with a duplicate or invalid player id in the {what}")
        name = str(row.get('name') or '').strip()
        if not name:
            raise FormatError(f"theahl.com's feed changed the {what} (a player has no name)")
        league_team = str(row.get('team_code') or '').strip().upper()
        if not league_team:
            raise FormatError(f"theahl.com's feed changed the {what} (a player has no team)")
        compact = {'player_id': pid, 'name': name, 'position': 'G', 'team_code': league_team,
                   'minutes_played': _ahl_minutes(row, what)}
        for key in _AHL_GOALIE_NUM:
            compact[key] = _ahl_int(row, key, what) if key in ('games_played', 'saves', 'shots', 'goals_against',
                                                               'wins', 'losses', 'ot_losses', 'shutouts') \
                else _ahl_float(row, key, what)
        compact['shots_against'] = compact.pop('shots')
        out[str(pid)] = compact
    if len(out) < MIN_AHL_GOALIES:
        raise FormatError(f"theahl.com's feed answered with incomplete {what} ({len(out)} goalies)")
    try:
        season_id = int(season) if season is not None else 0
    except (TypeError, ValueError):
        season_id = 0
    return {'season': season_id, 'players': out}


# --- MoneyPuck.com public seasonSummary CSVs ---------------------------------------------------------
# Compact rows keep only what the Centre Ice raw-stat ratings engine reads.  Listed public CSVs only;
# per-user local cache, no redistribution, MoneyPuck.com credit.
MIN_SKATERS, MIN_GOALIES = 50, 10
_MP_SKATERS = ('playerId', 'season', 'name', 'team', 'position', 'games_played', 'icetime', 'shifts',
               'I_F_goals', 'I_F_xGoals', 'I_F_shotsOnGoal', 'I_F_primaryAssists', 'I_F_secondaryAssists',
               'I_F_points', 'I_F_hits', 'I_F_takeaways', 'I_F_giveaways', 'I_F_penalityMinutes',
               'shotsBlockedByPlayer', 'OnIce_F_xGoals', 'OnIce_A_xGoals', 'OnIce_F_goals', 'OnIce_A_goals',
               'onIce_xGoalsPercentage', 'I_F_oZoneShiftStarts', 'I_F_dZoneShiftStarts', 'I_F_highDangerGoals',
               'I_F_highDangerxGoals', 'I_F_rebounds', 'faceoffsWon', 'faceoffsLost')
_MP_SKATERS_OPTIONAL = ('gameScore', 'onIce_corsiPercentage', 'onIce_fenwickPercentage',
                        'I_F_neutralZoneShiftStarts', 'I_F_highDangerShots')
_MP_GOALIES = ('playerId', 'season', 'name', 'team', 'games_played', 'icetime', 'xGoals', 'goals',
               'ongoal', 'unblocked_shot_attempts', 'highDangerShots', 'highDangerxGoals', 'highDangerGoals',
               'lowDangerxGoals', 'lowDangerGoals', 'mediumDangerxGoals', 'mediumDangerGoals', 'xRebounds',
               'rebounds', 'xFreeze', 'freeze', 'blocked_shot_attempts')
_MP_TEXT = ('name', 'team', 'position')
_MP_INT = ('season',)


def _mp_value(text, key, label):
    """A compact CSV cell: text stays text, numbers become int/float, blank/NA becomes None."""
    if key in _MP_TEXT:
        return (text or '').strip()
    raw = (text or '').strip()
    if raw == '' or raw.lower() in ('na', 'nan', 'null', 'none', '-'):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise FormatError(f'MoneyPuck.com changed the {label} table ({key} is not a number)') from None
    if not math.isfinite(value):
        return None
    if key in _MP_INT or (value.is_integer() and '.' not in raw and 'e' not in raw.lower()):
        return int(value)
    return value


def _parse_moneypuck(raw, kind):
    """Shared CSV reader for the two public seasonSummary tables.  Raises FormatError, never leaves it to Web.read."""
    label = 'skater' if kind == 'skaters' else 'goalie'
    required = _MP_SKATERS if kind == 'skaters' else _MP_GOALIES
    optional = _MP_SKATERS_OPTIONAL if kind == 'skaters' else ()
    least = MIN_SKATERS if kind == 'skaters' else MIN_GOALIES
    if isinstance(raw, (bytes, bytearray)):
        try:
            text = bytes(raw).decode('utf-8-sig')
        except UnicodeDecodeError:
            raise FormatError(f'MoneyPuck.com answered with the {label} table in text this app cannot read') from None
    elif isinstance(raw, str):
        text = raw.lstrip('\ufeff')
    else:
        raise FormatError(f'MoneyPuck.com answered with the {label} table in a shape this app does not read')
    if not text.strip() or text.lstrip().startswith('<'):
        raise FormatError(f'MoneyPuck.com answered with the {label} table as a web page, not CSV')
    try:
        reader = csv.DictReader(io.StringIO(text, newline=''))
        fields = reader.fieldnames or []
        rows = list(reader)
    except (csv.Error, UnicodeDecodeError, ValueError):
        raise FormatError(f'MoneyPuck.com answered with the {label} table in a shape this app does not read') from None
    missing = [c for c in (*required, 'situation') if c not in fields]
    if missing:
        raise FormatError(f'MoneyPuck.com changed the {label} table (missing {", ".join(missing)})')
    if len(rows) > 20000:
        raise FormatError(f'MoneyPuck.com answered with an implausibly large {label} table')
    out, seasons = {}, set()
    extra = [c for c in optional if c in fields]
    for row in rows:
        if (row.get('situation') or '').strip().lower() != 'all':
            continue
        pid_raw = (row.get('playerId') or '').strip()
        try:
            pid = int(pid_raw)
        except (TypeError, ValueError):
            raise FormatError(f'MoneyPuck.com changed the {label} table (playerId is not a number)') from None
        if pid <= 0 or str(pid) in out:
            raise FormatError(f'MoneyPuck.com answered with a duplicate or invalid player id in the {label} table')
        season = _mp_value(row.get('season'), 'season', label)
        if not isinstance(season, int) or season < 1900:
            raise FormatError(f'MoneyPuck.com changed the {label} table (season is not a year)')
        seasons.add(season)
        if len(seasons) > 1:
            raise FormatError(f'MoneyPuck.com answered with the {label} table for more than one season')
        compact = {'playerId': pid, 'season': season}
        for c in required:
            if c in ('playerId', 'season'):
                continue
            compact[c] = _mp_value(row.get(c), c, label)
        for c in extra:
            compact[c] = _mp_value(row.get(c), c, label)
        if not compact.get('name'):
            raise FormatError(f'MoneyPuck.com changed the {label} table (a player has no name)')
        out[str(pid)] = compact
    if len(out) < least:
        raise FormatError(f'MoneyPuck.com answered with an incomplete {label} table ({len(out)} rows)')
    return {'season': next(iter(seasons)), 'players': out}


def parse_moneypuck_skaters(raw):
    """MoneyPuck.com skaters.csv (situation=all) -> {'season': int, 'players': {str(id): compact row}}."""
    return _parse_moneypuck(raw, 'skaters')


def parse_moneypuck_goalies(raw):
    """MoneyPuck.com goalies.csv (situation=all) -> {'season': int, 'players': {str(id): compact row}}."""
    return _parse_moneypuck(raw, 'goalies')


# --- everything an update needs --------------------------------------------------------------------
NAMES = {'nhl': 'NHL.com rosters', 'stats': 'NHL.com season numbers', 'letters': 'NHL.com game reports',
         'lines': 'Daily Faceoff', 'ahl': 'AHL rosters', 'seasons': 'NHL.com past seasons', 'edge': 'NHL Edge',
         'moneypuck': 'MoneyPuck.com', 'ahl_stats': 'AHL stats'}


SKATERS = 32 * 22       # about how many NHL Edge is asked about, until today's rosters say it


def _ask(web, url, parse, tag=''):
    return lambda: web.read(url, parse, tag=tag)


def gather(parts, clubs, refresh=True, progress=None, cache=None, used=None):
    """{'nhl': {club: [player]}, 'stats': {NHL.com id: [...]}, 'letters': {club: [[number, NAME, letter]]}, 'lines': {club: page},
    'ahl': {club name in the game: [player]}, 'sources': [...]} for the wanted `parts` ('nhl' always) and `clubs` (all 32
    rosters are read whatever the clubs: a player may come from any). Raises SyncError without the NHL rosters.
    progress(text, done, total): done / total only ever grows, from 0 to 1, whatever turns out to be needed on the way."""
    progress = progress or (lambda text, done, total: None)
    need_stats = any(p in parts for p in ('stats', 'ratings', 'moneypuck'))
    total = [32 + 32 * need_stats + len(clubs) * (2 * ('letters' in parts) + ('lines' in parts))
             + 33 * ('ahl' in parts) + (64 + SKATERS) * ('ratings' in parts) + 6 * ('moneypuck' in parts)
             + 7 * ('ahl_stats' in parts)]
    count, share = [0], [0.0]
    data = {'nhl': {}, 'stats': {}, 'letters': {}, 'lines': {}, 'ahl': {}, 'sources': []}

    def run(key, jobs):
        """Run one source's jobs; (its good answers, the failed ones)."""
        web = webs.setdefault(key, Web(refresh, folder=cache) if cache else Web(refresh))

        def step():
            # each answer takes its part of what is left, so a total that changes never moves the bar back
            share[0] = min(1.0, share[0] + (1 - share[0]) / max(1, total[0] - count[0]))
            count[0] += 1
            progress(NAMES[key], share[0], 1)
        got = web.each({k: j(web) for k, j in jobs.items()}, step)
        bad = {k: v for k, v in got.items() if isinstance(v, Exception)}
        return {k: v for k, v in got.items() if k not in bad}, bad

    def note(key, bad, extra=''):
        web = webs[key]
        problem, error = extra, next(iter(bad.values())) if bad else web.error if web.saved else None
        if bad:
            problem = f'{_why(next(iter(bad.values())))} Missing: {", ".join(sorted(map(str, bad)))}.'
        elif web.saved:
            problem = f'{_why(web.error)} The saved copy is used.'
        data['sources'].append({'key': key, 'name': NAMES[key], 'as_of': slots.when(web.oldest) if web.oldest else '',
                                'saved': web.saved or not refresh, 'problem': problem, 'detail': _detail(error)})
    webs = {}
    progress(NAMES['nhl'], 0, 1)
    got, bad = run('nhl', {c: lambda w, c=c: _ask(w, f'{NHL}/roster/{c}/current', parse_roster) for c in CLUBS})
    if bad:
        e = next(iter(bad.values()))
        raise SyncError(f"Today's NHL rosters could not be read. {_why(e)} Nothing was changed.",
                        'format' if isinstance(e, FormatError) else 'network', detail=_detail(e))
    data['nhl'] = got
    skaters = sorted({str(p['nhl']) for club in got.values() for p in club if p['position'] != 'G'})
    if 'ratings' in parts:
        total[0] += len(skaters) - SKATERS
    note('nhl', {})
    detail = {}                           # 'skaters'/'goalies' -> NHL id -> {season: row of one club}
    if need_stats:
        got, bad = run('stats', {c: lambda w, c=c: _ask(w, f'{NHL}/club-stats/{c}/now', parse_stats) for c in CLUBS})
        for page in got.values():
            for kind in ('skaters', 'goalies'):
                for nhl_id, row in page[kind].items():
                    by = detail.setdefault(kind, {}).setdefault(nhl_id, {})
                    by[page['season']] = row if page['season'] not in by else _combine(by[page['season']], row)
        if 'stats' in parts:
            for kind, pid, by in ((k, pid, by) for k, rows in detail.items() for pid, by in rows.items()):
                if not by:
                    continue
                row, n = by[max(by)], by[max(by)].get('gamesPlayed') or 0
                if not n:
                    continue
                if kind == 'goalies':
                    data['stats'][pid] = [n, row.get('savePercentage') or 0.88, row.get('gamesStarted') or 0]
                else:
                    data['stats'][pid] = [n, (row.get('points') or 0) / n, (row.get('avgTimeOnIcePerGame') or 0) / 60]
            note('stats', bad)
    if 'moneypuck' in parts:
        seasons_now = sorted({p['season'] for p in got.values() if p.get('season')}, reverse=True)
        if seasons_now:
            y = seasons_now[0] // 10000
            years = [y, y - 1, y - 2]
            jobs = {}
            for yr in years:
                for kind, parser in (('skaters', parse_moneypuck_skaters), ('goalies', parse_moneypuck_goalies)):
                    jobs[f'{kind}/{yr}'] = (lambda w, yr=yr, kind=kind, parser=parser:
                                            _ask(w, MONEYPUCK.format(year=yr, kind=kind), parser))
            got_mp, bad_mp = run('moneypuck', jobs)
            seasons_mp = {}
            for yr in years:
                seasons_mp[str(yr)] = {}
                for kind in ('skaters', 'goalies'):
                    seasons_mp[str(yr)][kind] = got_mp.get(f'{kind}/{yr}')
            data['moneypuck'] = {'years': years, 'seasons': seasons_mp}
            note('moneypuck', bad_mp)
        else:
            data['sources'].append({'key': 'moneypuck', 'name': NAMES['moneypuck'], 'as_of': '',
                                    'saved': not refresh, 'detail': '',
                                    'problem': 'No NHL season numbers were available, so MoneyPuck.com was not read.'})
    if 'ratings' in parts:
        seasons = sorted({p['season'] for p in got.values() if p.get('season')}, reverse=True)
        if seasons:
            cur = seasons[0]
            y = cur // 10000
            old = [(y - 1) * 10000 + y, (y - 2) * 10000 + y - 1]
            past, bad = run('seasons', {f'{c}/{s}': (lambda w, c=c, s=s: _ask(w, f'{NHL}/club-stats/{c}/{s}/2', parse_stats))
                                       for s in old for c in CLUBS})
            for page in past.values():
                if page.get('season') not in old:
                    continue
                for kind in ('skaters', 'goalies'):
                    for nhl_id, row in page[kind].items():
                        by = detail.setdefault(kind, {}).setdefault(nhl_id, {})
                        by[page['season']] = row if page['season'] not in by else _combine(by[page['season']], row)
            note('seasons', bad)
            merged = {}
            for kind in ('skaters', 'goalies'):
                for pid, by in detail.get(kind, {}).items():
                    merged.setdefault(pid, {}).update(by)
            data['ratings'] = {'seasons': [cur, *old], 'players': merged, 'edge': {}}
            if skaters:
                edge, bad = run('edge', {i: (lambda w, i=i: _ask(w, f'{NHL}/edge/skater-comparison/{i}/{cur}/2', parse_edge))
                                        for i in skaters})
                data['ratings']['edge'] = edge
                if bad:
                    note('edge', {}, f'NHL Edge has no numbers for {len(bad)} player' + ('' if len(bad) == 1 else 's') + '.')
                else:
                    note('edge', {})
    if 'lines' in parts:
        data['lines'], bad = run('lines', {c: lambda w, c=c: _ask(w, FACEOFF.format(slug=SLUGS[c]), parse_lines)
                                           for c in clubs})
        note('lines', bad)
    if 'letters' in parts:
        games, bad = run('letters', {c: lambda w, c=c: _ask(w, f'{NHL}/club-schedule-season/{c}/now', parse_schedule)
                                     for c in clubs})
        games = {c: tuple(g) for c, g in games.items() if g}
        reports, worse = run('letters', {g: lambda w, g=g: _ask(
            w, REPORT.format(season=g[0], game=str(g[1])[4:]), parse_report) for g in set(games.values())})
        data['letters'] = {c: reports[g] for c, g in games.items() if g in reports}
        missing = {**bad, **{c: worse[g] for c, g in games.items() if g in worse}}
        note('letters', missing, '' if games or missing else 'No game of this season has been played yet.')
    if 'ahl' in parts:
        first, bad = run('ahl', {'the list of clubs': lambda w: _ask(
            w, AHL + '&view=bootstrap', parse_ahl_clubs, tag='ahl_clubs')})
        if first:
            top = first['the list of clubs']
            got, bad = run('ahl', {name: lambda w, i=i: _ask(
                w, f'{AHL}&view=roster&season_id={top["season"]}&team_id={i}', parse_ahl_roster)
                for i, name in top['clubs']})
            data['ahl'] = got
        note('ahl', bad)
    if 'ahl_stats' in parts:
        first, bad = run('ahl_stats', {'bootstrap': lambda w: _ask(
            w, AHL + '&view=bootstrap', parse_ahl_bootstrap, tag='ahl_stats')})
        if first:
            boot = first['bootstrap']
            seasons = boot['seasons'][:3]
            total[0] += 2 * len(seasons) - 6
            jobs = {}
            for sid in seasons:
                jobs[f'skaters/{sid}'] = (
                    lambda w, sid=sid: _ask(
                        w, f'{AHL}&view=players&season={sid}&season_id={sid}&limit=5000&position=skaters',
                        lambda raw, sid=sid: parse_ahl_stats_skaters(raw, sid)))
                jobs[f'goalies/{sid}'] = (
                    lambda w, sid=sid: _ask(
                        w, f'{AHL}&view=players&season={sid}&season_id={sid}&limit=5000&position=goalies&qualified=all',
                        lambda raw, sid=sid: parse_ahl_stats_goalies(raw, sid)))
            got_stats, bad_stats = run('ahl_stats', jobs)
            players = {str(sid): {'skaters': got_stats.get(f'skaters/{sid}'),
                                  'goalies': got_stats.get(f'goalies/{sid}')} for sid in seasons}
            data['ahl_stats'] = {'current_season': boot['current_season'], 'seasons': seasons,
                                 'teams': boot['teams'], 'players': players}
            all_bad = {**bad, **bad_stats}
            note('ahl_stats', all_bad)
        else:
            note('ahl_stats', bad)
    progress('Working out the changes', 1, 1)
    if used is not None:
        for web in webs.values():
            used.update(web.used)
    return data


def _why(e):
    """What went wrong in plain words."""
    if isinstance(e, FormatError):
        return str(e)[:1].upper() + str(e)[1:] + '.'
    if isinstance(e, NoCopy):
        return 'Nothing was downloaded before.'
    if isinstance(e, urllib.error.HTTPError):
        where = e.url.split('/')[2]
        return f'{where} is busy; try again in a few minutes.' if e.code in RETRY else f'{where} did not have the page.'
    return 'The website could not be reached. Check the internet connection.'


def _detail(e):
    return f'{type(e).__name__}: {e}' if e is not None else ''
