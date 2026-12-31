"""The Home start page's pure rules: one next thing for no build, no roster or a running game; at most three first steps."""
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULES = ROOT / 'overtime_roster' / 'web' / 'js' / 'home-rules.js'
NODE = shutil.which('node')

SCRIPT = r'''
const base = () => ({
  app: { build: { id: 'hilals', name: 'Hilals', label: 'Hilals' }, play: { can: true, running: false, why: '' } },
  save: { roster: { id: 'RosterCustom0', name: 'Made-up' }, edits_count: 0 },
  rosters: { rows: [{ id: 'RosterCustom0', name: 'Made-up', open: true, saved: 'today', age_days: 0 }], empty: '' },
  patch: { builds: [] }, rosterupdate: {}, appupdate: {},
});
const f = (over) => {
  const b = base();
  Object.keys(over || {}).forEach((k) => { b[k] = { ...b[k], ...over[k] }; });
  return b;
};
const must = (ok, why) => { if (!ok) throw new Error(why); };
let p = homePrompts(f({ app: { build: null, play: { can: false, running: false, why: 'No NHL 24 build was found on this PC.' } } }));
must(p[0] && p[0].id === 'no-build' && p[0].action && p[0].action.kind === 'find-game', 'no build');

p = homePrompts(f({ save: { roster: null }, rosters: { rows: [{ id: 'RosterCustom0', name: 'Made-up', open: false, age_days: 1 }] } }));
must(p[0] && p[0].id === 'choose-roster' && p[0].action.kind === 'choose-roster', 'no roster');

p = homePrompts(f({ save: { roster: null }, rosters: { rows: [], empty: 'No saved rosters yet.' } }));
must(p[0] && p[0].id === 'no-roster' && p[0].action.kind === 'setup', 'empty rosters');

p = homePrompts(f({ app: { play: { can: false, running: true, why: 'NHL 24 is running.' } } }));
must(p[0] && p[0].id === 'running' && /running/i.test(p[0].text) && /close/i.test(p[0].text), 'running');
p = homePrompts(f({ app: { play: { can: false, running: true, why: 'NHL 24 is running.' } }, save: { edits_count: 3 } }));
must(p.length === 1 && p[0].id === 'running', 'while running only close it, no save prompt');

p = homePrompts(f({ rosters: { rows: [{ id: 'RosterCustom0', name: 'Made-up', open: true, age_days: 12 }] } }));
must(p[0] && p[0].id === 'old-roster' && p[0].text === 'Your roster is 12 days old: update it.', 'old roster');
must(p[0].action.kind === 'goto' && p[0].action.tab === 'patch', 'old roster action');
p = homePrompts(f({ rosters: { rows: [{ id: 'RosterCustom0', name: 'Made-up', open: true, age_days: 8 }] } }));
must(p.some((x) => x.text === 'Your roster is 8 days old: update it.'), 'eight days');
p = homePrompts(f({ rosters: { rows: [{ id: 'RosterCustom0', name: 'Made-up', open: true, age_days: 6 }] } }));
must(!p.some((x) => x.id === 'old-roster'), 'young roster quiet');
p = homePrompts(f({ save: { edits_count: 3 }, rosters: { rows: [{ id: 'RosterCustom0', name: 'Made-up', open: true, age_days: 12 }] } }));
must(p[0].id === 'unsaved' && p.length <= 3, 'unsaved first and capped');
p = homePrompts(f({ patch: { builds: [{ id: 'hilals', can_update: true, newest: '1.0.4' }] }, appupdate: { newer: true, latest: '0.2.0' } }));
must(p.length <= 3, 'cap');

let steps = firstSteps(f({ app: { build: null }, save: { roster: null }, rosters: { rows: [] } }), []);
must(steps.length <= 3 && steps[0].id === 'find-game' && steps[0].done === false, 'steps max three');
must(firstSteps(base(), []).length === 0, 'all done, no steps');
steps = firstSteps(f({ app: { build: null }, save: { roster: null }, rosters: { rows: [] } }), ['find-game', 'choose-roster', 'play']);
must(steps.length === 0, 'each step can be left out');

const groups = MENU.map((g) => g.label);
must(JSON.stringify(groups) === JSON.stringify(['Play', 'Roster', 'Look', 'Gameplay', 'Settings']), 'groups');
const targets = MENU.flatMap((g) => g.rows.map((r) => r.type + ':' + r.id));
['tab:home', 'tab:setup', 'tab:patch', 'tab:roster', 'tab:lines', 'tab:strategy', 'tab:mods', 'tab:suite',
 'suite:game', 'suite:settings', 'suite:textures', 'suite:jerseys', 'suite:centerice', 'suite:scorebug',
 'suite:teams', 'suite:tuner', 'suite:mods', 'suite:package'].forEach((t) => must(targets.includes(t), 'missing ' + t));
console.log('OK');
'''


@pytest.mark.skipif(NODE is None, reason='node is not installed')
def test_home_rules():
    text = RULES.read_text(encoding='utf-8')
    code = '\n'.join(line for line in text.splitlines() if not line.strip().startswith('//')).replace('export ', '')
    done = subprocess.run([NODE, '--input-type=module', '-'], input=code + SCRIPT, capture_output=True, text=True,
                          encoding='utf-8', timeout=60)
    assert done.returncode == 0 and done.stdout.strip() == 'OK', done.stderr or done.stdout
