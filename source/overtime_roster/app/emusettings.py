"""A build's settings (user\\config.json): the choices in the Picture and Performance groups of Settings and the Game settings window.
The Settings builder owns this module.

Both views read the file as it is and write only what the player changed; every other key stays, in its place and with its
type. What a choice writes is what the build's own launcher writes for it (launcher/Launcher.cs, SaveConfig); docs/SETUP.md
has the table. The defaults are the ones the builds ship (release/user/config.json), else the launcher's.

The builds do not have the same options, judged from each one's source: NEEDS names what only some have. A field whose
`need` the build lacks is neither shown nor accepted. Frame generation cannot be switched on here: its row shows
only while the file has it on, so that it can be switched off.

NHL 24 is drawn at 1920x1080 (GPU.internal_screen_*) unless app/render.py asks the emulator for another size; the window or
screen size is what it is scaled to.
"""
import copy
import glob
import json
import os
import re
import sys

from . import builds, configfile, gpuinfo
from .configfile import SettingsError

# What only hilals' source has: GPU.dlss_*, GPU.stretch_to_fill (emulator_settings.h), NHLPORT_FORCE_ANISO and NHLPORT_LOD_BIAS
# (sampler.cpp). `fps`: HajDEO's launcher always writes 60. `pro`: hilals' launcher has the switch and its texture cache the fix
# for Pro mode's black screen; HajDEO's has neither. The Tallcedar-native build is based on hilals' source, so it has them too.
_FULL = frozenset(('dlss', 'stretch', 'textures', 'fps', 'pro'))
NEEDS = {'hilals': _FULL, 'hajdeo': frozenset(), builds.VRAM: _FULL}
FRAME_GEN_FROM = (1, 1, 6)         # the nhl24.exe version that has GPU.frame_gen
RENDER_FROM = (1, 1, 7)            # the nhl24.exe version that reads NHLPORT_RENDER_RES
AUTO_FROM = (1, 1, 8)              # the nhl24.exe version that reads GPU.flip_rate_auto
FRAME_GEN_FILES = ('sl.interposer.dll', 'sl.common.dll', 'sl.dlss_g.dll', 'nvngx_dlssg.dll', 'sl.reflex.dll',
                   'sl.pcl.dll')
SIZES = ((1280, 720, '720p'), (1600, 900, '900p'), (1920, 1080, '1080p'), (2560, 1440, '1440p'), (3440, 1440, 'Ultrawide'),
         (3840, 2160, '2160p'))
WIDTHS, HEIGHTS, RATES = (640, 7680), (360, 4320), (30, 240)        # the launchers' limits
FRAME_RATES = (60, 90, 120, 144)
QUALITIES = ((0, 'DLAA'), (1, 'Quality'), (2, 'Balanced'), (3, 'Performance'), (4, 'Ultra Performance'))
LODS = ((0.0, 'Standard'), (-0.1, 'Subtle'), (-0.25, 'Sharp'))
TABS = ('General', 'Graphics', 'Input', 'Log', 'Debug')
SECTIONS = ('General', 'GPU', 'Input', 'Log', 'Debug', 'Vulkan', 'Audio', 'Launcher')
DEFAULT_DEVICE = 'Default Device'
MAX_TEXT = 300
OWN_FILE = 'custom_configs'     # user\\custom_configs\\<title>.json goes over config.json in every build


def needs(build):
    out = set(NEEDS.get(build.id, frozenset()))
    if build.id == builds.VRAM and build.version_from == 'exe':
        version = builds.version_key(build.version)
        if version >= FRAME_GEN_FROM:
            out.add('framegen')
        if version >= RENDER_FROM:
            out.add('render')
        if version >= AUTO_FROM:
            out.add('auto_rate')
    return frozenset(out)


# --- the file --------------------------------------------------------------------------------------------------------
def parse(build, data):
    if data is None:
        return {}
    try:
        cfg = json.loads(data.decode('utf-8-sig'))
    except ValueError as err:
        raise SettingsError(f'{build.name}: its settings file cannot be read ({err}).') from None
    if not isinstance(cfg, dict) or any(not isinstance(cfg.get(s, {}), dict) for s in SECTIONS):
        raise SettingsError(f'{build.name}: its settings file does not look like one.')
    return cfg


def read(build):
    """The build's config.json as a dict ({} when there is none yet). ValueError when it cannot be read."""
    return parse(build, configfile.load(build.config)[0])


def dump(cfg, old=None):
    """The file's bytes, two spaces in as the emulator writes it, with the line ends the old file had."""
    text = json.dumps(cfg, indent=2, ensure_ascii=False)
    if old and b'\r\n' in old:
        text = text.replace('\n', '\r\n')
    return text.encode('utf-8')


def own_file(build):
    """The per-game settings file that goes over config.json, or '' (no build makes one by itself)."""
    found = glob.glob(os.path.join(glob.escape(os.path.join(build.user_dir, OWN_FILE)), 'CUSA3793[34].json'))
    return found[0] if found else ''


# --- single values ---------------------------------------------------------------------------------------------------
def get(cfg, sec, key, default):
    value = cfg.get(sec, {}).get(key)
    return default if value is None else value


def put(cfg, sec, key, value):
    """Set one key, with the type the file has for it (0 stays 0.0 where there was -0.1)."""
    old = cfg.get(sec, {}).get(key)
    if isinstance(old, float) and isinstance(value, int) and not isinstance(value, bool):
        value = float(value)
    cfg.setdefault(sec, {})[key] = value


def _number(value, default=0):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else default


# --- choices that are more than one key ------------------------------------------------------------------------------
def get_size(cfg):
    return f"{_number(get(cfg, 'GPU', 'window_width', 1280), 1280)}x{_number(get(cfg, 'GPU', 'window_height', 720), 720)}"


