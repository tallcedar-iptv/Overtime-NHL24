"""X-Factor ability data: names, tiers and plain-English descriptions (issue #14).

Loads data/xfactors.json (a list of {code, name, tier, applies_to, description,
source_note} entries written in our own words - see DATA_POLICY.md "Original
Descriptions & Research") into a code -> entry map. The UI asks for one entry by
code (meta payload + tooltips); codes the table does not know about get a
fallback entry instead of an error, so the UI never breaks on a code the game
may hold (scripts/dump_xfactors.py detects such codes in a save).
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE
DATA = os.path.join(ROOT, 'data', 'xfactors.json')

TIER = ('X-Factor', 'Superstar')
APPLIES = ('skater', 'goalie')


def _load():
    with open(DATA, encoding='utf8') as f:
        entries = json.load(f)
    out = {}
    for e in entries:
        c = int(e['code'])
        if c in out:
            raise ValueError('duplicate code %d in %s' % (c, DATA))
        out[c] = e
    return out


_CACHE = None


def catalog():
    """code -> entry dict (loaded once, shared)."""
    global _CACHE
    if _CACHE is None:
        _CACHE = _load()
    return _CACHE


def info(code):
    """Entry for a known code, or None."""
    try:
        return catalog().get(int(code))
    except (TypeError, ValueError):
        return None


def unknown(code):
    """Fallback entry for a code the table does not know (issue #14: never an error)."""
    n = int(code)
    return {'code': n, 'name': 'Unknown ability (code %d)' % n, 'tier': 'X-Factor', 'applies_to': 'unknown',
            'description': 'This code is not in the tool\'s X-Factor table (data/xfactors.json). It may be an ability '
                           'the game can hold that is not catalogued yet - run scripts/dump_xfactors.py on a save that '
                           'holds it and add the code to the table.',
            'source_note': 'Fallback entry, not part of data/xfactors.json.'}


def entry(code):
    """Entry for a code, falling back to unknown() when the table has no such code."""
    return info(code) or unknown(code)


def meta_payload():
    """code (string) -> {name, tier, applies_to, description} for /api/meta.xf_info."""
    return {str(c): {'name': e['name'], 'tier': e['tier'], 'applies_to': e['applies_to'], 'description': e['description']}
            for c, e in sorted(catalog().items())}
