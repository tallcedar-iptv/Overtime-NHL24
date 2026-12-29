"""gpuinfo: the graphics card's RTX generation from its name, and whether it runs DLSS."""
from overtime_roster.app import gpuinfo


def test_rtx_generation_from_the_name():
    assert gpuinfo.rtx_generation('NVIDIA GeForce RTX 5080') == 50
    assert gpuinfo.rtx_generation('NVIDIA GeForce RTX 4070 Laptop GPU') == 40
    assert gpuinfo.rtx_generation('NVIDIA GeForce RTX 3060 Ti') == 30
    assert gpuinfo.rtx_generation('NVIDIA GeForce RTX 2060 SUPER') == 20
    assert gpuinfo.rtx_generation('NVIDIA RTX A4000') == 20     # workstation names: the oldest that runs DLSS
    assert gpuinfo.rtx_generation('NVIDIA GeForce GTX 1080 Ti') == 0
    assert gpuinfo.rtx_generation('AMD Radeon RX 7900 XTX') == 0
    assert gpuinfo.rtx_generation('Intel(R) Arc(TM) A770 Graphics') == 0
    assert gpuinfo.rtx_generation('') == 0


def test_dlss_needs_an_rtx_card():
    assert gpuinfo.info(['NVIDIA GeForce RTX 4090']) == {'name': 'NVIDIA GeForce RTX 4090', 'rtx': 40, 'dlss': True}
    assert gpuinfo.info(['AMD Radeon RX 6800']) == {'name': 'AMD Radeon RX 6800', 'rtx': 0, 'dlss': False}
    assert gpuinfo.info(['Intel(R) UHD Graphics', 'NVIDIA GeForce RTX 2060'])['rtx'] == 20
    assert gpuinfo.info([]) == {'name': '', 'rtx': 0, 'dlss': False}


def test_frame_gen_needs_an_rtx_40_or_50():
    assert gpuinfo.can_frame_gen({'name': 'NVIDIA GeForce RTX 5080', 'rtx': 50, 'dlss': True})
    assert gpuinfo.can_frame_gen({'name': 'NVIDIA GeForce RTX 4070 Laptop GPU', 'rtx': 40, 'dlss': True})
    assert not gpuinfo.can_frame_gen({'name': 'NVIDIA GeForce RTX 3060 Ti', 'rtx': 30, 'dlss': True})
    assert not gpuinfo.can_frame_gen({'name': 'NVIDIA GeForce RTX 2060', 'rtx': 20, 'dlss': True})
    assert not gpuinfo.can_frame_gen({'name': 'AMD Radeon RX 7900 XTX', 'rtx': 0, 'dlss': False})
    assert not gpuinfo.can_frame_gen({})