def set_size(cfg, value):
    m = re.fullmatch(r'(\d{3,4})x(\d{3,4})', str(value))
    if not m:
        raise SettingsError('That is not a size.')
    put(cfg, 'GPU', 'window_width', max(WIDTHS[0], min(WIDTHS[1], int(m[1]))))
    put(cfg, 'GPU', 'window_height', max(HEIGHTS[0], min(HEIGHTS[1], int(m[2]))))


MODES = (('window', 'Window'), ('borderless', 'Borderless'), ('exclusive', 'Fullscreen'))


def get_mode(cfg):
    if not get(cfg, 'GPU', 'full_screen', False):
        return 'window'
    return 'exclusive' if get(cfg, 'GPU', 'full_screen_mode', 'Windowed') == 'Fullscreen' else 'borderless'


def set_mode(cfg, value):
    put(cfg, 'GPU', 'full_screen', value != 'window')
    put(cfg, 'GPU', 'full_screen_mode', 'Fullscreen' if value == 'exclusive' else 'Windowed')


UPSCALERS = (('off', 'Off'), ('fsr', 'FSR'), ('fsr_sharp', 'FSR + sharpening'), ('dlss', 'DLSS'))


def get_upscaler(cfg):
    if get(cfg, 'GPU', 'dlss_enabled', False):
        return 'dlss'
    if not get(cfg, 'GPU', 'fsr_enabled', False):
        return 'off'
    return 'fsr_sharp' if get(cfg, 'GPU', 'rcas_enabled', True) else 'fsr'


def set_upscaler(cfg, value):
    put(cfg, 'GPU', 'fsr_enabled', value in ('fsr', 'fsr_sharp'))
    put(cfg, 'GPU', 'rcas_enabled', value == 'fsr_sharp')
    if value == 'dlss' or 'dlss_enabled' in cfg.get('GPU', {}):
        put(cfg, 'GPU', 'dlss_enabled', value == 'dlss')


def frame_gen_times(cfg):
    """2, 3 or 4: how many frames are shown for each real one (GPU.frame_gen_frames is 1 to 3 made ones, 1 when not set, as in the
    emulator). The graphics driver may allow less."""
    return 1 + min(3, max(1, _number(get(cfg, 'GPU', 'frame_gen_frames', 1), 1)))


def get_frame_gen(cfg):
    """Frame generation is switched on in the build's settings (GPU.frame_gen == "dlss")."""
    return get(cfg, 'GPU', 'frame_gen', 'off') == 'dlss'


def get_reshade(cfg):
    return 1 if get(cfg, 'Launcher', 'sharpen_mode', 0) == 1 else 0


def get_dlss_sharpness(cfg):
    """The built-in DLSS sharpening, 0 to 1000; what is kept for later while ReShade sharpens."""
    used = _number(get(cfg, 'GPU', 'dlss_sharpness', 300), 300)
    return _number(get(cfg, 'Launcher', 'builtin_sharpness', used), used) if get_reshade(cfg) else used


def set_dlss_sharpness(cfg, value):
    put(cfg, 'GPU', 'dlss_sharpness', 0 if get_reshade(cfg) else value)
    put(cfg, 'Launcher', 'builtin_sharpness', value)


def set_reshade(cfg, value):
    keep = get_dlss_sharpness(cfg)
    put(cfg, 'Launcher', 'sharpen_mode', value)
    set_dlss_sharpness(cfg, keep)


def get_lod(cfg):
    value = _number(get(cfg, 'GPU', 'mip_lod_bias', get(cfg, 'Launcher', 'mip_lod_bias', -0.1)), -0.1)
    return next((v for v, _label in LODS if abs(v - value) < .005), value)


def get_aniso(cfg):
    return _number(get(cfg, 'GPU', 'anisotropic_filtering', get(cfg, 'Launcher', 'anisotropic_filtering', 16)), 16) > 1


def get_cutscene(cfg):
    if get(cfg, 'GPU', 'flip_rate_auto', False) is True:
        return 'auto'
    return bool(get(cfg, 'GPU', 'ignore_flip_rate', True))


def set_cutscene(cfg, value):
    if value == 'auto':
        put(cfg, 'GPU', 'ignore_flip_rate', True)
        put(cfg, 'GPU', 'flip_rate_auto', True)
        return
    put(cfg, 'GPU', 'ignore_flip_rate', value)
    if 'flip_rate_auto' in cfg.get('GPU', {}) and cfg['GPU']['flip_rate_auto'] is not False:
        put(cfg, 'GPU', 'flip_rate_auto', False)


def _both(key, convert):
    """The launcher keeps the texture choices twice: for the emulator (GPU) and for itself (Launcher)."""
    def put_both(cfg, value):
        put(cfg, 'GPU', key, convert(value))
        put(cfg, 'Launcher', key, convert(value))
    return put_both


# --- the fields ------------------------------------------------------------------------------------------------------
def _f(tab, group, ident, label, kind, default, help, read=None, write=None, **kw):
    """ident 'Section.key' is a key of its own; read / write make a choice of several."""
    sec, _, key = ident.partition('.')
    return {'id': ident, 'tab': tab, 'group': group, 'label': label, 'kind': kind, 'default': default, 'help': help, 'need': '',
            'read': read or (lambda cfg: get(cfg, sec, key, default)),
            'write': write or (lambda cfg, value: put(cfg, sec, key, value)), **kw}


def _opts(*pairs):
    return [{'value': v, 'label': label} for v, label in pairs]


