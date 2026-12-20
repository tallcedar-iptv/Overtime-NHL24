"""Which card, where its figures come from, and PCs without an NVIDIA driver."""
import os

import pytest

from overtime_roster.perf import gpu, sampler, winperf

RTX = gpu.Adapter('RTX', gpu.NVIDIA, 0x2D98, 8 << 30, '0x00000000_0x00017BFD')
ARC = gpu.Adapter('Arc', 0x8086, 0x7D51, 128 << 20, '0x00000000_0x0001772A')
RADEON = gpu.Adapter('Radeon', 0x1002, 0x7480, 8 << 30, '0x00000000_0x0000AAAA')


class FakeNvml:
    def card(self, device):
        return device

    def read(self, card):
        return dict(load=40.0, temp=60.0, used=5 << 30, total=8 << 30, clock=2000.0, hot=False)

    def close(self):
        pass


def counter(card, mb, pid=7):
    return {f'pid_{pid}_luid_{card.luid}_phys_0': float(mb << 20)}


def no_nvml(monkeypatch):
    monkeypatch.setattr(gpu, 'nvml_path', lambda: None)


def test_no_driver_and_no_card(monkeypatch):
    no_nvml(monkeypatch)
    g = gpu.Gpu(cards=[])
    got = g.read({})
    assert g.why == 'nvml.dll is not on this PC'
    assert all(got[k] is None for k in ('gpu', 'gpu_temp', 'vram_used', 'vram_total', 'game_vram', 'game_shared', 'gpu_hot'))


def test_a_driver_file_that_is_not_one(monkeypatch, tmp_path):
    fake = tmp_path / 'nvml.dll'
    fake.write_bytes(b'not a library')
    monkeypatch.setattr(gpu, 'nvml_path', lambda: str(fake))
    assert gpu.Gpu(cards=[RTX]).nvml is None


def test_another_card_uses_windows_counters(monkeypatch):
    no_nvml(monkeypatch)
    g = gpu.Gpu(cards=[ARC, RADEON])
    assert g.card is RADEON and 'engines' in g.paths(7)
    eng = f'luid_{RADEON.luid}_phys_0_eng_'
    got = g.read({'engines': {f'pid_7_{eng}0_engtype_3D': 50.0, f'pid_9_{eng}0_engtype_3D': 20.0,
                              f'pid_7_{eng}1_engtype_Copy': 30.0, f'pid_7_luid_{ARC.luid}_phys_0_eng_0_engtype_3D': 99.0},
                  'card_vram': {f'luid_{RADEON.luid}_phys_0': 3.0 * (1 << 30)},
                  'game_vram': counter(RADEON, 2048), 'game_shared': counter(RADEON, 300)})
    assert got['gpu'] == 70 and got['gpu_temp'] is None
    assert (got['vram_used'], got['vram_total']) == (3 << 30, 8 << 30)
    assert (got['game_vram'], got['game_shared']) == (2 << 30, 300 << 20)


def test_the_screens_copy_on_the_built_in_chip_does_not_count():
    g = gpu.Gpu(FakeNvml(), [ARC, RTX])
    got = g.read({'game_vram': counter(RTX, 5000), 'game_shared': {**counter(RTX, 400), **counter(ARC, 150)}})
    assert got['gpu_name'] == 'RTX' and got['game_shared'] == 400 << 20 and not got['moved']
    assert 'engines' not in g.paths(7)


def test_a_game_on_the_built_in_chip_is_told():
    g = gpu.Gpu(FakeNvml(), [ARC, RTX])
    got = g.read({'game_vram': counter(RTX, 0), 'game_shared': counter(ARC, 3000)})
    assert got['moved'] and got['gpu_built_in'] and got['vram_total'] is None and 'engines' in g.paths(7)
    assert not g.read({'game_shared': counter(ARC, 3000)})['moved']
    assert 'built-in' in sampler.rate(got)[1]


def test_real_counters_do_not_fail():
    c = winperf.Counters({**gpu.Gpu(cards=[]).paths(os.getpid()), 'nonsense': '\\No Such Thing(*)\\Nothing',
                          'paging': '\\Memory\\Pages Input/sec'})
    got = c.read()
    assert 'nonsense' not in got and set(got['paging'].values())
    c.close()


def test_the_real_driver_if_there_is_one():
    try:
        n = gpu.Nvml()
    except OSError:
        pytest.skip('no NVIDIA driver')
    got = n.read(n.card())
    assert 0 <= got['load'] <= 100 and 0 < got['temp'] < 120 and 0 <= got['used'] <= got['total']
    assert n.read(None)['load'] is None
    n.close()
