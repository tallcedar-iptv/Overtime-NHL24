# NHL 24 strategies: what each field is, and how sure that is

Code: `nhl24_core/strategy.py`. The tables are `EeYo` (exhibitionteamstrategies: the NHL's 32 teams are keys 0-31, key = team
number - 1) and `IEZE` (customteamstrategies: keys 400-521). Both have the same 183 fields. NHL 19 had 73.

## What was looked at

1. **NHL 19's schema** (`nhl_game-meta.xml` from the user's own NHL 19 files) gives tag, name and bits of every NHL 19 field.
2. **The values** of the 527 `EeYo` rows of `RosterCustom1` (v1.0.1), a slot NHL 24 wrote itself, against the 423 rows of the NHL 19
   roster `nhl19_RC0`, team by team.
3. **Plain text in the user's `eboot.bin`** (read only): the list of the table's field names NHL 24's code asks for
   (at 0x9346…), the names of the menu's items, and lists of the choice words.
4. The NHL 24 schema file itself (`gamemodes/database/t3db/nhl_game-meta.xml`) was **not** read. It is inside the Frostbite
   archives. Those are Oodle-packed, and the loose-file archive (`initfs_Gen4b`) is marked encrypted, so this stopped there.

Nobody has compared any of this with NHL 24's own Edit Strategies screen. That is the one check still worth doing.

**Confidence.** *Proven*: the tag has a name in NHL 19's schema, NHL 24's code asks for that name, and the NHL teams hold the same
values in both games. *Likely*: one step of reasoning is not backed by a second source. *Unknown*: not shown in the app.

## The fields that are shown

NHL 24 kept 64 of NHL 19's 73 tags. "Same" is how many of the 31 NHL teams NHL 19 had hold the same value in NHL 24.

| Field | Tag | Bits (19 -> 24) | Range | Same | Confidence |
|---|---|---|---|---|---|
| `oz_forecheck` Forecheck | RBGh | 3 -> 2 | 0-3 | 30 | proven |
| `nz_forecheck` Neutral Zone | uAeC | 3 -> 2 | 0-3 | 31 | proven |
| `trap_forecheck_bias` | asrd | 3 -> 3 | 0-6 | all teams 3 in both | proven |
| `opressure` Offensive Pressure | TTVS | 3 -> 3 | 0-4 | 31 | proven |
| `dpressure` Defensive Pressure | xKvv | 3 -> 3 | 0-4 | 31 | proven |
| `defense` Defensive Strategy | rKer | 3 -> 2 | 0-2 | 2, see below | **likely** |
| `breakout_control` Control Breakout | bMye | 3 -> 2 | 0-2 | hardly varies | **likely** |
| `breakout_quick` Quick Breakout | YpMo | 3 -> 2 | 0-2 | hardly varies | **likely** |
| `offense1`-`4` Line Offence | eRIF LIlj ALBZ CPwO | 3 -> 2 | 0-2 | 31 each | proven |
| `forwardN_bias1` Carry/Dump | CaPK TypP RNez cCAZ | 4 -> 4 | 0-10 | 30 each | proven |
| `forwardN_bias3` Cycle/Shoot | IYiC NMIj PPzP CQJx | 4 -> 4 | 0-10 | all teams 5 in both | proven |
| `forwardN_bias4` Efficiency/Energy | GcXB rARc BbGY kgEy | 4 -> 4 | 0-10 | 30, 31, 30, 31 | proven |
| `forwardN_bias5` Don't Block/Block | Jfbj YDBq KYqG fjUw | 4 -> 4 | 0-10 | 31, 31, 29, 30 | proven |
| `forwardN_bias2` | TTSs OHMx QUDF ZLFn | 4 -> 4 | 0-10 | 30 each | **likely**: the tag is proven, but the game has no word for it |
| `defenseN_bias1` Hold Line/Pinch | KhBQ bFXp ZWQF | 4 -> 4 | 0-10 | 29, 29, 30 | proven |
| `defenseN_bias2` Cycle/Shoot | LocO GwSz IPNb | 4 -> 4 | 0-10 | 30 each | proven |

The other 376 teams both games have agree less: 339-358 of them on each slider, 343 on Neutral Zone, but only 189-283 on Forecheck,
the two pressures and the line offences. EA gave many leagues' teams new values there; the values stay inside the same ranges.

`eboot.bin` names the biases too: `Forward1Bias1CarryDump`, `Forward1Bias3CycleShoot`, `Forward1Bias4EfficiencyEnergy`,
`Forward1Bias5DontBlockBlock`, `Defense1Bias1HoldLinePinch`, `Defense1Bias2CycleShoot`, and a bare `Forward1Bias2`.