def cutscene_choices(has_auto, limit):
    half = f'{limit / 2:g}'
    pairs = [(True, 'Full speed'),
             (False, 'Steady 30, as on the console' if limit == 60 else f'Half the limit ({half})')]
    if has_auto:
        pairs.append(('auto', 'Automatic'))
    return _opts(*pairs)


CUTSCENE_HELP = ('Full speed runs menus and cutscenes up to the frame rate limit. Steady 30 runs them at every second tick '
                 'of it, as the game asks (30 FPS at a limit of 60, 45 at 90, 60 at 120), and shows a frame that is a little '
                 'late as soon as it is ready. Automatic runs menus at full speed and heavy cutscenes at 30; '
                 'it needs a limit of 60. Not yet seen in the game.')
CUTSCENE_FIELD = _f('Graphics', 'Video', 'GPU.ignore_flip_rate', 'Cutscenes and menus', 'select', True, CUTSCENE_HELP,
                    get_cutscene, set_cutscene, options=cutscene_choices(True, 60))


LANGUAGES = ('Japanese', 'English (US)', 'French (France)', 'Spanish (Spain)', 'German', 'Italian', 'Dutch',
             'Portuguese (Portugal)', 'Russian', 'Korean', 'Traditional Chinese', 'Simplified Chinese', 'Finnish',
             'Swedish', 'Danish', 'Norwegian', 'Polish', 'Portuguese (Brazil)', 'English (UK)', 'Turkish',
             'Spanish (Latin America)', 'Arabic', 'French (Canada)', 'Czech', 'Hungarian', 'Greek', 'Romanian', 'Thai',
             'Vietnamese', 'Indonesian', 'Ukrainian')
LOG_FILTER = ('Kernel.Vmm:warning Lib.Ajm:warning Lib.Http:warning Lib.Net:warning Kernel.Fs:warning Lib.VideoOut:info '
              'Lib.SystemService:debug')
DEVICE_HELP = {'main': 'Where the game sound plays. Default Device follows Windows.',
               'padSpk': "The controller speaker's sound. Default Device plays it on your speakers.",
               'mic': 'The microphone the game hears. None turns it off.'}
BUG_HUNT = 'For finding emulator bugs: it slows the game down. Leave it off to play.'
LOGGING = {'Log.enable': True}
VALIDATING = {'Vulkan.vkvalidation_enabled': True}
WINDOW_HELP = ('The size the picture is scaled to in a window, and the one F11 goes back to. The game itself always draws at '
               '1920 x 1080.')

