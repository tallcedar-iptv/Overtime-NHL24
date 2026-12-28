"""`.otroster` update files: take the pages one Patch check used to another folder or PC, without internet.

A file is a ZIP with `about.json` (format number, app version, date, parts, page count) and flat `page-NNNNNN.json`
cache records, the same shape `nhl24_core.sources.Web` keeps. Opening one checks it as a stranger's file (limits, plain
names, allowed URLs and tags, checksums, body shapes), unpacks it into its own folder under the app's rosterupdate
folder, and a check reads only there with refresh=False. The normal cache is never overwritten; a refused file changes
nothing. The roster update check reads its pages from here; prospects' rights pages are included when a Prospects check
ran in the same session.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import uuid
import zipfile
import zlib

from nhl24_core import prospect_rights, sources
from nhl24_core.world import NUMBERS

from .. import VERSION
from . import durable, paths

EXT = '.otroster'
FORMAT = 1
MAX_ZIP = 32 << 20          # bytes of the file itself
MAX_PAGE = 8 << 20          # bytes of one page's JSON
MAX_TOTAL = 64 << 20        # bytes of all pages together
MAX_PAGES = 5000
ABOUT_MAX = 64 << 10
PLAIN_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*')
PAGE_NAME = re.compile(r'page-\d{6,}\.json')
PART_LABELS = {'nhl': 'NHL.com rosters', 'stats': 'NHL.com season numbers', 'seasons': 'NHL.com past seasons',
               'edge': 'NHL Edge', 'moneypuck': 'MoneyPuck.com', 'ahl': 'AHL rosters', 'ahl_stats': 'AHL stats',
               'lines': 'Daily Faceoff lines', 'letters': 'NHL.com game reports', 'prospects': "prospects' rights"}
PARTS = set(PART_LABELS)
MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
          'November', 'December')


class UpdateFileError(Exception):
    """A file that cannot be opened or saved; the text is one plain sentence for the player."""


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _text(v):
    return isinstance(v, str)


def date_text(iso):
    """'2026-12-27' -> '27 December 2026'."""
    d = datetime.date.fromisoformat(iso)
    return f'{d.day} {MONTHS[d.month - 1]} {d.year}'


def _cache_name(url, tag):
    key = url if not tag else url + '\0' + str(tag)
    return hashlib.sha1(key.encode()).hexdigest()[:20] + '.json'


# --- what URLs and bodies the app itself asks for -------------------------------------------------
_AHL = re.escape(sources.AHL)
_NHL = re.escape(sources.NHL)
_ROSTERS = {f'{sources.NHL}/roster/{c}/current' for c in sources.CLUBS}
_LINES = {f'https://www.dailyfaceoff.com/teams/{s}/line-combinations' for s in sources.SLUGS.values()}
_PROSPECT_CLUBS = {prospect_rights.CLUB.format(club=c) for c in sources.CLUBS}
_STATS_NOW = {f'{sources.NHL}/club-stats/{c}/now' for c in sources.CLUBS}
_SCHEDULE = {f'{sources.NHL}/club-schedule-season/{c}/now' for c in sources.CLUBS}


def _page_kind(url, tag):
    """(kind, part) for a URL and tag the app itself asks for, or None."""
    if not _text(url) or not _text(tag):
        return None
    if url in _ROSTERS:
        return ('roster', 'nhl') if tag == '' else None
    if url in _STATS_NOW:
        return ('stats', 'stats') if tag == '' else None
    if re.fullmatch(_NHL + r'/club-stats/[A-Z]{3}/\d{8}/2', url):
        club = url.split('/club-stats/')[1].split('/')[0]
        return ('stats_past', 'seasons') if club in sources.CLUBS and tag == '' else None
    if re.fullmatch(_NHL + r'/edge/skater-comparison/\d+/\d{8}/2', url):
        return ('edge', 'edge') if tag == '' else None
    if url in _SCHEDULE:
        return ('schedule', 'letters') if tag == '' else None
    if re.fullmatch(r'https://www\.nhl\.com/scores/htmlreports/\d{8}/RO\d+\.HTM', url):
        return ('report', 'letters') if tag == '' else None
    if url in _LINES:
        return ('lines', 'lines') if tag == '' else None
    if url == sources.AHL + '&view=bootstrap':
        if tag == 'ahl_clubs':
            return ('ahl_clubs', 'ahl')
        if tag == 'ahl_stats':
            return ('ahl_bootstrap', 'ahl_stats')
        return None
    if re.fullmatch(_AHL + r'&view=roster&season_id=\d+&team_id=\d+', url):
        return ('ahl_roster', 'ahl') if tag == '' else None
    if re.fullmatch(_AHL + r'&view=players&season=\d+&season_id=\d+&limit=5000&position=skaters', url):
        return ('ahl_skaters', 'ahl_stats') if tag == '' else None
    if re.fullmatch(_AHL + r'&view=players&season=\d+&season_id=\d+&limit=5000&position=goalies&qualified=all', url):
        return ('ahl_goalies', 'ahl_stats') if tag == '' else None
    if re.fullmatch(r'https://moneypuck\.com/moneypuck/playerData/seasonSummary/\d{4}/regular/skaters\.csv', url):
        return ('mp_skaters', 'moneypuck') if tag == '' else None
    if re.fullmatch(r'https://moneypuck\.com/moneypuck/playerData/seasonSummary/\d{4}/regular/goalies\.csv', url):
        return ('mp_goalies', 'moneypuck') if tag == '' else None
    if url == prospect_rights.SEARCH:
        return ('holders', 'prospects') if tag in ('', 'ids') else None
    if url in _PROSPECT_CLUBS:
        return ('prospect_club', 'prospects') if tag == '' else None
    if re.fullmatch(re.escape(sources.NHL + '/draft/picks/') + r'\d{4}/all', url):
        return ('picks', 'prospects') if tag == '' else None
    if re.fullmatch(re.escape(sources.NHL + '/player/') + r'\d+/landing', url):
        return ('player', 'prospects') if tag == '' else None
    return None


def _roster_body(body):
    if not isinstance(body, list) or len(body) < 15:
        return False
    for p in body:
        if not isinstance(p, dict):
            return False
        if not (_int(p.get('nhl')) and p['nhl'] > 0):
            return False
        if not all(_text(p.get(k)) for k in ('first', 'last', 'birth', 'hand', 'country', 'birthplace')) or \
                not p['first'] or not p['last'] or len(p['birth']) != 10:
            return False
        if p.get('position') not in ('C', 'L', 'R', 'D', 'G'):
            return False
        for k in ('number', 'height', 'weight'):
            if k not in p or (p[k] is not None and not _num(p[k])):
                return False
    try:
        return sources._short(body) == ''
    except (KeyError, TypeError):
        return False


def _stats_body(body):
    if not isinstance(body, dict) or not _int(body.get('season')) or not isinstance(body.get('skaters'), dict) \
            or not isinstance(body.get('goalies'), dict):
        return False
    for rows in (body['skaters'], body['goalies']):
        for pid, row in rows.items():
            if not _text(pid) or not pid.isdigit() or not isinstance(row, dict):
                return False
            for key, value in row.items():
                if not _text(key):
                    return False
                if key == 'positionCode':
                    if not _text(value):
                        return False
                elif value is not None and not _num(value):
                    return False
    return True


def _lines_body(body):
    if not isinstance(body, dict) or not _text(body.get('updated')) or not _text(body.get('source')) \
            or not isinstance(body.get('players'), list):
        return False
    good = 0
    for p in body['players']:
        if not isinstance(p, dict) or not all(_text(p.get(k)) for k in ('name', 'spot', 'unit', 'hurt')):
            return False
        if p['name'] and p['unit'] and p['unit'][:1] in 'fdg':
            good += 1
    return good >= 15


def _report_body(body):
    if not isinstance(body, list) or not body:
        return False
    for row in body:
        if not isinstance(row, list) or len(row) != 3 or not _int(row[0]) or not _text(row[1]) or row[2] not in ('C', 'A'):
            return False
    return True


def _schedule_body(body):
    return body is None or (isinstance(body, list) and len(body) == 2 and _int(body[0]) and _int(body[1]))


def _ahl_clubs_body(body):
    if not isinstance(body, dict) or not _text(body.get('season')) or not isinstance(body.get('clubs'), list) \
            or len(body['clubs']) < 20:
        return False
    return all(isinstance(c, list) and len(c) == 2 and _text(c[0]) and _text(c[1]) for c in body['clubs'])


def _ahl_roster_body(body):
    if not isinstance(body, list) or len(body) < 10:
        return False
    keys = ('first', 'last', 'birth', 'number', 'position', 'hand', 'height', 'weight', 'country', 'birthplace')
    for p in body:
        if not isinstance(p, dict) or any(k not in p for k in keys):
            return False
        if not all(_text(p[k]) for k in ('first', 'last', 'birth', 'position', 'hand', 'country', 'birthplace')):
            return False
        if any(p[k] is not None and not _int(p[k]) for k in ('number', 'height', 'weight')):
            return False
    return True


def _ahl_bootstrap_body(body):
    if not isinstance(body, dict) or not _text(body.get('current_season')) or not isinstance(body.get('seasons'), list) \
            or not body['seasons'] or not all(_int(x) and x > 0 for x in body['seasons']) \
            or not isinstance(body.get('teams'), list) or len(body['teams']) < sources.MIN_AHL_TEAMS:
        return False
    return all(isinstance(t, dict) and _text(t.get('id')) and _text(t.get('name')) and _text(t.get('code'))
               for t in body['teams'])


def _ahl_skaters_body(body):
    if not isinstance(body, dict) or not _int(body.get('season')) or not isinstance(body.get('players'), dict) \
            or len(body['players']) < sources.MIN_AHL_SKATERS:
        return False
    fields = (*sources._AHL_SKATER_FIELDS, *sources._AHL_SKATER_NUM)
    for pid, row in body['players'].items():
        if not _text(pid) or not pid.isdigit() or not isinstance(row, dict) or any(k not in row for k in fields):
            return False
        if not _int(row['player_id']) or row['player_id'] <= 0 or not _text(row['name']) or not row['name'] \
                or row['position'] not in ('C', 'LW', 'RW', 'F', 'D') or not _text(row['team_code']) or not row['team_code'] \
                or not all(_int(row[k]) for k in sources._AHL_SKATER_NUM):
            return False
    return True


def _ahl_goalies_body(body):
    if not isinstance(body, dict) or not _int(body.get('season')) or not isinstance(body.get('players'), dict) \
            or len(body['players']) < sources.MIN_AHL_GOALIES:
        return False
    ints = ('games_played', 'saves', 'shots_against', 'goals_against', 'wins', 'losses', 'ot_losses', 'shutouts')
    floats = ('save_percentage', 'goals_against_average', 'minutes_played')
    for pid, row in body['players'].items():
        if not _text(pid) or not pid.isdigit() or not isinstance(row, dict):
            return False
        if not (_int(row.get('player_id')) and row['player_id'] > 0 and _text(row.get('name')) and row['name']
                and row.get('position') == 'G' and _text(row.get('team_code')) and row['team_code']):
            return False
        if not all(_int(row.get(k)) for k in ints) or not all(_num(row.get(k)) for k in floats):
            return False
    return True


def _edge_body(body):
    if not isinstance(body, dict) or not all(k in body for k in ('speed', 'bursts', 'shot', 'avgshot', 'dzone')):
        return False
    if not all(body[k] is None or _num(body[k]) for k in ('speed', 'shot', 'avgshot', 'dzone')) or not _num(body['bursts']):
        return False
    return body['speed'] is not None or body['shot'] is not None


def _mp_body(body, kind):
    if not isinstance(body, dict) or not _int(body.get('season')) or body['season'] < 1900 \
            or not isinstance(body.get('players'), dict):
        return False
    least = sources.MIN_SKATERS if kind == 'skaters' else sources.MIN_GOALIES
    if len(body['players']) < least:
        return False
    fields = sources._MP_SKATERS if kind == 'skaters' else sources._MP_GOALIES
    for pid, row in body['players'].items():
        if not _text(pid) or not pid.isdigit() or not isinstance(row, dict):
            return False
        if not (_int(row.get('playerId')) and row['playerId'] == int(pid) and _int(row.get('season'))):
            return False
        if not all(_text(row.get(k)) and row[k] for k in ('name', 'team')):
            return False
        if any(k not in row for k in fields):
            return False
        for v in row.values():
            if not (v is None or _num(v) or _text(v)):
                return False
    return True


def _holders_body(body):
    if not isinstance(body, list) or len(body) < prospect_rights.LEAST_PLAYERS:
        return False
    clubs = set()
    for row in body:
        if not isinstance(row, list) or len(row) not in (3, 4):
            return False
        if not _text(row[0]) or not _text(row[1]) or not isinstance(row[2], bool):
            return False
        if len(row) == 4 and not _text(row[3]):
            return False
        if row[1] in NUMBERS:
            clubs.add(row[1])
    return len(clubs) >= prospect_rights.LEAST_CLUBS


def _prospect_club_body(body):
    if not isinstance(body, list):
        return False
    for p in body:
        if not isinstance(p, dict) or not (_int(p.get('nhl')) and p['nhl'] > 0):
            return False
        if not all(_text(p.get(k)) for k in ('first', 'last', 'birth', 'position', 'hand', 'country', 'birthplace')):
            return False
        if p.get('position') not in ('C', 'L', 'R', 'D', 'G'):
            return False
        if any(p.get(k) is not None and not _num(p[k]) for k in ('height_cm', 'weight_kg')):
            return False
    return True


def _picks_body(body):
    if not isinstance(body, list) or not body:
        return False
    keys = ('first', 'last', 'club', 'round', 'pick', 'overall')
    for p in body:
        if not isinstance(p, dict) or any(k not in p for k in keys):
            return False
        if not all(_text(p[k]) and p[k] for k in ('first', 'last', 'club')):
            return False
        if not all(_int(p[k]) and p[k] > 0 for k in ('round', 'pick', 'overall')):
            return False
    return True


def _player_body(body):
    if body is None:
        return True
    if not isinstance(body, dict) or not (_int(body.get('nhl')) and body['nhl'] > 0):
        return False
    if not all(_text(body.get(k)) for k in ('first', 'last', 'birth', 'position', 'hand', 'country', 'birthplace', 'club')):
        return False
    if len(body['birth']) != 10 or body.get('position') not in ('C', 'L', 'R', 'D', 'G'):
        return False
    if not isinstance(body.get('drafted'), list) or len(body['drafted']) != 2 or \
            not all(_int(x) for x in body['drafted']) or not isinstance(body.get('in_nhl'), bool):
        return False
    return all(body.get(k) is None or _num(body[k]) for k in ('height_cm', 'weight_kg'))


_BODY_CHECKS = {
    'roster': _roster_body, 'stats': _stats_body, 'stats_past': _stats_body, 'edge': _edge_body,
    'schedule': _schedule_body, 'report': _report_body, 'lines': _lines_body, 'ahl_clubs': _ahl_clubs_body,
    'ahl_bootstrap': _ahl_bootstrap_body, 'ahl_roster': _ahl_roster_body, 'ahl_skaters': _ahl_skaters_body,
    'ahl_goalies': _ahl_goalies_body, 'holders': _holders_body, 'prospect_club': _prospect_club_body,
    'picks': _picks_body, 'player': _player_body,
}


def _check_body(kind, body):
    if kind in ('mp_skaters', 'mp_goalies'):
        return _mp_body(body, 'skaters' if kind == 'mp_skaters' else 'goalies')
    fn = _BODY_CHECKS.get(kind)
    return bool(fn and fn(body))


def _record_parts(record):
    kind = _page_kind(record.get('url'), record.get('tag'))
    if kind is None:
        raise UpdateFileError('The update file holds a page Overtime does not read.')
    if not _check_body(kind[0], record.get('body')):
        raise UpdateFileError('The update file holds a page whose contents are not what Overtime reads.')
    return kind


def _check_record(rec):
    if not isinstance(rec, dict) or any(k not in rec for k in ('version', 'url', 'tag', 'at', 'check', 'body')):
        raise UpdateFileError('The update file holds a damaged page.')
    if not _int(rec['version']) or rec['version'] != sources.CACHE_VERSION:
        raise UpdateFileError('The update file was made by another version of Overtime and cannot be read here.')
    if not _num(rec['at']) or rec['at'] <= 0 or not _text(rec['check']):
        raise UpdateFileError('The update file holds a damaged page.')
    kind = _page_kind(rec['url'], rec['tag'])
    if kind is None:
        raise UpdateFileError('The update file holds a page Overtime does not read.')
    try:
        good = rec['check'] == sources._check(rec['body'])
    except (TypeError, ValueError):
        good = False
    if not good:
        raise UpdateFileError('The update file holds a page that does not match its check number.')
    if not _check_body(kind[0], rec['body']):
        raise UpdateFileError('The update file holds a page whose contents are not what Overtime reads.')
    return kind[1]


def _check_about(about):
    if not isinstance(about, dict):
        raise UpdateFileError('That file is not an Overtime roster update file.')
    fmt = about.get('format')
    if not _int(fmt):
        raise UpdateFileError('That file is not an Overtime roster update file.')
    if fmt > FORMAT:
        raise UpdateFileError('This update file was made by a newer version of Overtime, so it was not opened.')
    if fmt != FORMAT:
        raise UpdateFileError('This update file has a format this version of Overtime does not read.')
    if not _text(about.get('app')) or not about['app'].strip() or len(about['app']) > 100:
        raise UpdateFileError('That file is not an Overtime roster update file.')
    date = about.get('date')
    if not _text(date) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
        raise UpdateFileError('The update file has no valid date.')
    try:
        if datetime.date.fromisoformat(date).isoformat() != date:
            raise ValueError(date)
    except ValueError:
        raise UpdateFileError('The update file has no valid date.') from None
    parts = about.get('parts')
    if not isinstance(parts, list) or not parts or not all(_text(p) and p in PARTS for p in parts) \
            or len(set(parts)) != len(parts):
        raise UpdateFileError('The update file has an unknown part.')
    if not _int(about.get('pages')) or about['pages'] < 0:
        raise UpdateFileError('The update file is damaged.')
    return about


def _free_path(folder, name, ext):
    path, n = os.path.join(folder, name + ext), 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(folder, f'{name} ({n}){ext}')
    return path


def save(folder, pages, date):
    """Write `pages` ((url,tag)->record or list) as one .otroster in `folder`; returns its path."""
    if not folder or not os.path.isdir(folder):
        raise UpdateFileError('That folder is not there. Pick another one.')
    if not _text(date) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
        date = datetime.date.today().isoformat()
    records = list(pages.values()) if isinstance(pages, dict) else list(pages or ())
    if not records:
        raise UpdateFileError('There is nothing to save. Press Check first.')
    if len(records) > MAX_PAGES:
        raise UpdateFileError('This update is too big for one file.')
    clean = []
    parts = set()
    for rec in records:
        parts.add(_check_record(rec))
        clean.append({k: rec[k] for k in ('version', 'url', 'tag', 'at', 'check', 'body')})
    clean.sort(key=lambda r: (r['url'], r['tag']))
    payloads, total = [], 0
    for i, rec in enumerate(clean, 1):
        blob = json.dumps(rec, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if len(blob) > MAX_PAGE or total + len(blob) > MAX_TOTAL:
            raise UpdateFileError('This update is too big for one file.')
        total += len(blob)
        payloads.append((f'page-{i:06d}.json', blob))
    about = {'format': FORMAT, 'app': VERSION, 'date': date, 'parts': sorted(parts), 'pages': len(clean)}
    blob = json.dumps(about, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(blob) > ABOUT_MAX:
        raise UpdateFileError('This update is too big for one file.')
    path = _free_path(folder, f'Overtime roster {date}', EXT)
    tmp = path + '.tmp'
    try:
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('about.json', blob)
            for name, body in payloads:
                z.writestr(name, body)
        if os.path.getsize(tmp) > MAX_ZIP:
            raise UpdateFileError('This update is too big for one file.')
        durable.replace(tmp, path)
    except UpdateFileError:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    except OSError as err:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise UpdateFileError('The update file could not be saved there. Pick another folder.') from err
    return path


def open_file(path):
    """Validate and unpack an .otroster into its own app folder. Returns {about, folder, pages, parts}."""
    path = str(path or '').strip().strip('"')
    if not path.lower().endswith(EXT):
        raise UpdateFileError('That file is not an Overtime roster update file.')
    try:
        size = os.path.getsize(path)
    except OSError:
        raise UpdateFileError('That file is not there.') from None
    if size > MAX_ZIP:
        raise UpdateFileError('That file is too big for an Overtime roster update file.')
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError):
        raise UpdateFileError('That file is damaged or not an Overtime roster update file.') from None
    records, about = {}, None
    try:
        with zf:
            infos = zf.infolist()
            if len(infos) > MAX_PAGES + 1:
                raise UpdateFileError('That file is too big for an Overtime roster update file.')
            seen, page_infos, about_info, total = set(), [], None, 0
            for info in infos:
                name = info.filename
                mode = stat.S_IFMT(info.external_attr >> 16)
                if (not PLAIN_NAME.fullmatch(name) or info.orig_filename != name or '\\' in name
                        or name.lower() in seen or info.flag_bits & 1 or info.is_dir() or mode not in (0, stat.S_IFREG)):
                    raise UpdateFileError('The update file has an unexpected file name inside it.')
                seen.add(name.lower())
                if name == 'about.json':
                    if about_info is not None or info.file_size > ABOUT_MAX:
                        raise UpdateFileError('The update file is damaged.')
                    about_info = info
                elif PAGE_NAME.fullmatch(name):
                    if info.file_size > MAX_PAGE:
                        raise UpdateFileError('That update file is too big for one file.')
                    page_infos.append(info)
                else:
                    raise UpdateFileError('The update file has an unexpected file name inside it.')
                total += info.file_size
                if total > MAX_TOTAL:
                    raise UpdateFileError('That update file is too big for one file.')
            if about_info is None or not page_infos:
                raise UpdateFileError('That file is not an Overtime roster update file.')
            try:
                about = _check_about(json.loads(zf.read(about_info).decode('utf-8')))
                if about['pages'] != len(page_infos):
                    raise UpdateFileError('The update file is damaged.')
                for info in sorted(page_infos, key=lambda i: i.filename):
                    raw = zf.read(info)
                    if len(raw) > MAX_PAGE:
                        raise UpdateFileError('That update file is too big for one file.')
                    rec = json.loads(raw.decode('utf-8'))
                    _check_record(rec)
                    key = (rec['url'], rec['tag'])
                    if key in records:
                        raise UpdateFileError('The update file lists the same page twice.')
                    records[key] = rec
            except UpdateFileError:
                raise
            except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, NotImplementedError, RuntimeError,
                    ValueError, UnicodeDecodeError, KeyError, TypeError, zlib.error) as err:
                raise UpdateFileError('The update file is damaged.') from err
    except UpdateFileError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, NotImplementedError, RuntimeError, ValueError, OSError,
            zlib.error) as err:
        raise UpdateFileError('The update file is damaged.') from err
    parts = sorted({_page_kind(r['url'], r['tag'])[1] for r in records.values()})
    if set(about['parts']) != set(parts):
        raise UpdateFileError('The update file is damaged: its list of parts does not match its pages.')
    files_root = paths.app_dir('rosterupdate', 'files')
    temp, final = os.path.join(files_root, '.tmp-' + uuid.uuid4().hex), os.path.join(files_root, uuid.uuid4().hex)
    try:
        os.mkdir(temp)
        os.mkdir(os.path.join(temp, 'web'))
        for (url, tag), rec in records.items():
            with open(os.path.join(temp, 'web', _cache_name(url, tag)), 'w', encoding='utf-8') as f:
                json.dump(rec, f)
        with open(os.path.join(temp, 'about.json'), 'w', encoding='utf-8') as f:
            json.dump(about, f)
        os.rename(temp, final)
    except OSError as err:
        shutil.rmtree(temp, ignore_errors=True)
        raise UpdateFileError('The update file could not be unpacked into the app folder.') from err
    return {'about': about, 'folder': final, 'pages': records, 'parts': parts}


def drop(folder):
    """Remove an active file's unpacked folder. Never raises."""
    if folder:
        shutil.rmtree(folder, ignore_errors=True)
