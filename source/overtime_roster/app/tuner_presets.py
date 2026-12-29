"""Ready-made tunings: small groups of settings that go into the page's changes together.

(id, name, by, what it is for, {name in the game's code: value}). The values and what they fix come from Sonku's NHL 24 notes in
Hockey Modding Suite (each group was played as a whole there, not one setting at a time) and from The Ice House's list of
22 December 2026. Groups do not share a setting, so any of them can be on together."""

PRESETS = (
    ('hitting', 'Hits without the lunge', 'Sonku', 'No speed burst into a hit, less homing in on the target, and loose pucks after fewer bumps.', {
        'gPreContactMotionMaxSpeedPosDelta': 0.035, 'gPreContactMotionMaxAngleAdjust': 0.15, 'gPreContactMotionMaxCheckSpeed': 0.25,
        'gCheckPreContactMotionCollisionRadius': 0.3, 'gMinSpeedForTier2Miss': 0.35, 'gMinSpeedForTier3Miss': 0.4,
        'gPlayerClassMinHitMagnitudeForKnockedOffPuck': 0.05}),
    ('poking', 'Freer skating on defense', 'Sonku', 'You keep more speed and turning while you poke, and get away faster while protecting the puck.', {
        'gPokeTopSpeedClampMultiplier': 0.9, 'gPokeFacingIncrementRatio': 0.15, 'gPokeLungeFacingIncrementRatio': 0.15,
        'gPokeExtendedForwardAccControl': 0.95, 'gPokeExtendedLateralAccControl': 0.95, 'gPokeExtendedSidewaysForwardAccControl': 0.95,
        'gPokeExtendedSidewaysLateralAccControl': 0.95, 'gProtectPuckMaxForwardAccelControl': 0.65}),
    ('penalties', 'Fairer penalties', 'Sonku', 'Fewer tripping calls for pokes, none for accidental bumps, and fewer pointless hooks by the computer.', {
        'gPenaltyChancePoke': 0.75, 'gCPU_RepeatedHooksGetDisciplineCheck': 1, 'gAllowStumbleInterferenceOnIncidental': 0}),
    ('glass', 'Glass and interceptions', 'Sonku', 'The glass breaks far less often, and passes no longer slip through a defender in the lane.', {
        'gGlassBreakCheckProbability': 0.01, 'gGlassBreakPuckProbability': 0.02, 'gAddDefensiveInterceptionError': 0}),
    ('icehouse', 'Looser puck, fresher goalies', 'The Ice House', 'Shorter reach for loose pucks, more effort in the neutral zone, and goalies that tire less and come out farther.', {
        'gNeutralZoneEffort': 0.85, 'gGuardingActionEffort': 0.95, 'gPickupStickRadius': 0.55, 'gPickupSkateRadius': 1.8, 'gAlwaysPickupPuckSpeed': 22,
        'gGoalieFatigueBaseEnergyReductionOnSaveAttemptCPU': 15, 'gGoalieFatigueBaseEnergyReductionOnSaveAttemptHuman': 15,
        'gGoalieMaxChallengeFeetAggressiveGoalie': 9.5}),
)