FIELDS = (
    # --- General ---
    _f('General', 'System', 'General.console_language', 'Console language', 'select', 1,
       'The language the game is told the console uses. NHL 24 shows its menus in it where it has it.',
       options=_opts(*enumerate(LANGUAGES))),
    _f('General', 'System', 'General.show_splash', 'Splash screen at start', 'check', False,
       "Shows the game's splash picture while NHL 24 starts."),
    _f('General', 'System', 'General.show_fps_counter', "The emulator's own FPS counter", 'check', False,
       "Starts the game with the emulator's FPS counter on (F10 in the game). Overtime's F9 overlay shows more: it is in Settings."),
    _f('General', 'Volume', 'General.volume_slider', 'Volume', 'slider', 100,
       "The game's volume. 100 % is the game's own level.", min=0, max=500, unit='%'),
    _f('General', 'Audio', 'Audio.audio_backend', 'Audio engine', 'select', 0,
       'SDL works on most PCs. OpenAL is the other engine: try it if the sound crackles.',
       options=_opts((0, 'SDL'), (1, 'OpenAL'))),
    *[_f('General', 'Audio', f'Audio.{eng}_{dev}', label, 'device', DEFAULT_DEVICE, DEVICE_HELP[part],
         device=kind, none=part == 'mic', show_if={'Audio.audio_backend': n})
      for eng, n in (('sdl', 0), ('openal', 1))
      for dev, part, label, kind in (('main_output_device', 'main', 'Audio device', 'render'),
                                     ('padSpk_output_device', 'padSpk', 'Controller speaker', 'render'),
                                     ('mic_device', 'mic', 'Microphone', 'capture'))],
    _f('General', 'Trophies', 'General.trophy_popup_disabled', 'Hide trophy pop-ups', 'check', False,
       'No pop-up when a trophy unlocks.'),
    _f('General', 'Trophies', 'General.trophy_notification_side', 'Pop-up side', 'select', 'right',
       'Where trophy pop-ups appear.', options=_opts(('top', 'Top'), ('left', 'Left'), ('right', 'Right'), ('bottom', 'Bottom')),
       show_if={'General.trophy_popup_disabled': False}),
    _f('General', 'Trophies', 'General.trophy_notification_duration', 'Pop-up time (seconds)', 'number', 6.0,
       'How long a trophy pop-up stays.', min=0, max=60, step=0.5, real=True, show_if={'General.trophy_popup_disabled': False}),
    # --- Graphics ---
    _f('Graphics', 'Video', 'mode', 'Display mode', 'select', 'window',
       'Borderless fills the screen and lets the F9 overlay show over the game. Fullscreen may take the screen for the game '
       'alone. F11 switches in the game.', get_mode, set_mode,
       options=_opts(('window', 'Window'), ('borderless', 'Fullscreen (Borderless)'), ('exclusive', 'Fullscreen')),
       warn={'exclusive': 'Fullscreen can hide the F9 overlay. Borderless looks the same and keeps it.'}),
    _f('Graphics', 'Video', 'size', 'Window size', 'size', '1280x720', WINDOW_HELP, get_size, set_size),
    _f('Graphics', 'Video', 'GPU.present_mode', 'Present mode', 'select', 'Mailbox',
       'How frames reach the screen. Mailbox: no tearing, little delay. FIFO: strict V-Sync, as the V-Sync switch in Settings sets '
       'it. Immediate: the least delay, can tear.',
       options=_opts(('Mailbox', 'Mailbox'), ('Fifo', 'FIFO (V-Sync)'), ('Immediate', 'Immediate (can tear)'))),
    _f('Graphics', 'Video', 'GPU.vblank_frequency', 'Frame rate limit', 'number', 60,
       'The most frames a second. NHL 24 is made for 60: a higher limit needs a fast processor and gives rougher dips.',
       min=RATES[0], max=RATES[1], need='fps', presets=FRAME_RATES),
    _f('Graphics', 'Video', 'GPU.ignore_flip_rate', 'Menus and cutscenes at full speed', 'check', True,
       'On (the default): menus and cutscenes run up to the frame rate limit. Off: at every second tick of it, as the game '
       'asks (30 FPS at a limit of 60, 45 at 90, 60 at 120), and a frame that is a little late is shown as soon as it is '
       'ready, in play too. Not yet seen in the game.'),
    _f('Graphics', 'Video', 'GPU.hdr_allowed', 'HDR', 'check', False, 'HDR output, on an HDR monitor with HDR on in Windows.'),
    _f('Graphics', 'Upscaling', 'upscaler', 'Upscaler', 'select', 'fsr',
       'What scales the game\'s picture up to your window or screen. FSR runs on any card.', get_upscaler, set_upscaler,
       options=_opts(*UPSCALERS[:3])),
    _f('Graphics', 'Upscaling', 'GPU.rcas_attenuation', 'FSR sharpening softness', 'slider', 867,
       "How much FSR's sharpening holds back: 0 is the sharpest, higher is softer. The build's own launcher calls this number "
       'Sharpness.', min=0, max=1000, scale=1000, digits=2, show_if={'upscaler': 'fsr_sharp'}),
    _f('Graphics', 'Upscaling', 'GPU.dlss_quality', 'DLSS quality', 'select', 1,
       'The mode DLSS is told to work in. It does not change the size the game draws at.', options=_opts(*QUALITIES), need='dlss',
       show_if={'upscaler': 'dlss'}),
    _f('Graphics', 'Upscaling', 'Launcher.sharpen_mode', 'DLSS sharpening by', 'select', 0,
       'The build itself, or ReShade with your own effects (it must be installed). With the built-in one, ReShade is kept out of '
       'the game.', get_reshade, set_reshade, options=_opts((0, 'The build (built-in)'), (1, 'ReShade')), need='dlss'),
    _f('Graphics', 'Upscaling', 'GPU.dlss_sharpness', 'DLSS sharpness', 'slider', 300, 'Higher is sharper. 0 is none.',
       get_dlss_sharpness, set_dlss_sharpness, min=0, max=1000, scale=10, unit='%', need='dlss',
       show_if={'upscaler': 'dlss', 'Launcher.sharpen_mode': 0}),
    _f('Graphics', 'Upscaling', 'GPU.stretch_to_fill', 'Stretch to fill', 'check', False,
       'Stretches the 16:9 picture over the whole window: no black bars on a wide or tall screen, but shapes get wider or taller.',
       need='stretch'),
    _f('Graphics', 'Textures', 'GPU.mip_lod_bias', 'Texture sharpness', 'select', -0.1,
       'Subtle and Sharp show more detail on jerseys and ice; Sharp can shimmer.', get_lod, _both('mip_lod_bias', float),
       options=_opts(*((v, f'{label} ({v:g})') for v, label in LODS)), need='textures'),
    _f('Graphics', 'Textures', 'GPU.anisotropic_filtering', '16x anisotropic filtering', 'check', True,
       'Keeps ice and boards sharp at an angle. It costs next to nothing.', get_aniso,
       _both('anisotropic_filtering', lambda on: 16 if on else 0), need='textures'),
    _f('Graphics', 'Graphics device', 'Vulkan.gpu_id', 'Graphics card', 'gpu', -1,
       'Auto picks the fastest graphics card. The numbers follow the order the driver lists the cards in.'),
    _f('Graphics', 'Graphics device', 'General.neo_mode', 'PS4 Pro mode', 'check', False,
       'The game runs as on a PS4 Pro: finer shadows and reflections. Experimental, and it needs plenty of graphics memory.',
       need='pro'),
    # --- Input ---
    _f('Input', 'Controller', 'Input.merge_controllers', 'Every controller is player 1', 'check', False,
       'For swapping controllers: the game follows the one you pressed last, with the same profile. Off for two players on one PC.'),
    _f('Input', 'Controller', 'Input.motion_controls_enabled', 'Motion controls', 'check', True,
       "Passes the controller's motion sensor to the game."),
    _f('Input', 'Controller', 'Input.background_controller_input', 'Controller in the background', 'check', False,
       "The game keeps reading the controller while its window isn't in front."),
    _f('Input', 'Mouse cursor', 'Input.cursor_state', 'Hide the cursor', 'select', 1,
       'When the mouse cursor hides over the game window.', options=_opts((0, 'Never'), (1, 'When idle'), (2, 'Always'))),
    _f('Input', 'Mouse cursor', 'Input.cursor_hide_timeout', 'Idle time (seconds)', 'number', 5,
       'Seconds without a mouse move before the cursor hides.', min=0, max=3600, show_if={'Input.cursor_state': 1}),
    _f('Input', 'Devices', 'Input.usb_device_backend', 'USB device', 'select', 0,
       'Real passes your own USB devices to the game. The toy portals are for other games.',
       options=_opts((0, 'Real'), (1, 'Skylanders Portal'), (2, 'Infinity Base'), (3, 'Dimensions Toypad'))),
    # --- Log ---
    _f('Log', 'Log', 'Log.enable', 'Logging', 'check', True,
       "Writes the emulator's log (user\\log\\shad_log.txt). Needed to find out why the game closed."),
    _f('Log', 'Log', 'Log.sync', 'Write at once', 'check', True,
       'Writes each line right away, so a crash keeps the last lines. Off can be smoother, but the end of the log may be missing.',
       show_if=LOGGING),
    _f('Log', 'Log', 'Log.append', 'Add to the last log', 'check', False,
       'Keeps the last log and adds to it, instead of starting a new one.', show_if=LOGGING),
    _f('Log', 'Log', 'Log.separate', 'One log per game', 'check', False, 'A log file for each game.', show_if=LOGGING),
    _f('Log', 'Log', 'Log.skip_duplicate', 'Skip repeated lines', 'check', True, 'A line that repeats is written once.',
       show_if=LOGGING),
    _f('Log', 'Log', 'Log.max_skip_duration', 'Skip repeats for up to (ms)', 'number', 5000,
       'How long a repeated line stays skipped.', min=0, max=9999999, show_if={**LOGGING, 'Log.skip_duplicate': True}),
    _f('Log', 'Log', 'Log.size_limit', 'Size limit (MB)', 'number', 104857600, 'The log stops growing at this size.',
       min=0, max=999 << 20, scale=1 << 20, digits=0, show_if=LOGGING),
    _f('Log', 'Filter', 'Log.filter', 'Filter', 'text', LOG_FILTER,
       'Which messages to keep, for example *:Info Render:Error. The default is the one the builds ship.', show_if=LOGGING),
    # --- Debug ---
    _f('Debug', 'Emulator', 'Vulkan.pipeline_cache_enabled', 'Shader cache', 'check', True,
       'Keeps compiled shaders on the disk. Without it the game stutters after every start.'),
    _f('Debug', 'Emulator', 'Vulkan.pipeline_cache_archived', 'Shader cache in one file', 'check', False,
       'Keeps the shader cache in one zip file.', show_if={'Vulkan.pipeline_cache_enabled': True}),
    _f('Debug', 'Emulator', 'GPU.readbacks_mode', 'Readbacks', 'select', 1,
       'How results of the graphics card are copied back for the game. Relaxed is what the builds ship.',
       options=_opts((0, 'Disabled'), (1, 'Relaxed'), (2, 'Precise'))),
    _f('Debug', 'Emulator', 'GPU.readback_linear_images_enabled', 'Read linear images back', 'check', False,
       'Copies linear images back too. Off is what the builds ship.'),
    _f('Debug', 'Emulator', 'GPU.direct_memory_access_enabled', 'Direct memory access', 'check', False,
       'Lets the graphics card read game memory directly. Off is what the builds ship.'),
    *[_f('Debug', 'Bug hunting', ident, label, 'check', False, BUG_HUNT) for ident, label in (
        ('GPU.null_gpu', 'No picture (NULL GPU)'), ('GPU.dump_shaders', 'Dump shaders'), ('Debug.debug_dump', 'Debug dump'),
        ('Debug.shader_collect', 'Collect shaders'), ('GPU.copy_gpu_buffers', 'Copy GPU command buffers'),
        ('Vulkan.renderdoc_enabled', 'RenderDoc'), ('Vulkan.vkcrash_diagnostic_enabled', 'Crash diagnostics'),
        ('Vulkan.vkhost_markers', 'Host debug markers'), ('Vulkan.vkguest_markers', 'Guest debug markers'))],
    _f('Debug', 'Vulkan validation', 'Vulkan.vkvalidation_enabled', 'Vulkan validation layers', 'check', False, BUG_HUNT),
    *[_f('Debug', 'Vulkan validation', ident, label, 'check', default, BUG_HUNT, show_if=VALIDATING) for ident, label, default in (
        ('Vulkan.vkvalidation_core_enabled', 'Core checks', True), ('Vulkan.vkvalidation_sync_enabled', 'Sync checks', False),
        ('Vulkan.vkvalidation_gpu_enabled', 'GPU-assisted checks', False))],
)
BY_ID = {f['id']: f for f in FIELDS}
CARD = {                        # what can be saved but is no row of the Game settings window
    'GPU.window_width': _f('', '', 'GPU.window_width', 'Window width', 'number', 1280, '', min=WIDTHS[0], max=WIDTHS[1]),
    'GPU.window_height': _f('', '', 'GPU.window_height', 'Window height', 'number', 720, '', min=HEIGHTS[0], max=HEIGHTS[1]),
    # no row of its own: the app writes it together with GPU.ignore_flip_rate (setup_ctl._with_late_frames)
    'GPU.flip_when_ready': _f('', '', 'GPU.flip_when_ready', 'Show late frames at once', 'check', False, ''),
    # no row of its own: a third choice of GPU.ignore_flip_rate, only in the Tallcedar-native build from 1.1.8
    'GPU.flip_rate_auto': _f('', '', 'GPU.flip_rate_auto', 'Automatic frame rate', 'check', False, '', need='auto_rate'),
    'vsync': {'id': 'vsync', 'kind': 'check', 'label': 'V-Sync', 'need': '',
              'write': lambda cfg, on: put(cfg, 'GPU', 'present_mode', 'Fifo' if on else 'Mailbox')},
    'frame_gen': {'id': 'frame_gen', 'kind': 'check', 'label': 'Frame generation', 'need': 'framegen',
                  'write': lambda cfg, on: put(cfg, 'GPU', 'frame_gen', 'dlss' if on else 'off')}}


