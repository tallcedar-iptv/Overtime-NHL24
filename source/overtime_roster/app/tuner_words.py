"""Plain names for tuning settings, and the other words a player may type for them.

NAMES holds only settings whose meaning is known well enough: the game's own description says it, somebody changed it and
played, or the name in the code is plain. {name in the game's code: (plain name, other words, what is known)}. Sources: The Ice
House's list of 22 December 2026, Sonku's NHL 24 notes in Hockey Modding Suite (values tried there in groups, not one by one), and
our own tests. A setting that is not here keeps the game's words."""

NAMES = {
    # skating
    'gSkateModelMaxSpeed': ('Top skating speed', 'fast slow pace max speed skaters', 'Everyone. Tried in the game: 0.12 is skating in cement, 0.35 is far too fast.'),
    'gSpeedBoostForTopSpeed': ('Speed burst top speed', 'boost sprint hustle fast', ''),
    'gPokeTopSpeedClampMultiplier': ('Top speed while poking', 'defensive skill stick poke check slow sand', 'Higher slows a poking player less. 0.9 played well with other changes, in Hockey Modding Suite.'),
    'gPokeFacingIncrementRatio': ('Turning while poking', 'defensive skill stick poke check turn rate', '0.15 played well with other changes, in Hockey Modding Suite.'),
    'gPokeLungeFacingIncrementRatio': ('Turning during a lunging poke', 'poke check lunge turn rate', '0.15 played well with other changes, in Hockey Modding Suite.'),
    'gProtectPuckMaxForwardAccelControl': ('Speeding up while protecting the puck', 'protect puck acceleration shield', '0.65 played well with other changes, in Hockey Modding Suite.'),
    'gAccelSpeedEffectMin': ('First-stride push', 'first stride quick start explosive acceleration', 'A guess from its name, not tried in the game. The Ice House uses 0.36.'),
    'gSpeedBoostEnergyMaxAccelScale': ('Burst kick', 'speed burst boost acceleration', 'A guess from its name, not tried in the game. The Ice House uses 60%, so 0.6.'),
    # puck
    'gPickupStickRadius': ('Stick reach for a loose puck', 'stick length pickup magnet distance feet', 'In feet. The Ice House uses 0.55.'),
    'gPickupSkateRadius': ('Skate reach for a loose puck', 'foot feet kick pickup magnet distance', 'In feet. The Ice House uses 1.8.'),
    'gPickupGloveRadius': ('Glove reach for the puck', 'hand catch pickup magnet distance', 'In feet.'),
    'gAlwaysPickupPuckSpeed': ('Puck always picked up under this speed', 'auto automatic pickup magnet mph pass reception', 'In mph. The Ice House uses 22.'),
    'gAddDefensiveInterceptionError': ('Defenders can miss an interception', 'pass passing lane block intercept', 'Off stops passes going through defenders in the lane.'),
    # computer players
    'gNeutralZoneEffort': ('Neutral zone effort', 'cpu ai computer backcheck hustle lazy', 'The Ice House uses 0.85.'),
    'gGuardingActionEffort': ("Computer's effort when guarding you", 'cpu ai computer defense defence guarding guard shadow pressure', 'The Ice House uses 0.95.'),
    'gCPU_RepeatedHooksGetDisciplineCheck': ("Computer's repeated hooks depend on discipline", 'cpu ai penalty penalties hooking', 'On: fewer pointless penalties.'),
    # shooting
    'gGlobalShotErrorScale': ('Shot error, all shots', 'shooting accuracy aim miss wild accurate', 'Higher means fewer pinpoint shots.'),
    'gSlapShotPowerScale': ('Slap shot power', 'shooting hard speed slapper clapper', ''),
    'gBackhandShotAccuracyMultiplier': ('Backhand shot accuracy', 'shooting aim', ''),
    'gBackhandShotPowerMultiplier': ('Backhand shot power', 'shooting hard speed', ''),
    # hitting
    'gPreContactMotionMaxSpeedPosDelta': ('Lunge into a hit', 'body check checking speed burst one button', 'Lower means less lunging. 0.035 played well with other changes, in Hockey Modding Suite.'),
    'gPreContactMotionMaxAngleAdjust': ('Hits steer toward their target', 'body check checking homing aim', '0.15 played well with other changes, in Hockey Modding Suite.'),
    'gCheckPreContactMotionCollisionRadius': ('Distance where a hit starts aiming', 'body check checking range reach', '0.3 played well with other changes, in Hockey Modding Suite.'),
    'gPlayerClassMinHitMagnitudeForKnockedOffPuck': ('Bump needed to knock the puck loose', 'body check hit hitting lose puck contact', 'Lower needs less. 0.05 played well with other changes, in Hockey Modding Suite.'),
    # goalies
    'gGoalieFatigueBaseEnergyReductionOnSaveAttemptCPU': ("Goalie energy lost per save, computer's", 'tired fatigue stamina goaltender cpu ai', 'The Ice House uses 15.'),
    'gGoalieFatigueBaseEnergyReductionOnSaveAttemptHuman': ('Goalie energy lost per save, yours', 'tired fatigue stamina goaltender human user', 'The Ice House uses 15.'),
    'gGoalieMaxChallengeFeetAggressiveGoalie': ('Farthest an aggressive goalie comes out', 'goaltender challenge depth crease distance', 'In feet. The Ice House uses 9.5.'),
    'gGoalieMedMatCoefRest': ('Goalie pad bounce', 'rebound rebounds goaltender pads', 'Probably the one The Ice House sets to 0.35.'),
    # penalties and rules
    'gPenaltyChancePoke': ('Penalty chance, poke check', 'trip tripping calls referee ref', 'Lower means fewer tripping calls. 0.75 played well with other changes, in Hockey Modding Suite.'),
    'gAllowStumbleInterferenceOnIncidental': ('Interference called on accidental bumps', 'penalty penalties calls referee ref', ''),
    'gDoubleMinorChanceOnHighStick': ('Double minor chance, high stick', 'penalty four minutes blood calls referee ref', ''),
    # tiredness
    'gEnergyDecRateFromAccel_General': ('Energy cost of speeding up', 'tired fatigue stamina skating acceleration', ''),
    'gBenchEnergyIncScale_General': ('Rest gained on the bench', 'tired fatigue stamina recovery line change energy', ''),
    # the rink
    'gGlassBreakCheckProbability': ('Glass breaks from a hit', 'shatter boards chance often', '0.01 played well with other changes, in Hockey Modding Suite.'),
    'gGlassBreakPuckProbability': ('Glass breaks from a puck', 'shatter shot chance often', '0.02 played well with other changes, in Hockey Modding Suite.'),
    'gFaceoffDropPuckTimescale': ('Faceoff puck drop speed', 'draw slow motion time', ''),
}

