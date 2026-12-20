"""Derived overall: our own approximation of a player's overall from his card attributes (plan item ovr-from-attributes).

The game stores overall as its own number and never recalculates it. These weights are OUR OWN least-squares coefficients,
fitted per position on the attributes of NHL players in a test roster (non-negative, so raising an attribute never lowers the
result). They are an approximation: against the stored overall the typical error is about 1 point and 1 in 100 players is
5+ off (see docs/ovr-fit-report.md). Because of that, existing players keep their stored overall; an attribute edit only
moves it by the change in the derived value (apply_delta), and warnings compare stored vs derived (check_ovr).
Regenerate with scripts/fit_ovr.py; never paste EA's own tables here.
"""

MIN_OVR, MAX_OVR = 40, 99
SOFT_WARN, LOUD_WARN = 5, 10          # |stored or typed overall - derived| thresholds, from the cross-validated error spread

# position -> (intercept, {attribute: weight}); attributes not listed have weight 0
WEIGHTS = {
    'C': (-29.4915, {'balance': 0.0866, 'bodyChecking': 0.0129, 'defensiveAwareness': 0.1885, 'offensiveAwareness': 0.3226, 'passing': 0.0054, 'poise': 0.2674, 'puckControl': 0.1538, 'shotBlocking': 0.0744, 'slapshotAccuracy': 0.196, 'strength': 0.0149}),
    'LW': (-24.8399, {'bodyChecking': 0.0085, 'defensiveAwareness': 0.1679, 'offensiveAwareness': 0.3591, 'passing': 0.1476, 'poise': 0.1645, 'puckControl': 0.0581, 'slapshotAccuracy': 0.1982, 'strength': 0.1526}),
    'RW': (-36.7957, {'defensiveAwareness': 0.029, 'deking': 0.0739, 'offensiveAwareness': 0.3279, 'passing': 0.1829, 'poise': 0.1784, 'puckControl': 0.0216, 'shotBlocking': 0.1355, 'slapshotAccuracy': 0.25, 'strength': 0.1291, 'wristshotAccuracy': 0.0737}),
    'LD': (-32.2077, {'balance': 0.0708, 'bodyChecking': 0.088, 'defensiveAwareness': 0.5926, 'offensiveAwareness': 0.1649, 'passing': 0.1346, 'poise': 0.1355, 'puckControl': 0.0174, 'slapshotAccuracy': 0.1472}),
    'RD': (-34.2431, {'bodyChecking': 0.1515, 'defensiveAwareness': 0.5887, 'endurance': 0.0298, 'offensiveAwareness': 0.1392, 'poise': 0.1985, 'puckControl': 0.1615, 'slapshotAccuracy': 0.0014, 'strength': 0.0101, 'wristshotAccuracy': 0.0965}),
    'G': (-45.5814, {'aggressiveness': 0.0329, 'angles': 0.0725, 'breakaway': 0.0376, 'fiveHole': 0.1351, 'glovesideHigh': 0.2188, 'glovesideLow': 0.1943, 'poise': 0.0506, 'reboundControl': 0.2056, 'shotRecover': 0.05, 'sticksideHigh': 0.0847, 'sticksideLow': 0.3244, 'vision': 0.0857}),
}

def _clamp(v): return max(MIN_OVR, min(MAX_OVR, int(round(v))))

def derive_raw(pos, attrs):
    """Unclamped derived value (float) for a position code (C, LW, RW, LD, RD, G) and a {attribute: value} dict."""
    if pos not in WEIGHTS: raise ValueError('no derived overall for position %r' % (pos,))
    bias, w = WEIGHTS[pos]
    return bias + sum(x * attrs.get(k, 0) for k, x in w.items())

def derive_ovr(kind, pos, attrs):
    """Derived overall, clamped to 40-99. `kind` is 'G' for goalies, anything else for skaters."""
    if (kind == 'G') != (pos == 'G'): raise ValueError('position %s does not match player type %s' % (pos, kind))
    return _clamp(derive_raw(pos, attrs))

def apply_delta(old_ovr, pos, old_attrs, new_attrs):
    """New stored overall after an attribute edit: old overall moved by the change in the derived value (existing players keep
    their own number; only the edit's effect is added). Clamped to 40-99."""
    return _clamp(old_ovr + derive_raw(pos, new_attrs) - derive_raw(pos, old_attrs))

def check_ovr(kind, pos, ovr, attrs):
    """Non-blocking warning when `ovr` is far from the derived value, else None -> {'level': 'soft'|'loud', 'derived', 'diff', 'message'}."""
    der = derive_ovr(kind, pos, attrs); diff = ovr - der; a = abs(diff)
    if a < SOFT_WARN: return None
    level = 'loud' if a >= LOUD_WARN else 'soft'
    word = 'much higher' if diff > 0 else 'much lower'
    msg = ('Overall %d is %s than the attributes suggest (about %d). The attributes look %s than the overall. '
           'This estimate is our own approximation of the real formula, so small differences are normal.' %
           (ovr, word, der, 'weaker' if diff > 0 else 'stronger'))
    return {'level': level, 'derived': der, 'diff': diff, 'message': msg}
