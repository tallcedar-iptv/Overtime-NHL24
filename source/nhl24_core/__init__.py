"""The NHL 24 roster engine: open a custom roster, edit it, save it safely. No UI. Docs: docs/CORE24.md."""
from . import centre_ice as _centre_ice, players as _players, slots as _slots, strategy as _strategy, update as _update
from .errors import CoreError, EditError, GameRunningError, SaveError, SlotError, SyncError
from .roster import Roster, open_folder, open_slot, restore_backup
from .slots import game_running, list_slots, next_free_slot
from .sources import use_cache_dir

__all__ = ['CoreError', 'EditError', 'GameRunningError', 'Roster', 'SaveError', 'SlotError', 'SyncError',
           'create_options', 'estimate_groups', 'game_running', 'list_backups', 'list_slots',
           'next_free_slot', 'open_folder', 'open_slot', 'overall_of', 'plan_estimated', 'player_fields', 'restore_backup',
           'strategy_layout', 'update_options', 'use_cache_dir']

strategy_layout = _strategy.layout
create_options = _players.create_options
overall_of = _centre_ice.overall_of
estimate_groups = _centre_ice.estimate_groups
plan_estimated = _centre_ice.plan_estimated


def player_fields(group):
    """The card's fields for 'F', 'D' or 'G', without values."""
    if group not in ('F', 'D', 'G'):
        raise EditError(f'There is no kind of player {group}.')
    return _players.fields(group)


def list_backups(backups=None, savedata=None):
    return _slots.list_backups(backups or _slots.app_dir('backups'), savedata)


def update_options():
    return [{'key': k, 'label': label, 'note': note, 'default': on, 'source': source}
            for k, label, note, on, source in _update.SWITCHES]
