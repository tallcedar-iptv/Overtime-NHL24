"""The window "Put it in the game" (web/js/newjersey.js), opened from a picture draft. Two ways: add it as a new jersey (which unused
jersey, which team) or swap an outfit a team has; then a look at what will be done, and the doing. The work is suite_newjersey.py;
reading and checking run beside the page, because a check reads many files."""
import threading

from . import design_ctl, design_folder, drafts_ctl, newjersey_kit, suite_newjersey as engine, suite_texcat
from .registry import Part
from .suite_common import SuiteError

MSG_READ = "Overtime has to read the game's jerseys first. Read them, then come back to this draft."


class NewJerseyCtl(Part):
    SLICES = {'newjersey': 'view'}
    CALLS = {'newjersey_open': 'open', 'newjersey_close': 'close', 'newjersey_read': 'read_jerseys', 'newjersey_check': 'check', 'newjersey_apply': 'apply',
             'newjersey_outfits': 'outfits', 'newjersey_swap_check': 'swap_check',
             'newjersey_gear': 'gear'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.lock = threading.Lock()
        self.turn = 0                                   # a later question makes an earlier answer worthless
        self.now, self.plan = self._blank(), None

    @staticmethod
    def _blank():
        return {'open': False, 'design': '', 'state': '', 'error': '', 'free': [], 'teams': [], 'own': 0, 'kinds': [], 'roster': '', 'plan': None,
                'outfit_team': 0, 'outfits': None,
                'kit': {'colours': {}, 'places': False, 'note': ''}, 'gear': None}

    def build_changed(self):
        self.close()

    def view(self):
        with self.lock:
            return dict(self.now)

    def _set(self, turn=None, **more):
        with self.lock:
            if turn is not None and turn != self.turn:
                return False
            self.now.update(more)
        self.ctl.changed('newjersey')
        return True

    def _start(self, work, **more):
        """Run `work` beside the page; what it returns goes on the page unless something newer was asked."""
        with self.lock:
            self.turn += 1
            turn = self.turn
        self.plan = None
        self._set(turn, **{'error': '', 'plan': None, **more})

        def run():
            try:
                out = work(turn)
            except (SuiteError, OSError) as err:
                out = {'state': 'refused', 'error': str(err)}
            except Exception:                           # the window must never wait for ever
                self.ctl.host.log('Add as a new jersey: the check failed.')
                out = {'state': 'refused', 'error': 'This could not be checked. Read the jerseys again and try once more.'}
            self._set(turn, **out)
        threading.Thread(target=run, name='new-jersey', daemon=True).start()

    # --- calls ---------------------------------------------------------------------------------------------------------
    def open(self, name):
        """Open the window for a design in the drafts folder."""
        suite = self.ctl.parts['suite']
        if not isinstance(name, str) or not drafts_ctl.NAME.fullmatch(name):     # a draft's name, not a path (REVIEW-B B08)
            return {'error': drafts_ctl.MSG_GONE}
        try:
            folder = design_ctl.folder_of(name)
        except SuiteError as err:
            return {'error': str(err)}

        def work(_turn):
            if suite.jersey_game is None:
                return {'state': 'unread', 'error': MSG_READ}
            # without a roster there is nothing to add to, but a swap works
            free = engine.list_free(suite, folder) if self.ctl.session is not None else []
            if isinstance(free, dict):
                return {'state': 'refused', 'error': free['error']}
            game = suite.jersey_game
            own = {suite_texcat.team_label(suite_texcat.classify(i['slot'])['team']) for i in design_folder._read_design(folder)['items']}
            kit, note = newjersey_kit.read(folder)
            keep = ('id', 'team_name', 'style', 'pic', 'why')
            return {'state': 'pick', 'free': [{k: row[k] for k in keep} for row in sorted(free, key=lambda r: (bool(r['why']), r['team_name'], r['style']))],
                    'teams': sorted(({'value': n, 'label': suite._jersey_team_name(game, n)} for n in game['teams']), key=lambda t: t['label']),
                    'own': next((n for n in game['teams'] if suite._jersey_team_name(game, n) in own), 0),       # the team it was drawn on
                    'kinds': [{'value': k, 'label': v} for k, v in engine.suite_jerseys.NAMES.items()],
                    'roster': self.ctl.session.name if self.ctl.session else '', 'kit': {'colours': kit['colours'], 'places': newjersey_kit.has_places(kit), 'note': note}}
        self._start(work, **{**self._blank(), 'open': True, 'design': str(name), 'state': 'reading'})
        return None

    def close(self):
        with self.lock:
            self.turn += 1
        self.plan = None
        self._set(**self._blank())

    def read_jerseys(self):
        """Read the game's jerseys (a job of the Jerseys page). The draft is opened again from Drafts."""
        self.close()
        suite = self.ctl.parts['suite']
        self.ctl.parts['drafts'].close()
        suite.page('jerseys')
        self.ctl.goto('suite')
        return suite.jerseys_read()

    def check(self, jersey, team, name, kind, light, colours=None, places=False):
        """What would be done, on the page; nothing is written. `colours`: gloves and helmet, None to leave them; `places`:
        the box "Place of name and numbers"."""
        return self._check(lambda folder: engine.plan(self.ctl.parts['suite'], folder, str(jersey), team, name, kind, bool(light),
                                                      colours, places is True))

    def _check(self, make_plan):
        with self.lock:
            design = self.now['design'] if self.now['open'] else ''
        try:
            folder = design_ctl.folder_of(design)
        except SuiteError as err:
            return {'error': str(err)}

        def work(turn):
            plan = make_plan(folder)
            if 'error' in plan:
                return {'state': 'pick', 'error': plan['error']}
            with self.lock:
                if turn == self.turn:
                    self.plan = plan
            return {'state': 'ready', 'plan': {'name': plan['name'], 'team': plan['team_name'], 'roster': plan.get('roster_name', ''),
                                              'swap': 'swap' in plan,
                                              'writes': [w['label'] for w in plan['writes']], 'stays': plan['stays'],
                                              'warnings': plan['warnings'], 'notes': plan['notes'], 'says': plan.get('says', []),
                                              'more': [newjersey_kit.WORDS[one['step']] for one in plan.get('more', ())]}}
        self._start(work, state='checking')
        return None

    def outfits(self, team):
        """The outfits of one team, for a swap."""
        with self.lock:
            design = self.now['design'] if self.now['open'] else ''
        try:
            folder = design_ctl.folder_of(design)
        except SuiteError as err:
            return {'error': str(err)}

        def work(_turn):
            found = engine.list_outfits(self.ctl.parts['suite'], team, folder)
            if isinstance(found, dict):
                return {'error': found['error'], 'outfits': []}
            keep = ('id', 'style', 'title', 'pic', 'why')
            return {'outfits': [{k: row[k] for k in keep} for row in found]}
        self._start(work, outfit_team=team, outfits=None)
        return None

    def swap_check(self, outfit, team, colours=None, places=False):
        """What a swap would do, on the page; nothing is written."""
        return self._check(lambda folder: engine.swap_plan(self.ctl.parts['suite'], folder, str(outfit), team, colours, places is True))

    def gear(self, way, ident, team):
        """The glove and helmet colours the game has now for the outfit picked in the window."""
        key = f'{way}:{ident}:{team}'
        with self.lock:
            opened, turn = self.now['open'], self.turn
        if not opened:
            return None
        self._set(gear={'for': key, 'now': None, 'error': ''})

        def run():
            suite = self.ctl.parts['suite']
            found = {'for': key, 'now': None, 'error': ''}
            try:
                game = suite.jersey_game
                if game is None:
                    raise SuiteError(MSG_READ, 'unread')
                suite._ensure_oodle_job()
                got = newjersey_kit.present(game, engine.gear_outfit(suite, game, str(way), str(ident), team))
                found['now'] = {what: got[what] for what in ('gloves', 'helmet')}
            except (SuiteError, OSError) as err:
                found['error'] = str(err)
            except Exception:                       # the window must never wait for ever
                self.ctl.host.log('Gloves and helmet: the colours could not be read.')
                found['error'] = 'The colours of this outfit could not be read.'
            with self.lock:
                wanted = turn == self.turn and (self.now['gear'] or {}).get('for') == key
            if wanted:
                self._set(gear=found)
        threading.Thread(target=run, name='new-jersey-gear', daemon=True).start()
        return None

    def apply(self):
        """Do what the last check showed. The engine looks again whether anything changed since. A second press while the first
        runs finds no plan: it would undo the first (REVIEW-B B01)."""
        with self.lock:
            plan, self.plan, turn = self.plan, None, self.turn
        if plan is None:
            return {'error': engine.MSG_PLAN_OLD}
        answer = engine.apply(self.ctl.parts['suite'], plan)
        if answer:
            with self.lock:
                if turn == self.turn:
                    self.plan = plan                    # refused: the same plan may be pressed again
            self._set(error=answer['error'])
            return answer
        self.close()
        self.ctl.parts['drafts'].close()
        return None
