"""The size NHL 24 draws at (Render resolution) and "Settings for a weaker PC", both for the Tallcedar-native build from 1.1.7.

The size is kept in Overtime's own settings (setup.render_res) and handed to the emulator at the start as NHLPORT_RENDER_RES.
The emulator changes it in memory: no game file is ever written. What the weaker-PC button changed is kept in
setup.weaker.<build>, so one press takes it back.
"""
from . import configfile, emusettings, gpuinfo

VARIABLE = 'NHLPORT_RENDER_RES'
NORMAL = '1920x1080'            # what the game draws at by itself: nothing is handed over
LOW = '1280x720'
SIZES = ((LOW, '720p'), (NORMAL, '1080p'), ('2560x1440', '1440p'), ('3840x2160', '4K'))
AUTO = 'auto'
NEEDS_GB = {'2560x1440': 8, '3840x2160': 12}       # offered from this much graphics memory


def available(build):
    return build is not None and 'render' in emusettings.needs(build)


def picked(prefs):
    value = (prefs.get('setup') or {}).get('render_res', AUTO)
    return value if value in dict(SIZES) else AUTO


def automatic(gb):
    """The size for a card with `gb` GB; 0 (not known) keeps the game's own."""
    return LOW if 0 < gb <= 4 else NORMAL


def size(prefs, gb):
    value = picked(prefs)
    return automatic(gb) if value == AUTO else value


def env(build, prefs, gb=None):
    """{variable: text, or None to take it out} for the start of this build."""
    if not available(build):
        return {}
    value = size(prefs, gpuinfo.game_vram() if gb is None else gb)
    return {VARIABLE: None if value == NORMAL else value}


def view(build, prefs, gb):
    if not available(build):
        return None
    now, labels = picked(prefs), dict(SIZES)
    options = [{'value': AUTO, 'label': 'Automatic', 'title': f'{labels[automatic(gb)]} on this PC'}]
    options += [{'value': v, 'label': label, 'title': 'Experimental' if v in NEEDS_GB else ''} for v, label in SIZES
                if v == now or not gb or gb >= NEEDS_GB.get(v, 0)]
    drawn = size(prefs, gb)
    note = 'Experimental: not seen in the game yet.' if drawn != NORMAL else ''
    if now == AUTO:
        note = f"{labels[drawn]} {f'for your {gb} GB card' if gb else 'because the card does not say how much memory it has'}. {note}"
    return {'value': now, 'options': options, 'drawn': drawn.replace('x', ' x '), 'note': note.strip(),
            'weaker': build.id in weaker_all(prefs)}


# --- Settings for a weaker PC ----------------------------------------------------------------------------------------
def weaker_all(prefs):
    kept = (prefs.get('setup') or {}).get('weaker')
    return kept if isinstance(kept, dict) else {}


def weaker_plan(build, prefs, gb):
    """(what will change, in sentences; {'section.key': value now} of the build's settings to keep for later)."""
    cfg = emusettings.read(build)
    lines, before = [], {}
    if size(prefs, gb) != LOW:
        lines.append(f"Render resolution: {dict(SIZES)[size(prefs, gb)]} to 720p")
    if emusettings.get(cfg, 'General', 'neo_mode', False):
        lines.append('PS4 Pro mode: on to off')
        before['General.neo_mode'] = True
    if emusettings.get_frame_gen(cfg):
        lines.append('Frame generation: on to off')
        before['GPU.frame_gen'] = True
    return lines, before


def weaker_put_back(build, kept):
    """Write the build's settings the button changed back exactly as they were; one the player changed since stays. Says
    whether frame generation is on again."""
    old, rev = configfile.load(build.config)
    cfg = emusettings.parse(build, old)
    pro = kept.get('General.neo_mode') and not emusettings.get(cfg, 'General', 'neo_mode', False)
    frame_gen = kept.get('GPU.frame_gen') and not emusettings.get_frame_gen(cfg)
    if pro:
        emusettings.put(cfg, 'General', 'neo_mode', True)
    if frame_gen:
        emusettings.put(cfg, 'GPU', 'frame_gen', 'dlss')
        emusettings.put(cfg, 'GPU', 'present_mode', kept.get('present', 'Mailbox'))
    if pro or frame_gen:
        configfile.write(build, build.config, emusettings.dump(cfg, old), rev)
    return bool(frame_gen)


def rev(build):
    return configfile.load(build.config)[1]