def field(build, ident):
    """The field `ident` as this build has it. SettingsError when it has none."""
    f = BY_ID.get(ident) or CARD.get(ident)
    if f is None or (f['need'] and f['need'] not in needs(build)):
        raise SettingsError(f'{build.name} does not have this setting.')
    if ident == 'GPU.ignore_flip_rate' and 'auto_rate' in needs(build):
        return CUTSCENE_FIELD
    if ident == 'upscaler' and 'dlss' in needs(build):
        return {**f, 'options': _opts(*UPSCALERS), 'help': f['help'] + ' DLSS needs an NVIDIA RTX card.'}
    return f


def fields(build):
    return [field(build, f['id']) for f in FIELDS if not f['need'] or f['need'] in needs(build)]


# --- checking and writing --------------------------------------------------------------------------------------------
def coerce(f, v):
    """The value to store for field `f`, or SettingsError."""
    label, kind = f['label'], f['kind']
    if kind == 'check':
        if not isinstance(v, bool):
            raise SettingsError(f'{label}: on or off.')
        return v
    if kind == 'size':
        return v
    if kind == 'select':
        for o in f['options']:
            if isinstance(o['value'], bool):
                if isinstance(v, bool) and o['value'] == v:
                    return o['value']
            elif not isinstance(v, bool) and (o['value'] == v or str(o['value']) == str(v)):
                return o['value']
        raise SettingsError(f'{label}: not one of the choices.')
    if kind in ('number', 'slider', 'gpu'):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) > 1e12:
            raise SettingsError(f'{label}: a number.')
        if kind == 'gpu':
            if v != int(v) or not -1 <= v <= 63:
                raise SettingsError(f'{label}: not one of the choices.')
            return int(v)
        v = float(v) if f.get('real') else round(v)
        if not f['min'] <= v <= f['max']:
            shown = f.get('scale') or 1
            raise SettingsError(f"{label}: from {f['min'] / shown:g} to {f['max'] / shown:g}.")
        return v
    if not isinstance(v, str) or len(v) > MAX_TEXT or any(ord(c) < 32 for c in v):
        raise SettingsError(f'{label}: a line of text up to {MAX_TEXT} characters.')
    return v.strip() if kind == 'text' else v


