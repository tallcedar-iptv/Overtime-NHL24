"""Static checks on docs/UI-INVENTORY.md: coverage, verdicts, counts, ten tasks and calls index."""
import pathlib
import re

from overtime_roster.app import registry

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOC = ROOT / 'docs' / 'UI-INVENTORY.md'
WEB_JS = ROOT / 'overtime_roster' / 'web' / 'js'

KINDS = {'text', 'field', 'button', 'switch', 'warning', 'list'}
VERDICTS = {'keep', 'more', 'auto', 'quiet', 'drop'}
# Names built inside the page modules instead of written as one literal call('...').
DYNAMIC_CALLS = {
    'sheets_export', 'sheets_import', 'sheets_import_path',
    'suite_jerseys_export', 'suite_jerseys_replace', 'suite_jerseys_restore',
    'suite_team_export', 'suite_team_replace',
    'suite_tuner_load', 'suite_tuner_save',
}
PAGES = [
    'Shell', 'Page: Setup', 'Page: Patch', 'Page: Roster', 'Page: Roster - Franchise view',
    'Page: Lines', 'Page: Strategy', 'Page: Mods',
    'Page: Suite - Game', 'Page: Suite - Settings', 'Page: Suite - Textures',
    'Page: Suite - Jerseys', 'Page: Suite - Center Ice', 'Page: Suite - Scorebug',
    'Page: Suite - Teams & DB', 'Page: Suite - Tuner', 'Page: Suite - Mods & restore',
    'Page: Suite - Package',
]
COUNT_PAGES = [
    'Setup', 'Patch', 'Roster', 'Roster - Franchise view', 'Lines', 'Strategy', 'Mods',
    'Suite - Game', 'Suite - Settings', 'Suite - Textures', 'Suite - Jerseys',
    'Suite - Center Ice', 'Suite - Scorebug', 'Suite - Teams & DB', 'Suite - Tuner',
    'Suite - Mods & restore', 'Suite - Package',
]
TASKS = [
    'play', 'update the roster', 'add prospects', 'change a player', 'lines',
    'install a package', 'change a jersey or logo', 'scorebug', 'tune', 'update the app',
]


def _doc():
    return DOC.read_text(encoding='utf-8')


def _sections(md):
    out, cur = {}, None
    for line in md.splitlines():
        if line.startswith('## '):
            cur = line[3:].strip()
            assert cur not in out, f'duplicate heading: {cur}'
            out[cur] = []
        elif cur is not None:
            out[cur].append(line)
    return out


def _rows(lines, width):
    rows = []
    for line in lines:
        if not line.startswith('|') or line.startswith('|---'):
            continue
        cells = [c.strip() for c in line.strip()[1:-1].split('|')]
        if len(cells) != width:
            raise AssertionError(f'table row has {len(cells)} cells, not {width}: {line}')
        rows.append(cells)
    return rows


def _code(text):
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    return '\n'.join(line for line in text.splitlines() if not line.strip().startswith('//'))


def _js_calls():
    used = set()
    for path in sorted(WEB_JS.rglob('*.js')):
        text = _code(path.read_text(encoding='utf-8'))
        used |= set(re.findall(r"\bcall\(\s*['\"]([a-z][a-z0-9_]*)['\"]", text))
    used |= DYNAMIC_CALLS
    return used


def _split_calls(cell):
    if cell == '—':
        return []
    names = [part.strip() for part in cell.split(',')]
    for name in names:
        assert re.fullmatch(r'[a-z][a-z0-9_]*', name), f'bad Call cell: {cell!r}'
    return names


def _page_tables(md):
    secs = _sections(md)
    for page in PAGES:
        assert page in secs, f'missing table section: {page}'
    tables = {}
    for heading, lines in secs.items():
        if heading != 'Shell' and not heading.startswith(('Page: ', 'Window: ')):
            continue
        rows = _rows(lines, 7)
        assert rows and rows[0] == ['Item', 'Kind', 'Text / what it shows', 'Call', 'Verdict',
                                    'Now (0.2.0)', 'Presses (0.1.42 → 0.2.0)'], heading
        assert len(rows) > 1, f'{heading} has no rows'
        tables[heading] = rows[1:]
    return tables


