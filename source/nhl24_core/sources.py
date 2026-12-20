"""Today's hockey from the web: rosters and season numbers (NHL.com), letters (NHL.com's game reports), lines and who is
hurt (Daily Faceoff), AHL rosters (theahl.com's feed). Every page read is checked for the shape this module expects and
kept in the cache folder; a page that cannot be had comes from there, however old, and says so.
"""
import concurrent.futures
import hashlib
import html
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import slots
from .errors import SyncError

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
HOSTS = {u.split('/')[2] for u in (NHL, REPORT, FACEOFF, AHL)}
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
        size += len(part)
        if time.monotonic() > end or size > BIGGEST:
            raise TimeoutError('the page took too long')
        parts.append(part)
    return b''.join(parts)


def _get(url):
    """The bytes of a page (the one place that uses the network; tests replace it)."""
    try:
        import certifi
        context = ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError):
        context = ssl.create_default_context()
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _SameHosts())
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    for attempt in range(TRIES):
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
            time.sleep(pause)


def _check(body):
    return hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()


class Web:
    """Reads pages through the cache. `refresh=False` never uses the network. `oldest` and `saved` say how old the
    oldest page used is and whether any came from an older copy because the download failed."""

    def __init__(self, refresh=True, clock=time.time):
        self.refresh, self.clock = refresh, clock
        self._lock = threading.Lock()
        self._reset()

    def _reset(self):
        self.oldest, self.saved, self.error = None, False, None

    def _path(self, url):
        return os.path.join(cache_dir(), 'web', hashlib.sha1(url.encode()).hexdigest()[:20] + '.json')

    def _kept(self, url):
        try:
            with open(self._path(url), encoding='utf-8') as f:
                d = json.load(f)
            good = d['version'] == CACHE_VERSION and d['url'] == url and d['check'] == _check(d['body'])
            return (float(d['at']), d['body']) if good else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _keep(self, url, at, body):
        path = self._path(url)
        tmp = f'{path}.{threading.get_ident()}.tmp'
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'version': CACHE_VERSION, 'url': url, 'at': at, 'check': _check(body), 'body': body}, f)
            os.replace(tmp, path)
        except OSError:
            pass                    # a full disk must not stop the update

    def read(self, url, parse):
        """parse(bytes) of a page, from the cache while it is fresh. Raises FormatError or OSError."""
        kept, now = self._kept(url), self.clock()
        if kept and (not self.refresh or now - kept[0] < FRESH):
            return self._used(*kept)
        if not self.refresh:
            raise NoCopy('there is no saved copy')
        try:
            try:
                body = parse(_get(url))
            except (KeyError, TypeError, IndexError, AttributeError, UnicodeDecodeError, json.JSONDecodeError) as e:
                raise FormatError(f'{url.split("/")[2]} changed the page this reads ({type(e).__name__})') from e
        except (OSError, FormatError) as e:
            if not kept:
                raise
            with self._lock:
                self.saved, self.error = True, e
            return self._used(*kept)
        body = json.loads(json.dumps(body))         # the same shape now as when it comes from the cache
        self._keep(url, now, body)
        return self._used(now, body)

    def _used(self, at, body):
        with self._lock:
            self.oldest = at if self.oldest is None else min(self.oldest, at)
        return body

    def each(self, jobs, step):
        """{key: value or the exception} of {key: function}, several at once; step() in this thread after each."""
        out = {}
        pool = concurrent.futures.ThreadPoolExecutor(WORKERS, thread_name_prefix='update')
        try:
            waiting = {pool.submit(fn): key for key, fn in jobs.items()}
            for f in concurrent.futures.as_completed(waiting):
                e = f.exception()
                if e is not None and not isinstance(e, (OSError, FormatError)):
                    raise e
                out[waiting[f]] = e if e is not None else f.result()
                step()
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        return out


# --- the pages -------------------------------------------------------------------------------------
def _word(d, key):
    return ((d.get(key) or {}).get('default') or '').strip()