def change(build, cfg, changes):
    """A copy of `cfg` with {field id: value} set, as the build's launcher would write it."""
    out = copy.deepcopy(cfg)
    if (changes or {}).get('frame_gen', False) is not False:
        raise SettingsError('Frame generation cannot be switched on here any more.')
    todo = [(CARD['frame_gen'] if i == 'frame_gen' and get_frame_gen(cfg) else field(build, i), v)
            for i, v in (changes or {}).items()]
    order = {i: n for n, i in enumerate((*CARD, *BY_ID))}
    order['GPU.flip_rate_auto'] = len(order)     # after GPU.ignore_flip_rate's write, which may turn it off
    for f, v in sorted(todo, key=lambda x: order[x[0]['id']]):
        if f['id'] == 'GPU.flip_rate_auto' and v is None:
            out.get('GPU', {}).pop('flip_rate_auto', None)
            continue
        f['write'](out, coerce(f, v))
    if 'GPU.present_mode' in (changes or {}) and get_frame_gen(out) and get(out, 'GPU', 'present_mode', 'Mailbox') == 'Fifo':
        raise SettingsError('Frame generation keeps V-Sync off. Turn frame generation off first.')
    for key, value in (('internal_screen_width', 1920), ('internal_screen_height', 1080)):
        if key not in out.get('GPU', {}):       # the emulator's own default is 1280x720; every launcher writes these two
            put(out, 'GPU', key, value)
    return out


def save(build, changes, rev):
    """Write {field id: value} into the build's config.json. `rev`: the file the page showed. Returns the new rev."""
    if not changes:
        return rev
    old, now = configfile.load(build.config)
    if now != rev:
        raise configfile.ChangedError('The settings were changed outside this app meanwhile. They are loaded again: look at '
                                      'them, then change yours once more.')
    return configfile.write(build, build.config, dump(change(build, parse(build, old), changes), old), rev)


# --- devices ---------------------------------------------------------------------------------------------------------
_found = {}


def _audio(kind):
    """Windows' active audio devices ('render' or 'capture') by the name SDL uses: "<device> (<interface>)"."""
    if sys.platform != 'win32':
        return []
    if kind not in _found:
        names = []
        try:
            import winreg
            base = ('SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\MMDevices\\Audio\\'
                    + ('Render' if kind == 'render' else 'Capture'))
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
                for i in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, i)) as dev:
                            if winreg.QueryValueEx(dev, 'DeviceState')[0] != 1:
                                continue
                            with winreg.OpenKey(dev, 'Properties') as props:
                                desc = winreg.QueryValueEx(props, '{a45c254e-df1c-4efd-8020-67d146a850e0},2')[0]
                                try:
                                    face = winreg.QueryValueEx(props, '{b3f8fa53-0004-438e-9003-51a46e139bfc},6')[0]
                                except OSError:
                                    face = ''
                        names.append(f'{desc} ({face})' if face else desc)
                    except OSError:
                        continue
        except OSError:
            names = []
        _found[kind] = sorted({n for n in names if isinstance(n, str) and n.strip()})
    return _found[kind]


def _choices(f, value):
    """(choices, a line for the help) of a device or graphics card field; the value in the file is always one of them."""
    if f['kind'] == 'gpu':
        cards = gpuinfo.adapter_names()
        opts = _opts((-1, 'Auto'), *((i, f'Card {i}') for i in range(max(len(cards), 1))))
        if not any(o['value'] == value for o in opts):
            opts.append({'value': value, 'label': f'Card {value}'})
        return opts, f" This PC: {', '.join(cards)}." if cards else ''
    names = [DEFAULT_DEVICE] + (['None'] if f.get('none') else [])
    if '.sdl_' in f['id']:
        names += _audio(f['device'])
    if isinstance(value, str) and value and value not in names:
        names.append(value)
    return _opts(*((n, n) for n in names)), ''


