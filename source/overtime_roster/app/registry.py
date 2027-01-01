"""The page's Python side in one table: which part owns which slice and which call. docs/CONTRACT.md.

Each part is a class in its own module, made once with the Controller. It declares its whole page interface at the top
of the class:

    SLICES = {'lines': 'view'}           slice name -> the method that builds it (plain data, ready to send)
    CALLS = {'lines_slot': 'slot', ...}  call name -> the method the page's call runs
    TAB = 'lines'                        the tab it draws

attach(ctl) makes every part (ctl.parts[key]), registers its slices with the host and returns {call: function}: what
window/api.py dispatches to. A slice or a call claimed twice stops the app at the start.

A new part: its module in PARTS and in part_classes' import (written out: PyInstaller finds only imports it can read).
"""
# (key, module, class), in the order they are made: the shell and the rail first (the others read them)
PARTS = (
    ('shell', 'shell', 'Shell'),
    ('rail', 'rail', 'Rail'),
    ('save', 'save_ctl', 'SaveCtl'),
    ('setup', 'setup_ctl', 'SetupCtl'),
    ('patch', 'patch_ctl', 'PatchCtl'),
    ('rosterupdate', 'rosterupdate_ctl', 'RosterUpdateCtl'),
    ('prospectupdate', 'prospectupdate_ctl', 'ProspectUpdateCtl'),
    ('ages', 'ages_ctl', 'AgesCtl'),
    ('patchall', 'patchall_ctl', 'PatchAllCtl'),
    ('jerseys', 'jerseys_ctl', 'JerseysCtl'),
    ('roster', 'roster_ctl', 'RosterCtl'),
    ('franchise', 'franchise_ctl', 'FranchiseCtl'),
    ('trade', 'trade_ctl', 'TradeCtl'),
    ('newplayer', 'newplayer_ctl', 'NewPlayerCtl'),
    ('sheets', 'sheets_ctl', 'SheetsCtl'),
    ('lines', 'lines_ctl', 'LinesCtl'),
    ('strategy', 'strategy_ctl', 'StrategyCtl'),
    ('mods', 'mods_ctl', 'ModsCtl'),
    ('putback', 'putback_ctl', 'PutBackCtl'),
    ('suite', 'suite_ctl', 'SuiteCtl'),
    ('changes', 'changes_ctl', 'ChangesCtl'),
    ('teams', 'teams_ctl', 'TeamsCtl'),
    ('tuner', 'tuner_ctl', 'TunerCtl'),
    ('drafts', 'drafts_ctl', 'DraftsCtl'),
    ('assistant', 'assistant_ctl', 'AssistantCtl'),
    ('design', 'design_ctl', 'DesignCtl'),
    ('studio', 'studio_ctl', 'StudioCtl'),
    ('newjersey', 'newjersey_ctl', 'NewJerseyCtl'),
    ('logs', 'logs_ctl', 'LogsCtl'),
    ('appupdate', 'update_ctl', 'UpdateCtl'),
)


class Part:
    """One tab's (or the shell's) piece of the controller. It works on the Controller's shared state (`self.ctl`: the
    lock, the open roster, the status line) and keeps its own state on itself."""
    SLICES = {}
    CALLS = {}
    TAB = None
    rail_unit = 'players'   # the word over the rail's numbers while this tab shows

    def __init__(self, ctl):
        self.ctl = ctl

    def started(self):
        """Every part exists now (the Controller is about to show the app). No network here."""

    def ready(self):
        """After every part's started(), and after the last roster began to open. A job may start only here, not in
        started(): two jobs cannot run at once, and the roster comes first."""

    def shown(self):
        """The player opened this part's tab."""

    def hide(self):
        """Another tab shows now."""

    # the team tabs (Roster, Lines, Strategy)
    def follow(self, team):
        """The rail's team id while this tab shows (also when the tab is opened)."""

    def rail_number(self, team):
        """The rail's small number for one team row ({text, tone, tip}) while this tab shows; None: its players."""
        return None

    # every part, whether its tab shows or not; called under ctl.lock
    def roster_changed(self):
        """Another roster was opened, or the open one was closed. Drop everything kept about the old one."""

    def build_changed(self):
        """Another build is the current one, or its folder changed."""

    def idle(self):
        """No job runs now, after a job's done/failed ran; a part may start one it waited to start."""

    def drafts(self):
        """Changes typed on the tab but not applied yet, as a short text, or ''. Save asks before leaving them out."""
        return ''

    def dirty(self, team):
        """True while the tab holds changes for this team that are not applied yet (the rail's dot; applied ones
        light it already)."""
        return False


def part_classes():
    """[(key, class)] of every part. The modules are imported here, not at the top (each imports Part from this
    module), and by name (not importlib): the exe's builder must see them."""
    from . import (ages_ctl, assistant_ctl, changes_ctl, design_ctl, drafts_ctl, franchise_ctl, jerseys_ctl, lines_ctl, logs_ctl, mods_ctl, studio_ctl, newjersey_ctl, newplayer_ctl, patch_ctl,
                   patchall_ctl, prospectupdate_ctl, putback_ctl, rail, roster_ctl, rosterupdate_ctl, save_ctl, setup_ctl, sheets_ctl, shell,
                   strategy_ctl, suite_ctl, teams_ctl, trade_ctl, tuner_ctl, update_ctl)
    modules = {m.__name__.rsplit('.', 1)[-1]: m for m in (
        ages_ctl, franchise_ctl, jerseys_ctl, lines_ctl, logs_ctl, mods_ctl, studio_ctl, newjersey_ctl, newplayer_ctl, patch_ctl, patchall_ctl, prospectupdate_ctl,
        putback_ctl, rail, roster_ctl, rosterupdate_ctl, save_ctl, setup_ctl, sheets_ctl, shell, strategy_ctl, suite_ctl,
        trade_ctl, tuner_ctl, update_ctl, changes_ctl, teams_ctl, drafts_ctl,
        assistant_ctl, design_ctl)}
    return [(key, getattr(modules[module], name)) for key, module, name in PARTS]


def attach(ctl):
    """Make the parts (ctl.parts), register their slices with ctl.host; returns {call name: function}."""
    calls, owner = {}, {}
    for key, cls in part_classes():
        part = ctl.parts[key] = cls(ctl)
        for name, method in cls.SLICES.items():
            if name in owner:
                raise ValueError(f'slice {name} is claimed by {owner[name]} and {key}')
            owner[name] = key
            ctl.host.register(name, getattr(part, method))
        for name, method in cls.CALLS.items():
            if name in calls:
                raise ValueError(f'call {name} is claimed twice ({key})')
            calls[name] = getattr(part, method)
    return calls


def slices():
    """{slice name: part key} of every registered slice."""
    return {name: key for key, cls in part_classes() for name in cls.SLICES}


def calls():
    """{call name: (part key, method)}."""
    return {name: (key, method) for key, cls in part_classes() for name, method in cls.CALLS.items()}


def tab_parts(ctl):
    """{tab id: part} of a Controller's parts."""
    return {part.TAB: part for part in ctl.parts.values() if part.TAB}
