"""STAND-IN for the texture catalog (branch claude/tex-catalog owns this file: take theirs when merging).

It keeps the contract's names with very rough rules, enough to run and look at the Textures page.
"""
import hashlib

from . import suite_texture

_CATS = (('logos', 'Team logos', ('logo',)),
         ('gear', 'Jerseys and gear', ('character/skater',)),
         ('arenas', 'Arenas and ice', ('worlds/rink', 'worlds/stadiums', 'worlds/surfacing', 'worlds/textures')),
         ('boards', 'Scoreboards and boards', ('scoreboard', 'powerring', 'dashers')),
         ('menus', 'Menus', ('ui/',)),
         ('crowd', 'Crowd and mascots', ('crowd', 'mascot')))
_LABELS = dict([(c, n) for c, n, _ in _CATS] + [('other', 'Other')])
_NHL = ('anaheim arizona boston buffalo calgary carolina chicago colorado columbus dallas detroit edmonton florida '
        'losangeles minnesota montreal nashville newjersey nyislanders nyrangers ottawa philadelphia pittsburgh '
        'sanjose seattle stlouis tampabay toronto vancouver vegas washington winnipeg').split()
_MAPS = ('_normal', '_coeff', '_mask', '_rough', '_roughness', '_ao')


def key(slot):
    return hashlib.sha1(slot.encode('utf-8')).hexdigest()[:16]


def classify(slot):
    low = slot.lower()
    cat = next((c for c, _, marks in _CATS if any(m in low for m in marks)), 'other')
    parts = low.split('/')
    team = next((t for t in _NHL if t in parts or f'_{t}_' in parts[-1]), '')
    leaf = parts[-1]
    part = 'map' if leaf.endswith(_MAPS) else 'main'
    group = parts[2] if len(parts) > 3 else ''
    words = leaf[:-6] if leaf.endswith('_color') else leaf
    return {'cat': cat, 'group': group, 'team': team, 'label': words.replace('_', ' ').capitalize(), 'part': part}


def _team_label(team):
    return 'Utah' if team == 'arizona' else team.capitalize()


class Catalog:
    def __init__(self, rows):
        self.rows = [dict(r, key=key(r['slot']), **classify(r['slot'])) for r in rows]
        self._by_key = None

    def by_key(self, wanted):
        if self._by_key is None:
            self._by_key = {r['key']: r for r in self.rows}
        return self._by_key.get(wanted)

    def _match(self, cat='', group='', team='', text='', maps=False):
        rows = [r for r in self.rows if (maps or r['part'] == 'main') and (not cat or r['cat'] == cat)
                and (not group or r['group'] == group) and (not team or r['team'] == team)]
        if text.strip():
            rows = suite_texture.search_slots(rows, text, limit=max(1, len(rows)))['rows']
        return rows

    def query(self, cat='', group='', team='', text='', maps=False, offset=0, limit=60):
        rows = self._match(cat, group, team, text, maps)
        return {'rows': rows[offset:offset + limit], 'total': len(rows)}

    def facets(self, cat='', group='', team='', text='', maps=False):
        def count(rows, field):
            out = {}
            for r in rows:
                out[r[field]] = out.get(r[field], 0) + 1
            return out
        cats = count(self._match('', '', team, text, maps), 'cat')
        groups = count(self._match(cat, '', team, text, maps), 'group') if cat else {}
        teams = count(self._match(cat, group, '', text, maps), 'team')
        return {'cats': [{'id': c, 'label': n, 'count': cats[c]} for c, n in _LABELS.items() if cats.get(c)],
                'groups': [{'id': g, 'label': g.replace('_', ' ').capitalize(), 'count': n}
                           for g, n in sorted(groups.items()) if g],
                'teams': [{'id': t, 'label': _team_label(t), 'count': teams[t]} for t in _NHL if teams.get(t)]}