# --- the views -------------------------------------------------------------------------------------------------------
def _presets(f, value, screen):
    """The list for the window size or a number with `presets`. What the file has is always in it."""
    if f['kind'] == 'size':
        return [{'value': o['value'], 'label': o['value'].replace('x', ' x ') + (
            ' (set by hand)' if o['title'] == 'Set by hand' else f" ({o['label']})")} for o in _sizes(value, 'borderless', screen)]
    return _opts(*((n, f'{n:g} FPS' + ('' if n in f['presets'] else ' (set by hand)')) for n in sorted({*f['presets'], value})))


def view(build, screen=None):
    """The Game settings window: {tabs, fields, path, blocked, rev, build}. `screen`: pcinfo.screen(), for its own size."""
    data, rev = configfile.load(build.config)
    cfg, out = parse(build, data), []
    for f in fields(build):
        value = f['read'](cfg)
        one = {k: v for k, v in f.items() if k not in ('read', 'write', 'need', 'device', 'none', 'presets')}
        one['value'] = value
        if f['kind'] in ('device', 'gpu'):
            one['options'], more = _choices(f, value)
            one['help'] = f['help'] + more
        elif f['kind'] == 'size' or f.get('presets'):
            one.update(kind='select', value=_number(value, f['default']) if f.get('presets') else value)
            one['options'] = _presets(f, one['value'], screen)
        elif f['kind'] == 'select' and not any(o['value'] == value for o in f['options']):
            one['options'] = f['options'] + [{'value': value, 'label': f'{value} (set by hand)', 'disabled': True}]
        if f['id'] == 'GPU.ignore_flip_rate' and f['kind'] == 'select':
            limit = _number(get(cfg, 'GPU', 'vblank_frequency', 60), 60) if 'fps' in needs(build) else 60
            one['options'] = cutscene_choices(True, limit)
        out.append(one)
    return {'tabs': [t for t in TABS if any(f['tab'] == t for f in out)], 'fields': out, 'path': build.config,
            'blocked': configfile.blocked(), 'rev': rev, 'build': build.name}


def _sizes(size, mode, screen):
    """The output sizes as choices. In a window, one larger than the screen cannot be picked; the one in the file always
    shows."""
    rows = list(SIZES)
    if screen and not any((w, h) == (screen['w'], screen['h']) for w, h, _l in rows):
        rows.append((screen['w'], screen['h'], 'Your screen'))
    out = []
    for w, h, label in sorted(rows, key=lambda r: r[0] * r[1]):
        big = bool(screen) and (w > screen['w'] or h > screen['h'])
        if big and label == 'Ultrawide' and size != f'{w}x{h}':
            continue
        out.append({'value': f'{w}x{h}', 'label': label, 'disabled': big and mode == 'window',
                    'title': f'{w} x {h}' + (': larger than your screen' if big else '')})
    if not any(o['value'] == size for o in out):
        out.append({'value': size, 'label': size.replace('x', ' x '), 'title': 'Set by hand'})
    return out


def _size_note(size, mode, screen):
    """What the player should know about the size picked: (text, tone)."""
    w, h = (int(float(n)) for n in size.split('x'))
    if mode != 'window':
        full = f" ({screen['w']} x {screen['h']})" if screen else ''
        return f'The picture fills your whole screen{full}. The size here is the window F11 goes back to.', 'info'
    if screen and (w > screen['w'] or h > screen['h']):
        return (f"{w} x {h} is larger than your screen ({screen['w']} x {screen['h']}), so part of the window is cut off. Pick a "
                'smaller size, or Borderless.'), 'caution'
    if screen and (w > screen['work_w'] or h > screen['work_h']):
        return ('This window does not fit beside its title bar and the taskbar: an edge ends up off the screen. Borderless fills '
                'the screen properly.'), 'caution'
    return '', ''


