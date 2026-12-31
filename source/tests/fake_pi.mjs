// A made-up pi, for tests only: no real pi, no real key, no internet. node fake_pi.mjs --version, or the terminal's command line.
// It loads the real TallCedar extension (with stand-ins for pi's own packages), then plays the steps in FAKE_PI_SCRIPT
// (a JSON list) as a player would, and prints what the player would see as lines "FAKEPI {json}".
// What it copies of pi, as docs/TERMINAL.md says: the key typed at /login is kept in <agent-dir>/auth.json, a talk is saved in
// <session-dir>. The model's service is FAKE_PI_SERVICE (a made-up one on 127.0.0.1); it gets the key as a bearer token.
// The shapes of the events and what happens without a key, on a failed request (pi tries it again) and in the key file are as
// pi 1.11.0 does them (its types.d.ts, and a run of the real pi in rpc mode). The window itself is not copied.
import { register } from 'node:module';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const argv = process.argv.slice(2);
if (argv.includes('--version')) {
  if (process.env.FAKE_PI_VERSION === 'none') process.exit(3);
  console.log(process.env.FAKE_PI_VERSION || '1.12.0');
  process.exit(0);
}
const out = (o) => console.log('FAKEPI ' + JSON.stringify(o));
const arg = (name) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : ''; };
const agentDir = arg('--agent-dir'), sessionDir = arg('--session-dir');
const exts = argv.flatMap((a, i) => (a === '-e' && argv[i + 1] !== 'builtin:mcp' ? [argv[i + 1]] : []));

const stubs = {
  typebox: 'export const Type = { Object: (x) => x, String: (x) => x };',
  '@earendil-works/pi-tui': 'export const getCapabilities = () => ({ images: false, trueColor: false });'
    + ' export class Image { render() { return []; } } export class Text { constructor(t) { this.t = t; } }',
  '@earendil-works/pi-coding-agent': 'export {};',
};
register('data:text/javascript,' + encodeURIComponent(`const S = ${JSON.stringify(stubs)};
export async function resolve(spec, ctx, next) { return spec in S ? { url: 'data:text/javascript,' + encodeURIComponent(S[spec]), shortCircuit: true } : next(spec, ctx); }`));

const MODELS = {
  deepseek: { provider: 'deepseek', id: 'deepseek-v4-pro', name: 'DeepSeek V4 Pro', input: ['text'] },
  'deepseek-flash': { provider: 'deepseek', id: 'deepseek-flash', name: 'DeepSeek V4.1 Flash', input: ['text', 'image'] },
};
const on = {}, commands = {};
let model = null, editor = '', header = null, footer = null, running = Promise.resolve();
const emit = async (name, event, ctx) => { let r; for (const f of on[name] || []) r = (await f(event, ctx)) ?? r; return r; };
const keys = () => { try { return JSON.parse(readFileSync(join(agentDir, 'auth.json'), 'utf8')); } catch { return {}; } };
const talk = [];
const save = () => { mkdirSync(sessionDir, { recursive: true }); writeFileSync(join(sessionDir, 'talk.jsonl'), talk.map((m) => JSON.stringify(m)).join('\n')); };

const ctx = {
  hasUI: true, mode: 'tui',
  get model() { return model; },
  modelRegistry: { hasConfiguredAuth: (m) => !!keys()[m.provider]?.key, refresh: async () => {} },
  getContextUsage: () => null,
  getSystemPrompt: () => '',
  ui: {
    notify: (message, type) => out({ notify: message, type }),
    setTitle() {}, setWorkingMessage() {},
    setFooter: (f) => { footer = f; }, setHeader: (f) => { header = f; },
    setEditorText: (t) => { editor = t; out({ editor: t }); }, getEditorText: () => editor,
    confirm: async () => true,
  },
};

