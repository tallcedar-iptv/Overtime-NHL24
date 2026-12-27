"""Controller batteries: what each report means, and that an unreadable controller is no error."""
import pytest

from overtime_roster.app import padbattery as P


def report(first, at, value, size=78):
    r = bytearray(size)
    r[0], r[at] = first, value
    return bytes(r)


@pytest.mark.parametrize('value,want', [(0x00, (5, P.BATTERY)), (0x08, (85, P.BATTERY)), (0x0a, (100, P.BATTERY)),
                                        (0x13, (35, P.CHARGING)), (0x1a, (100, P.CHARGING)), (0x1b, (100, P.FULL)),
                                        (0x1f, (None, P.UNKNOWN))])
@pytest.mark.parametrize('first,at,size', [(0x01, 30, 64), (0x11, 32, 78)])
def test_dualshock(value, want, first, at, size):
    assert P.parse(0x09cc, report(first, at, value, size), wireless=first != 1) == want


@pytest.mark.parametrize('value,want', [(0x03, (35, P.BATTERY)), (0x13, (35, P.CHARGING)), (0x2a, (100, P.FULL)),
                                        (0xa3, (None, P.PLUGGED)), (0xf0, (None, P.UNKNOWN))])
@pytest.mark.parametrize('first,at,size', [(0x01, 53, 64), (0x31, 54, 78)])
def test_dualsense(value, want, first, at, size):
    assert P.parse(0x0ce6, report(first, at, value, size), wireless=first != 1) == want


def test_a_report_with_buttons_only_is_not_a_level():
    assert P.parse(0x09cc, bytes([1]) + bytes(9)) is None and P.parse(0x0ce6, bytes([1]) + bytes(9)) is None
    assert P.parse(0x09cc, b'') is None and P.parse(0x1234, report(1, 30, 5)) is None


def test_xbox():
    assert P.xbox(0, 0) is None and P.xbox(1, 3) == (None, P.PLUGGED) and P.xbox(2, 1) == (35, P.BATTERY)
    assert P.xbox(0xff, 0) == (None, P.UNKNOWN)


def test_ids_by_cable_and_bluetooth():
    assert P.ids(r'\\?\hid#vid_054c&pid_0ce6&mi_03#8&1') == (0x054c, 0x0ce6)
    assert P.ids(r'\\?\hid#{00001124-0000-1000-8000-00805f9b34fb}_vid&0002054c_pid&09cc#8&2') == (0x054c, 0x09cc)
    assert P.ids(r'\\?\hid#converteddevice&col03#5') is None


@pytest.mark.skipif(P.sys.platform != 'win32', reason='Windows only')
def test_a_controller_that_does_not_answer_is_still_listed(monkeypatch):
    path = r'\\?\hid#{00001124-0000-1000-8000-00805f9b34fb}_vid&0002054c_pid&09cc#none'
    monkeypatch.setattr(P, '_hid_paths', lambda: [path])
    monkeypatch.setattr(P, '_xinput', lambda: [])
    assert P.look() == [{'name': 'DualShock 4', 'wireless': True, 'percent': None, 'state': P.ASLEEP}]


@pytest.mark.parametrize('pid,size', [(0x09cc, 547), (0x09cc, 78), (0x0ce6, 78), (0x0ce6, 547)])
def test_the_short_bluetooth_report_padded_with_zeros_is_no_empty_battery(pid, size):
    assert P.parse(pid, bytes([1]) + bytes(size - 1), wireless=True) is None


def test_the_usb_adapter_with_no_controller_on_it():
    r = bytearray(report(1, 30, 0, 64))
    r[31] = 4
    assert P.parse(P.ADAPTER, bytes(r)) == P.NOBODY and P.parse(0x09cc, bytes(r)) == (5, P.BATTERY)


def test_a_second_look_meanwhile_gets_the_last_answer(monkeypatch):
    monkeypatch.setattr(P.sys, 'platform', 'win32')
    monkeypatch.setattr(P, '_last', ['before'])
    with P._one:
        assert P.look() == ['before']
