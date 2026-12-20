"""Made-up installs of the two builds, for tests and development."""
import pathlib


def make_build(root, kind, saves=0, game=True):
    """A made-up install: nhl24.exe is a few bytes, so its version comes from the folder's name."""
    root = pathlib.Path(root)
    savedata = root / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    savedata.mkdir(parents=True)
    (root / 'nhl24.exe').write_bytes(b'MZ')
    if kind == 'hilals':
        (root / 'bbport_dlss.dll').write_bytes(b'MZ')
    if game:
        (root / 'game').mkdir()
        (root / 'game' / 'eboot.bin').write_bytes(b'x')
    for n in range(saves):
        (savedata / f'RosterCustom{n}').mkdir()
        (savedata / f'RosterCustom{n}' / 'DATA').write_bytes(b'not a roster')
    return root
