// Page actions behind the one `More` menu at the top right of the frame (design-system: a rare action is never
// repeated in the card). Each page registers its own list while it is mounted; TopStrip shows the active tab's list.
import { useEffect, useSyncExternalStore } from './lib.js';

const lists = {};
const bars = {};
const subs = new Set();
const EMPTY = [];

const subscribe = (fn) => { subs.add(fn); return () => subs.delete(fn); };

export function setPageMore(id, items) {
  lists[id] = items || EMPTY;
  subs.forEach((fn) => fn());
}

export function usePageMore(id) {
  return useSyncExternalStore(subscribe, () => lists[id] || EMPTY);
}

// the page bar of the second look: the page's own dropdowns (L2 main, R2 second), drawn by shell's PageBar
export function setPageBar(id, bar) {
  bars[id] = bar || null;
  subs.forEach((fn) => fn());
}

export function usePageBar(id) {
  const none = null;
  return useSyncExternalStore(subscribe, () => bars[id] || none);
}

// call from a page component; runs after every render, so the menu follows the page's slices and picks.
export function useRegisterMore(id, items) {
  useEffect(() => { setPageMore(id, items); });
}

export function useRegisterBar(id, bar) {
  useEffect(() => { setPageBar(id, bar); });
}