def card(build, screen=None, gpu=None, vram_gb=0):
    """The Picture and Performance groups: what the build has, as it is set now. {rev, error} when the file cannot be read."""
    has = needs(build)
    try:
        data, rev = configfile.load(build.config)
        cfg = parse(build, data)
        size, mode, up = get_size(cfg), get_mode(cfg), get_upscaler(cfg)
        note, tone = _size_note(size, mode, screen)
        if _heavy_screen(screen, vram_gb) and (mode != 'window' or size != '1920x1080'):
            note = f'{note} {HEAVY_SCREEN}'.strip()
    except ValueError as err:
        return {'rev': '', 'error': str(err)}
    present = get(cfg, 'GPU', 'present_mode', 'Mailbox')
    on_frame_gen = get_frame_gen(cfg)
    out = {'rev': rev, 'error': '', 'size': size, 'sizes': _sizes(size, mode, screen), 'size_note': note, 'size_tone': tone,
           'mode': mode, 'modes': _opts(*MODES), 'vsync': present == 'Fifo', 'present': present, 'upscaler': up, 'sharp': None}
    if gpu is None and 'dlss' in has:
        gpu = gpuinfo.info()
    ups = _opts(*(u for u in UPSCALERS if u[0] != 'dlss' or 'dlss' in has))
    dlss_ok = False
    if 'dlss' in has:
        here = os.path.isfile(os.path.join(build.root, builds.DLSS_FILE))
        why = ('DLSS needs an NVIDIA RTX card' if not gpu['dlss'] else '' if here
               else f'{builds.DLSS_FILE} is missing beside nhl24.exe')
        ups[-1].update(disabled=bool(why), title=why or f"NVIDIA DLSS on your {gpu['name']}")
        out['dlss_why'] = why if up == 'dlss' else ''
        dlss_ok = not why
    out['upscalers'] = ups
    if on_frame_gen:
        missing = [n for n in FRAME_GEN_FILES if not os.path.isfile(os.path.join(build.root, n))]
        why = f"Missing beside nhl24.exe: {', '.join(missing)}" if missing else ''
        times = frame_gen_times(cfg)
        made = {2: 'one generated frame', 3: 'two generated frames', 4: 'three generated frames'}[times]
        note = f'{times}x: {made} for each real one' + ('. ' if times == 2 else ', if your graphics card allows it. ')
        note += ('It works the graphics card much harder and is no longer offered: once off, it cannot be switched on again '
                 'here. V-Sync comes back as it was.')
        if why:
            note += f' {why}.'
        out['frame_gen_times'] = times
        out['frame_gen'], out['frame_gen_why'], out['frame_gen_note'] = on_frame_gen, why, note
    if up == 'fsr_sharp':       # the file's number is how much the sharpening holds back, so the slider turns it round
        soft = _number(get(cfg, 'GPU', 'rcas_attenuation', 250), 250)
        out['sharp'] = {'id': 'GPU.rcas_attenuation', 'value': max(0, min(1000, 1000 - soft)), 'flip': True, 'off': False}
    if up == 'dlss' and 'dlss' in has:
        out['quality'] = get(cfg, 'GPU', 'dlss_quality', 1)
        out['qualities'] = _opts(*QUALITIES)
        out['sharp'] = {'id': 'GPU.dlss_sharpness', 'value': get_dlss_sharpness(cfg), 'flip': False, 'off': bool(get_reshade(cfg))}
    if 'fps' in has:
        fps = _number(get(cfg, 'GPU', 'vblank_frequency', 60), 60)
        out['fps'] = fps
        out['rates'] = _opts(*((n, f'{n} FPS') for n in sorted({*FRAME_RATES, fps})))
        out['fps_note'] = 'NHL 24 is made for 60: a higher limit gives rougher dips.' if fps > 60 else ''
    # the game asks for every second frame in cutscenes and menus, which is 30 only with a limit of 60
    limit = _number(get(cfg, 'GPU', 'vblank_frequency', 60), 60) if 'fps' in has else 60
    half = f'{limit / 2:g}'
    has_auto = 'auto_rate' in has
    out['cutscenes'] = get_cutscene(cfg) if has_auto else bool(get(cfg, 'GPU', 'ignore_flip_rate', True))
    out['cutscene_choices'] = cutscene_choices(has_auto, limit)
    out['cutscene_note'] = (('Play itself stays at 60.' if limit == 60
                             else f'At your limit of {limit}, the slower choice runs these scenes at {half}, not 30.')
                            + ' The slower choice also shows a late frame as soon as it is ready.'
                            + ('' if not has_auto else ' Automatic runs menus at full speed and heavy cutscenes at 30.' if limit == 60
                               else ' Automatic needs a limit of 60; at yours it is the same as Full speed.')
                            + ' Not yet seen in the game.')
    if 'stretch' in has:
        out['stretch'] = bool(get(cfg, 'GPU', 'stretch_to_fill', False))
    if 'pro' in has:
        out['pro'] = bool(get(cfg, 'General', 'neo_mode', False))
    if 'textures' in has:
        lod = get_lod(cfg)
        out['lod'] = lod
        out['lods'] = _opts(*LODS) + ([] if any(v == lod for v, _l in LODS) else _opts((lod, f'{lod:g}')))
        out['aniso'] = get_aniso(cfg)
    out['recommended'] = _recommended(out, screen, has, dlss_ok, _heavy_screen(screen, vram_gb))
    return out


HEAVY_SCREEN = ("On this graphics card a full 4K picture slows busy scenes. For a full screen without that, set the screen to 1920 x 1080 "
                '(or 1920 x 1200) in Windows before you play.')


def _heavy_screen(screen, vram_gb):
    """A screen larger than 1440p on a card with 8 GB or less (0: not known). Measured: scaling to 3840 x 2224 took the card 8 ms a
    frame instead of 5 in like scenes."""
    return bool(screen and 0 < vram_gb <= 8 and screen['w'] * screen['h'] > 2560 * 1600)


def _recommended(out, screen, has, dlss_ok, heavy_screen=False):
    """The best value for this PC for each setting that has one: the screen and borderless (a 1080p window on a heavy screen), DLSS when usable else FSR,
    DLAA at 1080p and Quality above, 60 FPS, Standard textures with 16x filtering, no stretch or Pro mode. Frame
    generation and cutscene speed have no best value."""
    size = f"{screen['w']}x{screen['h']}" if screen else '1920x1080'
    if heavy_screen:
        size = '1920x1080'
    w, h = (int(n) for n in size.split('x'))
    rec = {'size': size, 'mode': 'window' if heavy_screen else 'borderless'}
    if 'upscalers' in out:
        rec['upscaler'] = 'dlss' if dlss_ok else 'fsr'
    if 'dlss' in has and dlss_ok:
        rec['quality'] = 0 if (w <= 1920 and h <= 1080) else 1
    if 'fps' in out:
        rec['fps'] = 60
    if 'lod' in out:
        rec['lod'] = 0.0
    if 'aniso' in out:
        rec['aniso'] = True
    if 'stretch' in out:
        rec['stretch'] = False
    if 'pro' in out:
        rec['pro'] = False
    return rec