The choice words stand in `eboot.bin` in one list, in NHL 19's order: Defend Lead ... All Out Attack; Overload, Crash the Net,
Behind the Net; Protect Net ... High Pressure; 1-2-2 Passive, 2-3, Weak Side Lock, 1-2-2 Aggressive; 1-3-1, 1-4, 1-2-2 Red, 1-2-2 Blue;
Strong Side Slant, Blue to Blue, Three High; Five Back, Single Swing, Center Lane, Cowboy Cut; Close Support, Stay Wide, Leave Zone
Early. With the same order and the same values for the NHL teams, the proven choices keep NHL 19's words.

### Defensive Strategy is renumbered

Every other old field of the NHL teams is as it was in NHL 19. This one is not: 29 of 31 teams follow one rule,

| NHL 19 | NHL 24 | teams |
|---|---|---|
| 1 Staggered | 0 | 12 |
| 2 Tight Point | 1 | 9 |
| 0 Collapsing | 2 | 8 |

(the other two kept their number). Changing 29 teams by hand in that pattern is not plausible; a renumbered list is. So the app says
0 = Staggered, 1 = Tight Point, 2 = Collapsing. Against it: `eboot.bin`'s word list still starts with Collapsing. If the game's screen
shows Collapsing for a team with 0, the three words in `strategy.py` must go back to NHL 19's order.

## The new fields: 119 names, 119 tags, no key between them

NHL 24 dropped `pk`, `pp`, `breakout_pp` and the six `team_bias`. `eboot.bin` lists 119 new names; the save has 119 new tags. The tags
do not come from the names by any common hash (240 hash functions tried in several spellings), and the fields stand in the record in
the order of their tags, which says nothing about names. What is left is counting: names and tags fall into groups by width, default and
variety, and the groups match **exactly**:

| Names | How many | Tags with | How many |
|---|---|---|---|
| `pp_N_ff_*` (5 places at a face-off) | 10 | 3 bits, the same for all 527 teams, each of 0-4 twice | 10 |
| `pk4/pk3/pp4_*_ff_*`, `start_fwd`, `start_def` | 31 | 2 bits, the same for all teams: 10 zeros, 8 ones, 8 twos, 5 threes, as 5 x {0,1,2,3} + 3 x {0,1,2} + 2 zeros gives | 31 |
| `*_carrydump` | 4 | 4 bits, 5 outside the NHL | 4 |
| `pp_N_opressure`, `pp4_N_opressure` | 4 | 3 bits, 2 outside the NHL (2 = Standard), values to 4 | 4 |
| `pp_N_carrier / distributor / finisher` | 6 | 3 bits, values to 4, defaults 3, 1, 0 in pairs; one role is never the same man as the other two | 6 |
| `pp4_N_carrier / distributor / finisher` | 6 | 2 bits, values to 3, defaults 3, 1, 0 in pairs, the same rule | 6 |
| `pp_N_breakout`, `pp4_N_breakout` (4 words) | 4 | the only other 2-bit tags that reach 3 in the NHL (two reach it once) | 4 |
| `*_ff` (face-off formation) | 20 | 2 bits, default 0, 22-24 NHL teams at 0 and the rest mostly 1 | 20 |
| `*_form` (20), `*_strat` (10), `*_breakout_quick` (4) | 34 | 2 bits, the rest | 34 |

The counting also points at three power-play groups (pressure, carry or dump, and breakout), each four fields: groups in which the
fields agree in pairs for most teams (breakout: 28 and 30 of 32). **They are not offered.** Which pair is the 5-man units and which of
a pair is unit 1 is unknown; the names rest on counting alone; and "4 = Full Attack" and "left = carry" are taken over from the old
fields of the same kind, which is thin enough that a wrong guess would quietly change how a team plays. In this save the four fields of
a group also differ for many teams (pressure: equal in 6 of 32), so one control could not even show what the team holds. The fields
keep their values as they are.

## Unknown, not shown

- **Power play.** The groups the counting points at (`vXZO EaaV adnP JwAU`, `yjlE JmOz fRHF Mkgy`, `jCIA PAXO MnoR gxXz`): too
  thin to show, see above. `pp_N_opressure`, `pp4_N_opressure`, `pp_N_breakout`, `pp4_N_breakout` are in the same position.
- **Penalty kill.** `pk4_N_form`, `pk4_N_strat`, `pk3_N_form`, `pk3_N_strat` are 12 of the last 34 tags. Pairs of them agree closely but
  nothing says which pair is whose. `pk` as NHL 19 had it is gone, and no new field follows its values (best p = 0.05 of 78 tries).
- Power-play and even-strength **formations** (`*_form`), `*_strat`, `*_breakout_quick`: in the same 34.
- **Roles** (carrier, distributor, finisher): the group is clear, the role is not.
- **Face-off** formations and places, starting line and pair.
- `threes_*`, `forwardN_bias6`, `defenseN_bias3`-`6`: the names are known, but NHL 19's tab does not show them and no team varies them.

To settle the rest: change one thing on NHL 24's Edit Strategies screen, save the roster in the game, and compare the two slots. Each
such save names one field for certain.