# A typed word also finds these. One direction only: "reach" finds "radius", while "radius" finds only itself.
ALSO = {
    'reach': ('radius', 'extend'), 'goaltender': ('goalie',), 'goalkeeper': ('goalie',), 'tender': ('goalie',), 'computer': ('cpu',),
    'tired': ('fatigue', 'energy', 'stamina'), 'tiredness': ('fatigue', 'energy'), 'stamina': ('energy', 'fatigue'), 'fatigue': ('energy',),
    'hit': ('check', 'collision'), 'hits': ('hit', 'check'), 'hitting': ('hit', 'check'), 'bodycheck': ('hit', 'check'), 'skating': ('skate', 'skater'),
    'turning': ('turn', 'agility'), 'acceleration': ('accel',), 'burst': ('boost', 'hustle'), 'sprint': ('hustle', 'boost'), 'hustle': ('burst',),
    'stride': ('accel', 'push'), 'push': ('accel',), 'kick': ('push', 'boost'), 'shooting': ('shot',), 'shots': ('shot',), 'slapper': ('slap',), 'wrister': ('wrist',),
    'passing': ('pass',), 'passes': ('pass',), 'penalties': ('penalty',), 'rebounds': ('rebound',), 'bounce': ('coef', 'restitution', 'rebound'),
    'magnet': ('pickup', 'warp'), 'pickup': ('pick up',), 'deke': ('dangle',), 'dangle': ('deke',), 'fighting': ('fight',), 'faceoffs': ('faceoff',), 'draw': ('faceoff',),
    'defence': ('defense',), 'backcheck': ('neutral zone', 'effort'), 'slow': ('speed',), 'fast': ('speed',), 'strength': ('power', 'force'),
}


def spelled(word):
    """The texts a typed word is looked for as."""
    one = word[:-1] if len(word) > 4 and word.endswith('s') and not word.endswith('ss') else word      # goalies: goalie
    return tuple(dict.fromkeys((word, *ALSO.get(word, ()), one, *ALSO.get(one, ()))))