def test_page_tables_verdicts_and_rows():
    tables = _page_tables(_doc())
    registered = set(registry.calls())
    page_calls = set()
    places = {}
    for heading, rows in tables.items():
        for item, kind, text, call, verdict, now, presses in rows:
            assert item, f'{heading}: empty item'
            assert text, f'{heading}: empty text row for {item}'
            assert kind in KINDS, f'{heading}: bad kind {kind!r} on {item}'
            assert verdict in VERDICTS, f'{heading}: bad verdict {verdict!r} on {item}'
            if verdict == 'drop':
                assert kind == 'text', f'{heading}: drop is only for text, not {kind} ({item})'
            if verdict in ('keep', 'more'):
                assert now and now != '—', f'{heading}: no 0.2.0 place for {item}'
                places[(heading, item)] = now
                if presses == 'new':
                    assert now.lower().startswith('new') or ' new ' in now.lower(), f'{heading}: new row without New place: {item}'
                else:
                    m = re.fullmatch(r'(\d+)\s*→\s*(\d+)', presses)
                    assert m, f'{heading}: bad press count {presses!r} on {item}'
                    before, after = int(m.group(1)), int(m.group(2))
                    assert after <= before + 1, f'{heading}: {item} takes {after} presses, more than one over {before}'
            else:
                assert now == '—' and presses == '—', f'{heading}: {verdict} row should have — place/presses ({item})'
            for name in _split_calls(call):
                assert name in registered, f'{heading}: unknown call {name} on {item}'
                page_calls.add(name)
    for heading, item, word in [
        ('Shell', 'Logs header button', 'Tools'),
        ('Shell', 'About header button', 'Tools'),
        ('Page: Setup', 'Restore stock Utah files button', 'Tools'),
        ('Page: Setup', 'Colours button', 'Tools'),
        ('Page: Setup', 'Output size control', 'Picture'),
        ('Page: Patch', 'Save this update as a file button', 'Tools'),
        ('Page: Patch', 'Check prospects button', 'card 4'),
        ('Page: Roster', 'Button "Check roster..."', 'Tools'),
        ('Page: Roster - Franchise view', 'Button "Export CSV..." (only when a save is loaded)', 'Tools'),
        ('Page: Lines', 'Page switcher (when s.shown)', 'R2'),
        ('Page: Lines', 'Take back my lines button (footer)', 'Tools'),
        ('Page: Strategy', 'Show hidden values checkbox (footer, when s.hidden_count > 0)', 'Tools'),
    ]:
        assert word in places[(heading, item)], f'{heading}: {item} should now be in {word}, got {places[(heading, item)]}'
    used = _js_calls()
    assert used <= set(registered), f'page calls not registered: {sorted(used - set(registered))}'
    missing = sorted(used - page_calls)
    assert not missing, f'page calls missing from tables: {missing}'


def test_calls_by_name_index_matches_registry():
    md = _doc()
    secs = _sections(md)
    assert 'Calls by name' in secs
    rows = _rows(secs['Calls by name'], 3)
    assert rows[0] == ['Call', 'Part', 'Where it is used']
    index = {}
    for call, part, where in rows[1:]:
        assert call not in index, f'call repeated in index: {call}'
        index[call] = (part, where)
    reg = registry.calls()
    assert set(index) == set(reg), f'index differs from registry: missing {sorted(set(reg) - set(index))}, extra {sorted(set(index) - set(reg))}'
    for name, (part, method) in reg.items():
        assert index[name][0] == part, f'{name}: part {index[name][0]} is not {part}'
    no_page = set(reg) - _js_calls()
    assert no_page == {'rosters_refresh', 'prospectupdate_save_file', 'prospectupdate_use_file',
                       # the Patch page runs one engine (patchall), so the single parts' own buttons are gone
                       'ages_apply', 'prospectupdate_apply', 'rosterupdate_apply', 'rosterupdate_check',
                       'rosterupdate_mode', 'rosterupdate_run'}
    for name in no_page:
        assert 'no page caller' in index[name][1], f'{name} is not marked no page caller'
    for name, (part, where) in index.items():
        if name not in no_page:
            assert 'no page caller' not in where, f'{name} is called by a page but marked no page caller'


def test_counts_have_numeric_row_for_every_page():
    secs = _sections(_doc())
    assert 'Counts' in secs
    rows = _rows(secs['Counts'], 4)
    assert rows[0] == ['Page', 'Buttons', 'Words', 'Warnings']
    got = {}
    for page, buttons, words, warnings in rows[1:]:
        assert page not in got, f'duplicate count row: {page}'
        for value in (buttons, words, warnings):
            assert re.fullmatch(r'\d+', value), f'{page}: count is not a number: {value!r}'
        got[page] = (int(buttons), int(words), int(warnings))
    assert set(got) == set(COUNT_PAGES), f'count pages differ: {sorted(set(got) ^ set(COUNT_PAGES))}'
    for page in ('Setup', 'Patch', 'Roster', 'Lines', 'Strategy', 'Suite - Game', 'Suite - Settings'):
        assert sum(got[page]) > 0, f'{page}: empty count row'


def test_ten_tasks_have_presses_and_paths():
    secs = _sections(_doc())
    assert 'Ten things players do most' in secs
    rows = _rows(secs['Ten things players do most'], 3)
    assert rows[0][0] == 'Task' and rows[0][1] == 'Presses'
    got = {}
    for task, presses, path in rows[1:]:
        key = task.lower()
        assert key not in got, f'duplicate task: {task}'
        assert re.fullmatch(r'\d+', presses), f'{task}: press count is not a number: {presses!r}'
        assert int(presses) >= 1, f'{task}: press count must be at least 1'
        assert path and len(path) > 10, f'{task}: missing path'
        got[key] = (int(presses), path)
    assert set(got) == set(TASKS), f'task list differs: {sorted(set(got) ^ set(TASKS))}'
