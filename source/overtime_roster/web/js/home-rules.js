// Home's pure rules: what to say next and what a first start needs. No browser globals, so a test can run this
// file with node (tests/test_home_rules.py). Input: the app, save, rosters, patch, rosterupdate and appupdate slices.
const rowsOf = (f) => ((f.rosters || {}).rows) || [];
const openRow = (f) => rowsOf(f).find((r) => r.open) || null;

// What is worth doing now, most important first, at most three. Each action is what a press does:
// {kind: 'find-game' | 'choose-roster' | 'save' | 'goto' | 'app-update' | 'setup', ...}
export function homePrompts(f) {
  f = f || {};
  const app = f.app || {};
  const save = f.save || {};
  const rows = rowsOf(f);
  const play = app.play || {};
  const out = [];
  const edits = Number(save.edits_count) || 0;
  if (play.running) {
    // Close the game first; saving or starting waits until it has closed.
    return [{ id: 'running', tone: 'caution',
      text: edits > 0 ? 'NHL 24 is running. Close it before saving your edits.' : 'NHL 24 is running. Close it, then start it again.',
      action: null }];
  }
  const move = (f.setup || {}).move;
  if (move) {
    out.push({ id: 'move', tone: 'caution', text: 'Your saves and settings are still in the old Tallcedar-native folder.',
      action: { kind: 'move', label: 'Copy saves and settings across' } });
  }
  const latest = (f.appupdate || {}).latest || '';
  const update = (f.appupdate || {}).newer ? { id: 'app-update', tone: '',
    text: latest ? `Version ${latest} is out.` : 'A newer app version is out.',
    action: { kind: 'app-update', label: 'Install update' } } : null;
  if (!app.build) {
    out.push({ id: 'no-build', tone: 'caution', text: 'No game build was found on this PC.',
      action: { kind: 'find-game', label: 'Find game...' } });
  } else if (!save.roster) {
    if (rows.length) {
      out.push({ id: 'choose-roster', tone: '', text: 'Choose a roster to work on.',
        action: { kind: 'choose-roster', label: 'Choose a roster' } });
    } else {
      out.push({ id: 'no-roster', tone: '', text: (f.rosters || {}).empty || 'No saved rosters in this build yet.',
        action: { kind: 'setup', label: 'Open Settings' } });
    }
  } else {
    if (edits > 0) {
      out.push({ id: 'unsaved', tone: 'caution',
        text: `${edits} ${edits === 1 ? 'edit is' : 'edits are'} not saved yet.`,
        action: { kind: 'save', label: 'Save' } });
    }
    const row = openRow(f);
    if (row && Number(row.age_days) >= 7) {
      const days = Number(row.age_days);
      out.push({ id: 'old-roster', tone: 'caution',
        text: `Your roster is ${days} ${days === 1 ? 'day' : 'days'} old: update it.`,
        action: { kind: 'goto', tab: 'patch', label: 'Update roster' } });
    }
    const builds = ((f.patch || {}).builds) || [];
    const mine = builds.find((b) => b && b.id === (app.build || {}).id);
    if (mine && mine.can_update) {
      out.push({ id: 'build-update', tone: 'caution',
        text: `${mine.newest || 'A newer build'} is out.`,
        action: { kind: 'goto', tab: 'setup', label: 'Open Settings' } });
    }
  }
  // a ready app update is never pushed off the end: Share and About check, this is where it shows
  const rest = out.slice(0, update ? 2 : 3);
  return update ? [...rest, update] : rest;
}

// The first-start steps, in order: find the game, choose a roster, play. Done steps drop out, skipped steps stay
// out (Home remembers them in localStorage 'overtime24.home.skip'), and only the first three remain.
export function firstSteps(f, skipped) {
  f = f || {};
  const app = f.app || {};
  const save = f.save || {};
  const play = app.play || {};
  const rows = rowsOf(f);
  const skip = new Set(Array.isArray(skipped) ? skipped : []);
  const hasBuild = !!app.build;
  const hasRoster = !!save.roster;
  const ready = !!(play.can && !play.running);
  const steps = [
    { id: 'find-game', label: 'Find the game',
      text: hasBuild ? 'The game folder is set.' : 'Pick the folder NHL 24 is in.',
      done: hasBuild, action: hasBuild ? null : { kind: 'find-game', label: 'Find game...' } },
    { id: 'choose-roster', label: 'Choose a roster',
      text: hasRoster ? `${save.roster.name} is open.`
        : rows.length ? 'Pick the saved roster to work on.'
          : 'Save a roster in NHL 24, then come back.',
      done: hasRoster, action: hasRoster ? null : { kind: 'choose-roster', label: 'Choose a roster' } },
    { id: 'play', label: 'Play NHL 24',
      text: ready ? 'The game is ready to start.'
        : play.running ? 'Close NHL 24, then start it again.'
          : (play.why || 'Find the game first.'),
      done: (hasBuild && hasRoster && ready) || !!(hasBuild && hasRoster && play.running), action: null },
  ];
  return steps.filter((s) => !s.done && !skip.has(s.id)).slice(0, 3);
}

// Everything else, by group. A row goes to a main tab, or into Suite and then to one of its pages.
export const MENU = [
  { label: 'Play', rows: [
    { type: 'tab', id: 'home', label: 'Home', hint: 'Play and what to do now' },
  ] },
  { label: 'Roster', rows: [
    { type: 'tab', id: 'patch', label: 'Patch', hint: 'Update the roster' },
    { type: 'tab', id: 'roster', label: 'Roster', hint: 'Pick a player and change the card' },
    { type: 'tab', id: 'lines', label: 'Lines', hint: 'Set the forward and defence lines' },
    { type: 'tab', id: 'strategy', label: 'Strategy', hint: 'Change the team strategy' },
  ] },
  { label: 'Look', rows: [
    { type: 'tab', id: 'suite', label: 'Suite', hint: 'Textures, jerseys, scorebug and game files' },
    { type: 'suite', id: 'jerseys', label: 'Jerseys', hint: 'Change a jersey picture' },
    { type: 'suite', id: 'centerice', label: 'Center ice', hint: 'Center ice picture' },
    { type: 'suite', id: 'scorebug', label: 'Scorebug', hint: 'Scorebug style' },
    { type: 'suite', id: 'teams', label: 'Teams & DB', hint: 'Logos, colours and the team database' },
    { type: 'suite', id: 'textures', label: 'Textures', hint: 'Game textures' },
    { type: 'tab', id: 'mods', label: 'Mods', hint: 'Install a mod package' },
    { type: 'suite', id: 'mods', label: 'Mods & restore', hint: 'Restore game files' },
    { type: 'suite', id: 'package', label: 'Package', hint: 'Build or inspect a package' },
    { type: 'suite', id: 'game', label: 'Game', hint: 'Game files and update helper' },
  ] },
  { label: 'Gameplay', rows: [
    { type: 'suite', id: 'tuner', label: 'Tuner', hint: 'Game settings by hockey word' },
  ] },
  { label: 'Settings', rows: [
    { type: 'tab', id: 'setup', label: 'Settings', hint: 'Game, builds, rosters and controls' },
    { type: 'suite', id: 'settings', label: 'Suite settings', hint: 'Suite folders and libraries' },
  ] },
];
