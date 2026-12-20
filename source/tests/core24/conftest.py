"""Tests of nhl24_core. The ones that need a real roster run on every RosterCustomN beside OT24_TEST_SAVES (a folder with
copies of save slots, as tests/test_real_save.py has it; its sibling folders count too) and are skipped without it: no
save is in the repository. They only ever write to copies in a temp folder."""
import glob
import os
import shutil

import pytest

import nhl24_core as core
from nhl24_core import slots, sources

SAVES = os.environ.get('OT24_TEST_SAVES', '')


def _found():
    """Every NHL 24 slot; the oldest layouts first. The same bytes under two names are tested once where it is slow."""
    if not SAVES:
        return []
    here = {os.path.normcase(os.path.abspath(p)): p for top in (SAVES, os.path.join(SAVES, os.pardir, '*'))
            for p in glob.glob(os.path.join(top, 'RosterCustom*')) if os.path.isfile(os.path.join(p, 'DATA'))}
    return [os.path.abspath(p) for _k, p in sorted(here.items())]


ALL = _found()
_seen = {}
for _p in ALL:
    with open(os.path.join(_p, 'DATA'), 'rb') as _f:
        _seen.setdefault(hash(_f.read()), _p)
DIFFERENT = sorted(_seen.values())


def name_of(path):
    return '-'.join(path.replace('\\', '/').split('/')[-2:]) if path else 'no-save'


def pytest_generate_tests(metafunc):
    for fixture, paths in (('every_slot', ALL), ('real_slot', DIFFERENT)):
        if fixture in metafunc.fixturenames:
            marks = () if paths else pytest.mark.skip(reason='OT24_TEST_SAVES is not set')
            metafunc.parametrize(fixture, paths or [pytest.param('', marks=marks)], ids=name_of, indirect=False)


@pytest.fixture(autouse=True)
def not_playing(monkeypatch, tmp_path):
    """The game is not running, whatever this PC is doing, and the cache is the test's own."""
    monkeypatch.setattr(slots, 'process_names', lambda: ['explorer.exe'])
    core.use_cache_dir(str(tmp_path / 'cache'))

    def no_web(url):
        raise AssertionError(f'a test asked for {url}')
    monkeypatch.setattr(sources, '_get', no_web)
    yield
    core.use_cache_dir(None)


@pytest.fixture
def savedata(tmp_path):
    folder = tmp_path / 'savedata' / 'CUSA37933'
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def backups(tmp_path):
    return str(tmp_path / 'backups')


@pytest.fixture
def roster(real_slot, savedata):
    """An open copy of each different real slot, as RosterCustom3's neighbours would have it."""
    slot = os.path.basename(real_slot)
    shutil.copytree(real_slot, savedata / slot)
    return core.open_slot(str(savedata), slot)
