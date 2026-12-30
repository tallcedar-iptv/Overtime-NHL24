"""Every test runs on made-up builds in a temp folder: no test can reach a real install, the player's settings, or the
internet."""
import os
import shutil
import socket
import tempfile

import pytest

from fake_builds import make_build
import jobwait

RUN = tempfile.mkdtemp(prefix='ot24-tests-')
# set for the whole run and never put back, so a background job that ends after its test still writes here
os.environ['OT24_APP_DIR'] = os.path.join(RUN, 'app')
os.environ['OT24_HILALS_ROOT'] = os.path.join(RUN, 'none-hilals')
os.environ['OT24_HAJDEO_ROOT'] = os.path.join(RUN, 'none-hajdeo')
os.environ['OT24_VRAM_ROOT'] = os.path.join(RUN, 'none-vram')


def pytest_unconfigure(config):
    shutil.rmtree(RUN, ignore_errors=True)


@pytest.fixture(autouse=True)
def own_app_folder(tmp_path, monkeypatch):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app'))


@pytest.fixture(autouse=True)
def no_overlay_programs(monkeypatch, request):
    """A recorder or overlay open on this PC must not put its question in front of a test's Play."""
    if request.module.__name__ != 'test_render_res':
        from overtime_roster.app import pcinfo
        monkeypatch.setattr(pcinfo, 'OVERLAYS', {})


@pytest.fixture(autouse=True)
def record_job_threads(monkeypatch):
    """Every thread jobs.run starts is recorded, so a test's settle() waits for done() as well, not only for `busy`."""
    from overtime_roster.app import jobs
    real = jobs.run
    monkeypatch.setattr(jobs, 'run', lambda *a, **k: jobwait.record(real(*a, **k)))


@pytest.fixture(autouse=True)
def isolated_utah_assets(monkeypatch, tmp_path):
    """Tests do not copy the real 34 MB bundled Utah textures unless they test them."""
    from overtime_roster.app import utah_bundle
    empty = tmp_path / 'no-bundled-utah'
    empty.mkdir(exist_ok=True)
    monkeypatch.setattr(utah_bundle, 'DIR', str(empty))
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', '')


@pytest.fixture(autouse=True)
def isolated_oodle(monkeypatch, tmp_path):
    """Tests never discover or load the real machine's Oodle DLL by accident."""
    from overtime_roster.app import suite_oodle
    monkeypatch.setattr(suite_oodle, '_default_dirs', lambda: [str(tmp_path / 'no-oodle')])
    monkeypatch.delenv('OT24_OODLE_PATH', raising=False)
    monkeypatch.delenv('OT24_OODLE_DLL', raising=False)
    suite_oodle.reset()
    yield
    suite_oodle.reset()


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    """Only this PC can be reached; anything else fails the test that tried."""
    real = socket.socket.connect

    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ('127.0.0.1', 'localhost', '::1'):
            raise AssertionError(f'a test tried to reach {address}')
        return real(self, address)
    monkeypatch.setattr(socket.socket, 'connect', connect)


@pytest.fixture
def two_builds(tmp_path, monkeypatch):
    """(hilals root, HajDEO root) of made-up installs, and the app pointed at them."""
    hilals = make_build(tmp_path / 'NHL24-PC-v1.0.2', 'hilals')
    tex = hilals / 'user' / 'texture_override'
    tex.mkdir(exist_ok=True)
    (tex / 'placeholder.dds').write_bytes(b'dds')     # so the automatic Utah update does not fetch textures in tests
    hajdeo = make_build(tmp_path / 'NHL24-PC-v0.9.5', 'hajdeo')
    monkeypatch.setenv('OT24_HILALS_ROOT', str(hilals))
    monkeypatch.setenv('OT24_HAJDEO_ROOT', str(hajdeo))
    return hilals, hajdeo
