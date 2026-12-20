"""Growth, what is a problem, and the line in plain words."""
import os
import time

import pytest

from overtime_roster.perf import sampler
from overtime_roster.perf.sampler import GB, Growth, MB, rate

FINE = dict(fps=60.0, low1=55.0, gpu=45.0, gpu_temp=65.0, vram_used=5 * GB, vram_total=8 * GB, ram_used=10 * GB,
            ram_total=16 * GB, cpu=30.0, paging=10.0, lately={'shared': 0})


def rated(**kw):
    return rate({**FINE, **kw})


def test_nothing_wrong():
    assert rated() == ({}, '')


def test_nothing_known():
    assert rate({}) == ({}, '')


def test_levels():
    assert rated(vram_used=7.3 * GB)[0] == {'vram': 1}
    assert rated(ram_used=15.5 * GB)[0] == {'ram': 2}
    assert rated(fps=50.0)[0] == {'fps': 1} and rated(fps=40.0)[0] == {'fps': 2}
    assert rate({**FINE, 'fps': 110.0}, 120)[0] == {'low1': 2}                       # judged against the chosen FPS
    assert rated(gpu_hot=True)[0] == {'gpu_temp': 2}


def test_spill_needs_a_full_card_and_growth():
    assert 'spill' not in rated(lately={'shared': 2 * GB})[0]                       # loading, with room on the card
    assert 'spill' not in rated(vram_used=7.8 * GB, lately={'shared': 20 * MB})[0]
    levels, hint = rated(vram_used=7.8 * GB, lately={'shared': 400 * MB})
    assert levels['spill'] == 1 and 'spilling into RAM' in hint
    assert rated(vram_used=7.8 * GB, lately={'shared': 1.2 * GB})[0]['spill'] == 2
    assert 'spill' not in rated(vram_used=7.8 * GB, lately={})[0]


def reading(ram, vram=1, shared=0):
    return dict(ram_used=ram, vram_used=vram, game_shared=shared, game_private=None)


def test_growth():
    g = Growth()
    assert g.add(0, reading(100))['lately'] == {}
    g.add(30, reading(150))
    got = g.add(60, reading(180))
    assert got['since_start']['ram'] == 80 and got['lately']['ram'] == 80 and got['since_start']['private'] is None
    for t in range(61, 4000):
        got = g.add(t, reading(180 + t))
    assert got['since_start']['ram'] == 180 + 3999 - 100
    assert 590 <= got['lately_s'] <= 615 and got['lately']['ram'] == got['lately_s']
    assert len(g.looks) < 65


def test_another_card_starts_its_growth_again():
    g = Growth()
    g.add(0, reading(100, vram=500))
    got = g.add(70, dict(reading(110, vram=9000), moved=True))
    assert got['since_start'] == {'ram': 10, 'vram': 0, 'shared': 0, 'private': None} and got['lately'] == {}


def test_a_real_process(user_dir):
    s = sampler.Sampler(os.getpid(), str(user_dir))
    try:
        # Windows counts a process' time in ticks of 15.6 ms: work until several have been counted, however fast the PC is
        begun, end = time.process_time(), time.monotonic() + 20
        while time.process_time() - begun < .1 and time.monotonic() < end:
            sum(i * i for i in range(10_000))
        got = s.sample()
        assert got['fps'] is None and got['fps_why']
        assert 0 <= got['cpu'] <= 100 and got['cpu_game'] > 0
        assert 0 < got['game_ws'] and 0 < got['game_private'] and 0 < got['ram_used'] < got['ram_total']
        assert got['session'] > 0 and got['since_start']['ram'] is not None
    finally:
        s.close()


def test_a_process_that_is_not_there(user_dir):
    with pytest.raises(OSError):
        sampler.Sampler(0xFFFFFFF0, str(user_dir))
