// The two page buttons of 02_context-buttons (Help me tune on the Tuner, Design with AI on a team's page). The third, Ask why,
// is in the question shown when NHL 24 closed by itself (app/launch.py). Slice `helper`: {ready}, from app/assistant_ctl.py.
// Until the TallCedar terminal was set up this draws nothing at all: no button, no text, no class.
import { html, useEffect } from './lib.js';
import { Button } from './ui.js';
import { call } from './bridge.js';
import { useSlice } from './store.js';

// One quiet button that opens the terminal with the page's facts in its input line, not sent: the player reads them there and
// presses Enter. `picture`: the picked picture's key, on a team's page.
export function AskAI({ kind, label, title, picture, disabled }) {
  const h = useSlice('helper');
  useEffect(() => { call('helper_look'); }, []);        // the terminal may have been set up since the app started
  if (!h || h.ready !== true) return null;
  return html`<${Button} small kind="ghost" className="askai" disabled=${disabled} title=${title}
    onClick=${() => call('helper_ask', kind, picture || '')}>${label}<//>`;
}
