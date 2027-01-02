"""The size NHL 24 draws at (Render resolution) and "Settings for a weaker PC", both for the Tallcedar-native build from 1.1.7.

The size is kept in Overtime's own settings (setup.render_res) and handed to the emulator at the start as NHLPORT_RENDER_RES.
The emulator changes it in memory: no game file is ever written. What the weaker-PC button changed is kept in
setup.weaker.<build>, so one press takes it back.
"""
from . import configfile, emusettings

VARIABLE = 'NHLPORT_RENDER_RES'
NORMAL = '1920x1080'            # what the game draws at by itself: nothing is handed over
LOW = '1280x720'                # 0.1.43 offered it and its weaker-PC button set it; read as Automatic now
SIZES = ((NORMAL, '1080p'), ('2560x1440', '1440p'), ('3840x2160', '4K'))
AUTO = 'auto'                   # the game's own size on every card
NEEDS_GB = {'2560x1440': 10, '3840x2160': 12}      # offered from this much graphics memory: 1080p alone took 6.4 GB in a game


def available(build):
    return build is not None and 'render' in emusettings.needs(build)


def picked(prefs):
    value = (prefs.get('setup') or {}).get('render_res', AUTO)
    return value if value in dict(SIZES) else AUTO


def size(prefs):
    value = picked(prefs)
    return NORMAL if value == AUTO else value


def env(build, prefs):
    """{variable: text, or None to take it out} for the start of this build."""
    if not available(build):
        return {}
    value = size(prefs)
    return {VARIABLE: None if value == NORMAL else value}


def view(build, prefs, gb):
    if not available(build):
        return None
    now, labels = picked(prefs), dict(SIZES)
    options = [{'value': AUTO, 'label': 'Automatic', 'title': f'{labels[NORMAL]} on this PC'}]
    options += [{'value': v, 'label': label, 'title': 'Experimental' if v in NEEDS_GB else ''} for v, label in SIZES
                if v == now or not gb or gb >= NEEDS_GB.get(v, 0)]
    drawn = size(prefs)
    note = 'Experimental: not seen in the game yet.' if drawn != NORMAL else ''
    if now == AUTO:
        note = f'{labels[drawn]}, the size the game draws at by itself.'
    return {'value': now, 'options': options, 'drawn': drawn.replace('x', ' x '), 'note': note.strip(),
            'weaker': build.id in weaker_all(prefs)}


# --- Settings for a weaker PC ----------------------------------------------------------------------------------------
def weaker_all(prefs):
    kept = (prefs.get('setup') or {}).get('weaker')
    return kept if isinstance(kept, dict) else {}


def weaker_plan(build):
    """(what will change, in sentences; {'section.key': value to set}, {'section.key': value now} to keep for later). The
    size the game draws at is never part of it."""
    cfg = emusettings.read(build)
    lines, changes, before = [], {}, {}
    if emusettings.get(cfg, 'General', 'neo_mode', False):
        lines.append('PS4 Pro mode: on to off')
        changes['General.neo_mode'], before['General.neo_mode'] = False, True
    limit = emusettings.get(cfg, 'GPU', 'vblank_frequency', 60)
    if 'fps' in emusettings.needs(build) and limit > 60:
        lines.append(f'Frame rate limit: {limit} to 60')
        changes['GPU.vblank_frequency'], before['GPU.vblank_frequency'] = 60, limit
        limit = 60
    # below a limit of 60, half of it is under 30 frames a second: left alone
    if limit == 60:
        keys = {'GPU.ignore_flip_rate': (True, False), 'GPU.flip_when_ready': (False, True)}   # (not set, wanted)
        if 'auto_rate' in emusettings.needs(build):
            keys['GPU.flip_rate_auto'] = (None, False)      # absent: write its off value out loud so Put back can remove it
        todo = {k: want for k, (unset, want) in keys.items() if emusettings.get(cfg, 'GPU', k[4:], unset) is not want}
        if todo:
            lines.append("Menus and cutscenes: the game's own 30 FPS instead of full speed; late frames are shown at once "
                         '(not yet seen in the game)')
            changes.update(todo)
            before.update({k: cfg.get('GPU', {}).get(k[4:]) for k in todo})     # None: the file had no line
    return lines, changes, before


def weaker_put_back(build, kept):
    """Write the build's settings the button changed back exactly as they were; one the player changed since stays. What
    0.1.43 kept for frame generation is left alone: it is not switched on again."""
    old, rev = configfile.load(build.config)
    cfg = emusettings.parse(build, old)
    changed = False
    if kept.get('General.neo_mode') and not emusettings.get(cfg, 'General', 'neo_mode', False):
        emusettings.put(cfg, 'General', 'neo_mode', True)
        changed = True
    if 'GPU.vblank_frequency' in kept and emusettings.get(cfg, 'GPU', 'vblank_frequency', 60) == 60:
        emusettings.put(cfg, 'GPU', 'vblank_frequency', kept['GPU.vblank_frequency'])
        changed = True
    for key, unset, set_to in (('ignore_flip_rate', True, False), ('flip_when_ready', False, True),
                               ('flip_rate_auto', None, False)):
        name = f'GPU.{key}'
        if name in kept and emusettings.get(cfg, 'GPU', key, unset) is set_to:
            if kept[name] is None:
                del cfg['GPU'][key]
            else:
                emusettings.put(cfg, 'GPU', key, kept[name])
            changed = True
    if changed:
        configfile.write(build, build.config, emusettings.dump(cfg, old), rev)


def rev(build):
    return configfile.load(build.config)[1]
