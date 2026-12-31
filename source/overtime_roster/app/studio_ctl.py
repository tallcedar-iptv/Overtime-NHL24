"""The Jersey Studio's calls (web/js/tabs/jersey-studio.js, on the Suite's Jerseys page): keep designs, take in pictures, and hand a finished
one to Tools, Drafts. Nothing here writes the game."""
import base64
import binascii

from . import jersey_studio as js, suite_jerseys
from .registry import Part
from .suite_common import SuiteError

LARGEST_PNG = 24_000_000
KINDS = ('Pictures (*.png;*.jpg;*.jpeg;*.bmp;*.tga;*.dds)', 'All files (*.*)')
MSG_READY = 'Saved as a draft. Look through it and press Use these.'


def _png(text):
    if not isinstance(text, str) or len(text) > LARGEST_PNG:
        raise SuiteError(js.MSG_FINAL, 'jersey_final')
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise SuiteError(js.MSG_FINAL, 'jersey_final') from None


class StudioCtl(Part):
    CALLS = {'studio_load': 'load', 'studio_save': 'save', 'studio_delete': 'delete', 'studio_picture': 'picture', 'studio_use': 'use'}
    SLICES = {'studio': 'view'}

    def view(self):
        return {'designs': [{'name': n, 'make': m} for n, m, _when in js.names()], 'busy': bool(self.ctl.busy)}

    def _try(self, work):
        try:
            return work()
        except (SuiteError, OSError) as err:
            return {'error': str(err)}

    def load(self, name):
        return self._try(lambda: {'design': js.load(name), 'pictures': js.pictures(name)})

    def save(self, name, design):
        def work():
            js.save(name, design)
            self.ctl.changed('studio')
            return {'saved': name}
        return self._try(work)

    def delete(self, name):
        """The page asked first."""
        def work():
            js.delete(name)
            self.ctl.changed('studio')
            return {}
        return self._try(work)

    def picture(self, name, path=''):
        """Take a picture of the player into the design. {'type': True} where Windows shows no file window."""
        path = path or self.ctl.host.pick(False, '', KINDS)
        if path is None:
            return {'type': True}
        if not path:
            return {'cancelled': True}
        return self._try(lambda: {'file': js.add_picture(name, str(path).strip().strip('"')), 'pictures': js.pictures(name)})

    def use(self, name, look, pic, painted, replaced):
        """The finished pictures of one look for the jersey with this picture key: a draft, opened in the Drafts window."""
        c, suite = self.ctl, self.ctl.parts['suite']
        found = suite.jersey_model_source(str(pic))
        if found is None:
            return {'error': "The game's jerseys changed. Read them again."}
        if look not in ('home', 'away', 'third') or not isinstance(painted, dict) or not isinstance(replaced, list):
            return {'error': js.MSG_FINAL}
        root, index, slot, key = found
        try:
            design = js.load(name)
            if design['make'] != js.make_of(slot):
                name_of = suite_jerseys.MAKE_NAMES.get       # Reebok, not rbk
                raise SuiteError(f"This design is for {name_of(design['make'], design['make'])} jerseys, and the picked one is "
                                 f"{name_of(js.make_of(slot), js.make_of(slot))}.", 'jersey_make')
            made = {k: _png(painted[k]) if painted.get(k) else None for k in ('base', 'colour', 'font', 'pant', 'sock', 'fontCloser')}
            places = painted.get('places') if isinstance(painted.get('places'), dict) else None
        except SuiteError as err:
            return {'error': str(err)}

        def work():
            try:
                design = js.load(name)                  # for its pants, socks and helmet
            except SuiteError:
                design = None
            return js.finish(root, index, key, slot, name, look, made, replaced, c.parts['design']._version(), design, places=places)

        def done(draft):
            c.say(MSG_READY, 'good')
            c.parts['drafts'].look()
            c.parts['drafts'].open()
            c.parts['drafts'].pick(f'design:{draft}')
        return suite._job('design', 'Making the pictures of the jersey…', work, done)
