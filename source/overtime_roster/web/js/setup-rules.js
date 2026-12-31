// Settings' pure rules (0.2.0): the five groups, which rows sit behind More, and when a row says Recommended or
// keeps its old note. `card.recommended` comes from app/emusettings.py; no DOM here, tested under Node.

export const GROUPS = [
  { id: 'game', label: 'Game', rows: [
    { id: 'game-folder' }, { id: 'find-game' }, { id: 'game-line' }, { id: 'build' }, { id: 'set-up-build' }, { id: 'download-build' }, { id: 'utah' }, { id: 'folders' },
    { id: 'game-settings' }, { id: 'status' },
  ] },
  { id: 'picture', label: 'Picture', rows: [
    { id: 'size' }, { id: 'mode' }, { id: 'vsync' }, { id: 'upscaler' }, { id: 'quality' }, { id: 'sharpness' }, { id: 'textures' }, { id: '16x' }, { id: 'stretch' },
  ] },
  { id: 'performance', label: 'Performance', rows: [
    { id: 'memory-fix' }, { id: 'fps' }, { id: 'cutscenes' }, { id: 'frame_gen' }, { id: 'pro' }, { id: 'overlay' }, { id: 'overlay-view' }, { id: 'overlay-fps' },
  ] },
  { id: 'controllers', label: 'Controllers', rows: [
    { id: 'controllers' }, { id: 'keyboard' }, { id: 'battery' }, { id: 'pad-colours' },
  ] },
  { id: 'app', label: 'App', rows: [
    { id: 'rosters' }, { id: 'franchise' }, { id: 'hide-play' }, { id: 'roster-folder' }, { id: 'roster-copy' }, { id: 'franchise-put' },
  ] },
];

// The inventory's `more` actions; closed until the group's More is opened.
export const MORE = {
  game: [
    { id: 'utah-restore', label: 'Restore stock Utah files' },
    { id: 'utah-check', label: 'Check Utah colours' },
  ],
  picture: [],
  performance: [],
  controllers: [
    { id: 'pad-colours', label: 'Pad colours' },
    { id: 'pad-read', label: 'Read battery level' },
  ],
  app: [
    { id: 'roster-folder', label: 'Open roster folder' },
    { id: 'roster-copy', label: 'Copy roster...' },
    { id: 'franchise-put', label: 'Put back' },
  ],
};

export function moreItems(group) {
  return MORE[group] || [];
}

// What the row's Recommended mark says: matching value -> chip `Recommended` and no line below; a different value
// -> a short hint naming the best value. A setting with no best value returns null.
export function recommendation(card, id, value, label) {
  const rec = card && card.recommended ? card.recommended[id] : undefined;
  if (rec === undefined) return null;
  const same = typeof rec === 'boolean' ? Boolean(value) === rec : String(rec) === String(value);
  const name = label === undefined || label === null ? String(rec) : label;
  return same ? { same: true, chip: 'Recommended', hint: '' } : { same: false, chip: '', hint: `Recommended: ${name}` };
}

// A note (line under the row) is shown only when it says something new: hidden while the value is the best one for
// this PC; warnings always show (quiet rows are only passed when wrong).
export function rowNote(card, id, value, note, tone) {
  if (!note) return null;
  const r = recommendation(card, id, value);
  if (r && r.same) return null;
  return { text: note, tone: tone || '' };
}

export function quietShown(tone, text) {
  return Boolean(text) && tone !== 'info' && tone !== 'good';
}

export function labelOf(options, value) {
  const found = (options || []).find((o) => String(o.value) === String(value));
  return found ? found.label : String(value);
}
