"""Copying a custom roster from one build's saves to another's. The roster core does the writing: the slot that is there is
backed up, the copy is written beside it, read back and swapped in, and never while NHL 24 runs. The original is only read.
The Settings builder owns this module."""
import os

import nhl24_core as core
from nhl24_core import slots

from . import builds, paths


class CopyError(RuntimeError):
    """Nothing was copied, or the roster there is as it was; the text is for the player."""


def targets(all_builds, source, slot):
    """[{id, name, slots: [{id, label, name, taken}], free}]: where a roster of `source` can go."""
    out = []
    for build in all_builds:
        if build.id == source.id or not os.path.isdir(build.user_dir):
            continue
        there = {x['slot']: x for x in core.list_slots(build.save_dir)}
        free = core.next_free_slot(build.save_dir)
        rows = [{'id': s, 'label': x['label'], 'name': x['name'], 'taken': True} for s, x in there.items()]
        if free:
            rows.append({'id': free, 'label': f'Custom Roster {int(free[len("RosterCustom"):]) + 1}', 'name': '', 'taken': False})
        out.append({'id': build.id, 'name': build.name, 'slots': rows, 'free': free})
    return out


def copy(source, slot, target, to, overwrite=False):
    """Copy roster `slot` of build `source` into slot `to` of build `target`. Returns the core's result (with `backup`)."""
    if source.id == target.id:
        raise CopyError('Pick another build to copy to.')
    if not os.path.isdir(target.user_dir):
        raise CopyError(f'{target.name} has no user folder, so there is nowhere to copy to.')
    try:
        slots.refuse_while_playing()
    except OSError:
        raise CopyError('Windows did not say whether NHL 24 is running, so nothing was copied.') from None
    except core.CoreError:
        raise CopyError('NHL 24 is running. Close it first, then copy.') from None
    try:
        dest = slots.slot_path(target.save_dir, to)
        if os.path.lexists(dest) and not overwrite:
            raise CopyError('There is a roster in that slot already.')
        save = slots.read(slots.slot_path(source.save_dir, slot))
        make_home(target)
        return slots.write(save, save.db, target.save_dir, to, paths.app_dir(paths.BACKUPS), reason=f'copy from {source.name}')
    except (core.CoreError, OSError) as err:
        raise CopyError(str(err)) from None


def copy_all(source, target):
    """Every readable roster of `source` into the same slot of `target` when that is free. (copied, left out) as labels."""
    done, left = [], []
    for x in core.list_slots(source.save_dir):
        taken = os.path.lexists(os.path.join(target.save_dir, x['slot']))
        if taken or x['problem']:
            left.append(x['label'])
            continue
        copy(source, x['slot'], target, x['slot'])
        done.append(x['label'])
    return done, left


def make_home(build):
    """The save folder of a build that has never run, with the folders the emulator makes beside it for its first user: it
    makes none of them once the user's folder is there (src/core/user_manager.cpp, CreateDefaultUsers)."""
    if os.path.isdir(build.save_dir) or os.path.basename(build.save_dir) != builds.TITLE_ID:
        return
    user = os.path.dirname(os.path.dirname(build.save_dir))
    if not os.path.isdir(user):
        for name in ('trophy', 'inputs'):
            os.makedirs(os.path.join(user, name))
    os.makedirs(build.save_dir, exist_ok=True)