def parse_roster(raw):
    body, out = json.loads(raw), []
    for group in ('forwards', 'defensemen', 'goalies'):
        for p in body[group]:
            out.append({'nhl': int(p['id']), 'first': _word(p, 'firstName'), 'last': _word(p, 'lastName'),
                        'birth': p['birthDate'], 'number': p.get('sweaterNumber'), 'position': p['positionCode'],
                        'hand': p.get('shootsCatches') or '', 'height': p.get('heightInInches'),
                        'weight': p.get('weightInPounds'), 'country': p.get('birthCountry') or '',
                        'birthplace': _word(p, 'birthCity')})
    if len(out) < 15 or not all(p['first'] and p['last'] and len(p['birth']) == 10 and p['position'] in 'CLRDG'
                                for p in out):
        raise FormatError('api-web.nhle.com answered with an incomplete roster')
    if (bad := _short(out)):
        raise FormatError(f'api-web.nhle.com answered with a roster that has only {bad}')
    return out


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


# --- everything an update needs --------------------------------------------------------------------
NAMES = {'nhl': 'NHL.com rosters', 'stats': 'NHL.com season numbers', 'letters': 'NHL.com game reports',
         'lines': 'Daily Faceoff', 'ahl': 'AHL rosters', 'seasons': 'NHL.com past seasons', 'edge': 'NHL Edge'}


def _ask(web, url, parse):
    return lambda: web.read(url, parse)


def gather(parts, clubs, refresh=True, progress=None):
    """{'nhl': {club: [player]}, 'stats': {NHL.com id: [...]}, 'letters': {club: [[number, NAME, letter]]}, 'lines': {club: page},
    'ahl': {club name in the game: [player]}, 'sources': [...]} for the wanted `parts` ('nhl' always) and `clubs` (all 32
    rosters are read whatever the clubs: a player may come from any). Raises SyncError without the NHL rosters."""
    progress = progress or (lambda text, done, total: None)
    total = [32 + 32 * ('stats' in parts) + len(clubs) * (2 * ('letters' in parts) + ('lines' in parts))
             + 33 * ('ahl' in parts) + 64 * ('ratings' in parts)]
    count = [0]
    data = {'nhl': {}, 'stats': {}, 'letters': {}, 'lines': {}, 'ahl': {}, 'sources': []}

    def run(key, jobs):
        """Run one source's jobs; (its good answers, the failed ones)."""
        web = webs.setdefault(key, Web(refresh))

        def step():
            count[0] += 1
            progress(NAMES[key], min(count[0], total[0]), total[0])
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
    progress(NAMES['nhl'], 0, total[0])
    got, bad = run('nhl', {c: lambda w, c=c: _ask(w, f'{NHL}/roster/{c}/current', parse_roster) for c in CLUBS})
    if bad:
        e = next(iter(bad.values()))
        raise SyncError(f"Today's NHL rosters could not be read. {_why(e)} Nothing was changed.",
                        'format' if isinstance(e, FormatError) else 'network', detail=_detail(e))
    data['nhl'] = got
    note('nhl', {})
    detail = {}                           # 'skaters'/'goalies' -> NHL id -> {season: row of one club}
    if 'stats' in parts:
        got, bad = run('stats', {c: lambda w, c=c: _ask(w, f'{NHL}/club-stats/{c}/now', parse_stats) for c in CLUBS})
        for page in got.values():
            for kind in ('skaters', 'goalies'):
                for nhl_id, row in page[kind].items():
                    by = detail.setdefault(kind, {}).setdefault(nhl_id, {})
                    by[page['season']] = row if page['season'] not in by else _combine(by[page['season']], row)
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
                skaters = sorted({str(p['nhl']) for club in data['nhl'].values() for p in club if p['position'] != 'G'})
                if skaters:
                    total[0] += len(skaters)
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
        first, bad = run('ahl', {'the list of clubs': lambda w: _ask(w, AHL + '&view=bootstrap', parse_ahl_clubs)})
        if first:
            top = first['the list of clubs']
            got, bad = run('ahl', {name: lambda w, i=i: _ask(
                w, f'{AHL}&view=roster&season_id={top["season"]}&team_id={i}', parse_ahl_roster)
                for i, name in top['clubs']})
            data['ahl'] = got
        note('ahl', bad)
    progress('Working out the changes', total[0], total[0])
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
