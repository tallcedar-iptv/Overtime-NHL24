"""Suite, Jerseys, Match the game's jerseys: the open roster gets the jersey list of the installed game (nhl24_core/jerseys.py), so that a mod package's
jerseys show in a roster saved before it. Reads the game's files, changes only the open roster; Save writes it."""
import os

import nhl24_core as core

from . import paths
from .registry import Part
from .suite_common import SuiteError

MSG_NO_ROSTER = 'Pick a roster in Settings first.'
MSG_NO_GAME = "This build's game folder was not found. Set it in Settings first."
MSG_NEXT = ' Press Save to keep it, or Undo to take it back. A Franchise you already started keeps its own list: start a new one.'


class JerseysCtl(Part):
    CALLS = {'suite_jerseys_match': 'match'}
    SLICES = {'suite_jersey_match': 'view'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.problem = ''

    def build_changed(self):
        self.problem = ''

    def roster_changed(self):
        self.problem = ''

    def _refuse(self, why):
        self.ctl.say(why, 'caution')
        return {'error': why}

    def _root(self):
        build = self.ctl.builds.current
        return self.ctl.parts['setup']._utah_game_root(build) if build else None

    def _read(self, root):
        """What the installed game has, whatever package is in it (suite_jerseys.game_facts)."""
        from . import suite_gen4b, suite_jerseys, suite_oodle, suite_t3db
        if not suite_oodle.available():
            suite_oodle.discover()
        if not suite_oodle.available():
            raise SuiteError(suite_oodle.status().get('problem') or 'The Oodle library is needed to read the game.')
        self.ctl.say("Reading the game's jersey list. The first time takes about a minute...")
        index = suite_gen4b.load_or_build_index(root, cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'))
        return suite_jerseys.game_facts(suite_t3db.read_game_db(root, index), index)

    def match(self):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        session = c.session
        if session is None:
            return self._refuse(MSG_NO_ROSTER)
        root = self._root()
        if not root or not os.path.isdir(root):
            return self._refuse(MSG_NO_GAME)
        self.problem = ''
        from . import suite_jerseys, utah_colours

        def work():
            game = self._read(root)

            def change(roster):
                mine = roster.jersey_lists()
                return roster.match_jerseys(utah_colours.pick_lists(mine, game['lists'], game['utah']),
                                            keep=suite_jerseys.added_here(game, mine, c.prefs.get('jerseys_added') or ()))
            with c.lock:
                if c.session is not session:
                    raise core.EditError('Another roster was opened meanwhile, so nothing was changed.')
                made = c.edit(change, tab='suite', in_job=True)
            if 'error' in made:
                raise core.EditError(made['error'])
            return made

        def done(made):
            c.changed('suite_jerseys')
            c.say(f"{session.name}: {made['message']}" + (MSG_NEXT if made['changed'] else ''), 'good' if made['changed'] else 'info')
            c.changed('suite_jersey_match')

        def failed(message):
            self.problem = str(message)
            c.say(self.problem, 'bad')
            c.changed('suite_jersey_match')
        c.job("Reading the game's jerseys...", work, done, failed, expected=(core.CoreError, SuiteError))
        return None

    def view(self):
        c = self.ctl
        with c.lock:
            return {'roster': c.session.name if c.session else '', 'busy': bool(c.busy), 'problem': self.problem}
