"""Write EA NHL 27 attributes + overall straight into the game's rating columns.

Column meaning was decoded from in-game player cards (McDavid / Hutson / Dobes):
 skaters (dSvy): hFLF = displayed overall; the 25 attributes below map 1:1 to the card values.
 goalies (mHuy): hFLF = displayed overall; attribute columns below (a few groups of equal-looking columns are assigned best-effort).
"""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
KEYS = ("acceleration agility jumping stamina strength aggression balance bodyChecking defensiveAwareness handeye deking discipline "
        "durability endurance faceoffs offensiveAwareness passing poise puckControl shotBlocking slapshotAccuracy slapshotPower speed "
        "fightingSkill stickChecking wristshotAccuracy wristshotPower shotRecover glovesideHigh glovesideLow sticksideHigh sticksideLow "
        "fiveHole pokeCheck angles reboundControl breakaway puckplayingFrequency aggressiveness vision").split()
SKATER = dict(acceleration='Fxkc', agility='qYyp', strength='rYOP', aggression='Okso', balance='XOqY', bodyChecking='wsio',
              defensiveAwareness='pvTO', handeye='Wcju', deking='NvCi', discipline='XqhS', durability='BUes', endurance='DjIk',
              faceoffs='VwrK', offensiveAwareness='dLlV', passing='dURo', poise='ZaRf', puckControl='zXqY', shotBlocking='SrRz',
              slapshotAccuracy='BBQK', slapshotPower='JvCD', speed='AdEb', fightingSkill='yBUg', stickChecking='ytUT',
              wristshotAccuracy='EebO', wristshotPower='ejvH')
SKATER_HIDDEN = ['VREL', 'rEzf', 'Ttmh', 'hzGi', 'sWRi', 'yqvu']      # not on the card: follow the average change
GOALIE = dict(glovesideHigh='qrTD', pokeCheck='PhqU', puckplayingFrequency='xNML', sticksideLow='mhsm', sticksideHigh='dhJI',
              speed='AdEb', agility='qYyp', poise='ZaRf', endurance='DjIk', passing='dURo', aggressiveness='Okso', durability='BUes',
              angles='quhN', vision='Bgdf', breakaway='HXim', shotRecover='jxLo', fiveHole='HKiS', glovesideLow='xuje',
              reboundControl='RNMn')
GOALIE_HIDDEN = ['NSSF', 'vkBe', 'lIcv']

def _clamp(v): return max(1, min(99, int(v)))

# --- X-Factors --------------------------------------------------------------------------------------------------
# Decoded from in-game ability screens (Panarin, Fox, Makar, M. Tkachuk, Hischier, Rantanen, Hedman, Sergachev, McDavid).
# Skater table: JGFa = GOLD zone ability, RRDb/ndGk/uSTl/sWCm/tPzs = the five SILVER superstar abilities; one shared code list.
XF_CODES = {1: 'Ankle Breaker', 2: 'Puck On A String', 3: 'Big Rig', 5: 'Elite Edges', 6: 'Wheels', 8: 'Shutdown',
            12: 'Close Quarters', 13: 'Heatseeker', 14: 'One Tee', 15: 'Thunder Clap', 16: 'Make It Snappy', 20: 'Shnipe',
            21: "It's Tricky", 23: 'Seeing Eye', 25: 'Third Eye', 26: 'Send It', 27: 'Tape To Tape', 29: 'Magnetic',
            31: 'Total Eclipse', 33: 'Big Tipper', 34: 'Crease Crasher', 35: 'Truculence', 36: "Stick 'Em Up", 37: 'Yoink',
            38: 'No Contest', 39: 'Quick Draw', 40: 'Bouncer', 41: 'Ice Pack', 45: 'In Reverse', 46: 'Quick Pick',
            22: 'Shock And Awe', 48: 'Skilled Up', 49: 'Relentless',
            4: 'Unstoppable Force', 10: 'Spin-O-Rama', 11: 'Back At Ya', 18: 'Off The Rush', 24: 'Beauty Backhand',
            44: 'Born Leader', 47: 'All Alone'}      # 4/10/11/18/24/44/47 read from the in-game ability screens
# Goalie table (mHuy) uses codes 200-224 with the same slot layout.
GK_CODES = {200: 'Last Stand', 201: 'Dialed In', 206: 'Light Work', 209: 'Tip Jar', 211: 'Whirlwind', 216: 'Handled It',
            217: 'Sponge', 218: 'X-Ray', 220: 'Contortionist', 222: 'Show Stopper', 223: 'Energizer',
            202: 'Post To Post', 219: 'All Or Nothing', 224: 'Instincts',
            208: 'No-Timer', 212: 'Adventurer', 213: 'Butterfly Effect',    # read from in-game cards 2026-11-29 (issue #16): Swayman + Shesterkin (208), Shesterkin gold (213), Brodeur gold (212)
            207: 'Extra Padding'}   # 207 read on Grant Fuhr's card 2026-12-01
def _nk(s): return ''.join(ch for ch in s.lower() if ch.isalnum())
XF_BY_NAME = {_nk(v): k for k, v in XF_CODES.items()}
XF_BY_NAME[_nk('One T')] = 14
XF_BY_NAME[_nk('Backhand Beauty')] = 24           # NHL 27 name of NHL 24's Beauty Backhand
XF_BY_NAME[_nk('Natural Born Leader')] = 44       # NHL 27 name of NHL 24's Born Leader
GK_BY_NAME = {_nk(v): k for k, v in GK_CODES.items()}                                    # EA spells it "One T"
# NHL 27 abilities that NHL 24 does not have -> closest NHL 24 ability by what it does (first candidate the player does not already have).
#   27 text                                        24 stand-in
XF_FALLBACK = {_nk('Quick Release'): ['Heatseeker'],              # extra fast release, wrist+snap shots   -> better wrist and snap shots
               _nk('Rocket'): ['Thunder Clap'],                   # extremely heavy slap shots              -> better slap shots
               _nk('Pressure+'): ['Born Leader'],                 # shots build bonus pressure/momentum     -> team energy boost
               _nk('Warrior'): ['Ice Pack'],                      # resilient, pain-resistant performance   -> better shot blocking
               _nk('Spark Plug'): ['Truculence', 'Bouncer'],      # hits that boost pressure and speed      -> harder-hitting
               _nk('Hipster'): ['Truculence', 'Back At Ya']}      # devastating hip checks                  -> harder-hitting
# no NHL 24 equivalent: Second Wind (instant stamina recovery)
XF_SILVER = ['RRDb', 'ndGk', 'uSTl', 'sWCm', 'tPzs']
XF_GOLD_PREF = ['Wheels', 'Elite Edges', 'Third Eye', 'Shnipe', "Stick 'Em Up", "It's Tricky", 'Tape To Tape', 'One Tee', 'Unstoppable Force', 'Backhand Beauty']  # preferred gold when the old gold is not in EA's list
