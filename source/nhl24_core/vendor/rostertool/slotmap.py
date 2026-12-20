"""Decoded meaning of the roster's slot columns (found by moving the columns of one team between players and reading the game's
own line screens: power play, penalty kill, 3 on 3, 4 on 4, extra attacker, shootout). Do not edit by hand.

MODES: list of (key, label, slot names, column tags in slot order). Slot order is the order the game draws them.
G_TAGS: the goalie columns (starter, backup). OTHER_TAGS: columns no game screen shows; they stay with whoever holds them."""

MODES = [
    ('EVF', 'Even strength: forwards', ['L1LW', 'L1C', 'L1RW', 'L2LW', 'L2C', 'L2RW', 'L3LW', 'L3C', 'L3RW', 'L4LW', 'L4C', 'L4RW'],
     ['XvAa', 'PKtc', 'vifp', 'ZhGP', 'EfuP', 'xsdA', 'YTkI', 'NELC', 'wGbT', 'VUOp', 'CRxl', 'Bhxm']),
    ('EVD', 'Even strength: defence', ['P1LD', 'P1RD', 'P2LD', 'P2RD', 'P3LD', 'P3RD'],
     ['rNpo', 'bASb', 'tDvB', 'dOQO', 'spxS', 'ccmJ']),
    ('PP1', 'Power play, line 1', ['C', 'LD', 'LW', 'RW', 'RD'],
     ['OIYo', 'VcSp', 'tefb', 'RTAo', 'pRpa']),
    ('PP2', 'Power play, line 2', ['C', 'LD', 'LW', 'RW', 'RD'],
     ['dpTD', 'TSQI', 'rQdG', 'PdGJ', 'nfvH']),
    ('PP4A', '4-man power play, line 1', ['C', 'LW', 'RD', 'LD'],
     ['WkPp', 'bkMF', 'XLGE', 'zWBX']),
    ('PP4B', '4-man power play, line 2', ['C', 'LW', 'RD', 'LD'],
     ['BNoy', 'dauA', 'ZVcB', 'BIja']),
    ('PK1', 'Penalty kill, line 1', ['C', 'LW', 'LD', 'RD'],
     ['NgRa', 'KVWB', 'injb', 'iaAA']),
    ('PK2', 'Penalty kill, line 2', ['C', 'LW', 'LD', 'RD'],
     ['mxmt', 'MLME', 'kZZW', 'kkGF']),
    ('PK3', 'Penalty kill, line 3', ['C', 'LW', 'LD', 'RD'],
     ['vmXE', 'Nxuj', 'lLjh', 'lyYi']),
    ('PM1', '3-man penalty kill, line 1', ['C', 'LD', 'RD'],
     ['EDNb', 'MTrr', 'wGQk']),
    ('PM2', '3-man penalty kill, line 2', ['C', 'LD', 'RD'],
     ['PKOo', 'KFtG', 'uQSV']),
    ('PM3', '3-man penalty kill, line 3', ['C', 'LD', 'RD'],
     ['GlfB', 'Lrrx', 'vesS']),
    ('V41', '4 on 4, line 1', ['LW', 'C', 'LD', 'RD'],
     ['wXQZ', 'CDhV', 'Qldr', 'UYCY']),
    ('V42', '4 on 4, line 2', ['LW', 'C', 'LD', 'RD'],
     ['uJSM', 'Ruai', 'ObfC', 'SmEN']),
    ('V43', '4 on 4, line 3', ['LW', 'C', 'LD', 'RD'],
     ['vvsL', 'oZLv', 'PNhR', 'TAeK']),
    ('V31', '3 on 3, line 1', ['LW', 'C', 'RD'],
     ['uFpH', 'jEdk', 'asWI']),
    ('V32', '3 on 3, line 2', ['LW', 'C', 'RD'],
     ['wvvm', 'MpCv', 'cGMd']),
    ('V33', '3 on 3, line 3', ['LW', 'C', 'RD'],
     ['xhlh', 'puTG', 'dUuu']),
    ('XA', 'Extra attacker', ['1', '2'],
     ['ycNs', 'zlku']),
    ('SO', 'Shootout order', ['1', '2', '3', '4', '5'],
     ['RMUX', 'UVxp', 'vOBv', 'JykA', 'SxAu']),
]
G_TAGS = ('fGPW', 'yzmI')
OTHER_TAGS = ('GobF', 'WLFw', 'bxyH', 'oigE', 'qxQe', 'tbJa', 'wVhZ')
