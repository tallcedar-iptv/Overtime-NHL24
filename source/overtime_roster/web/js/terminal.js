// The TallCedar terminal, one press from any page: Tools has it, and a page draws <TerminalButton/>. Downloaded: it
// opens (terminal_start; Python shows the Assistant window if it cannot). Not yet: it reads "Get TallCedar Terminal" and
// opens that window, where Download is. The fact comes from the `helper` slice ({ready, downloaded}, app/assistant_ctl.py).
import { html, cls, useEffect } from './lib.js';
import { Button } from './ui.js';
import { call } from './bridge.js';
import { useSlice } from './store.js';

export const terminalLabel = (got) => (got ? 'TallCedar Terminal' : 'Get TallCedar Terminal');
export const openTerminal = (got) => call(got ? 'terminal_start' : 'assistant_open');

// true once the terminal's files are here; looks again when `again` changes (the page in front)
export function useTerminal(again) {
  const h = useSlice('helper');
  useEffect(() => { call('helper_look'); }, [again]);
  return !!(h && h.downloaded);
}

// The page button (Textures, Jerseys): small by default off, `className` adds the page's own width rule.
export function TerminalButton({ small, big, className }) {
  const got = useTerminal();
  return html`<${Button} kind="ghost" small=${small} big=${big} className=${cls('term-btn', className)}
    title=${got ? 'Opens the TallCedar terminal in a window of its own' : 'Shows what the terminal is and downloads it'}
    onClick=${() => openTerminal(got)}>${terminalLabel(got)}<//>`;
}