async function once(text) {
  const key = model && keys()[model.provider]?.key;
  const failed = (errorMessage) => ({ role: 'assistant', stopReason: 'error', errorMessage, provider: model.provider, usage: { cost: { total: 0 } } });
  const answer = (stopReason, content) => ({ role: 'assistant', stopReason, content, provider: model.provider, usage: { cost: { total: 0.0006 } } });
  try {
    const r = await fetch(process.env.FAKE_PI_SERVICE + '/chat/completions', { method: 'POST', headers: { authorization: `Bearer ${key}`, 'content-type': 'application/json' },
      body: JSON.stringify({ model: model.id, messages: [{ role: 'user', content: text }] }) });
    const body = await r.json();
    if (r.status !== 200) return { message: failed(`${r.status}: ${JSON.stringify(body.error)}`), again: r.status >= 500 };
    const toolName = 'mcp__overtime__app_status', toolCallId = 'call_1';
    await emit('message_end', { message: answer('toolUse', []) }, ctx);
    const blocked = await emit('tool_call', { toolName, toolCallId, input: {} }, ctx);
    await emit('tool_execution_start', { toolName, toolCallId, args: {} }, ctx);
    await emit('tool_execution_end', { toolName, toolCallId, result: {}, isError: !!blocked }, ctx);
    return { message: answer('stop', body.choices[0].message.content) };
  } catch {
    return { message: failed('Connection error.'), again: true };
  }
}

async function agent(text) {
  if (!model || !keys()[model.provider]?.key) {          // pi refuses before anything starts, in words of its own
    out({ extensionError: 'No API key found for the selected model.' });
    return;
  }
  talk.push({ role: 'user', content: text });
  await emit('before_agent_start', { systemPrompt: '', systemPromptOptions: { sections: {} } }, ctx);
  for (let tries = 1; ; tries++) {
    const { message, again } = await once(text);
    talk.push(message);
    save();
    await emit('message_end', { message }, ctx);
    await emit('agent_end', { messages: talk }, ctx);
    if (!again || tries === 4) break;                    // pi's own retries
  }
  await emit('agent_settled', { aborted: false }, ctx);
}

const pi = {
  on: (name, f) => { (on[name] ||= []).push(f); },
  registerTool() {}, registerToolRenderer() {},
  registerCommand: (name, c) => { commands[name] = c; },
  sendUserMessage: (m) => { running = running.then(() => agent(typeof m === 'string' ? m : JSON.stringify(m))); },
  getActiveTools: () => [], getAllTools: () => [],
};
for (const e of exts) (await import(pathToFileURL(e).href)).default(pi);
await emit('session_start', {}, ctx);
await new Promise((r) => setTimeout(r, 600));       // the extension's second look at the input line

for (const [step, a, b] of JSON.parse(process.env.FAKE_PI_SCRIPT || '[]')) {
  if (step === 'login') {          // as pi's /login keeps an API key: in the terminal's own folder
    mkdirSync(agentDir, { recursive: true });
    writeFileSync(join(agentDir, 'auth.json'), JSON.stringify({ ...keys(), [a]: { type: 'api_key', key: b } }, null, 2));
    model = MODELS[a];
  } else if (step === 'key') {     // a key of another service, also kept by pi
    writeFileSync(join(agentDir, 'auth.json'), JSON.stringify({ ...keys(), [a]: { type: 'api_key', key: b } }, null, 2));
  } else if (step === 'model') {
    model = MODELS[a];
    await emit('model_select', { model, previousModel: undefined, source: 'set' }, ctx);
  } else if (step === 'command') {
    await commands[a].handler(b || '', ctx);
  } else if (step === 'prompt') {
    pi.sendUserMessage(a);
  }
  await running;
}
out({ header: header ? header(null, { fg: (_c, s) => s }).render(110) : [], footer: footer ? footer(null, { fg: (_c, s) => s }).render(110) : [],
  editor, commands: Object.keys(commands), exists: existsSync(join(agentDir, 'auth.json')) });
