// Test only: loaded after the terminal's own extension to report what pi really loaded. Adds no tools.
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
export default function (pi: ExtensionAPI) {
	pi.registerCommand("probe-guide", {
		description: "test only",
		handler: async (args, ctx) => {
			const ext = await import(process.env.TALLCEDAR_EXT as string);
			ctx.ui.notify("GUIDE " + ext.readGuide((args ?? "").trim()), "info");
		},
	});
	pi.registerCommand("probe-report", {
		description: "test only",
		handler: async (_args, ctx) => {
			const all = pi.getAllTools().map((t: any) => ({ name: t.name, source: t.sourceInfo?.source ?? "", path: t.sourceInfo?.path ?? "" }));
			ctx.ui.notify("PROBE " + JSON.stringify({ active: pi.getActiveTools(), all, prompt: ctx.getSystemPrompt() }), "info");
		},
	});
}
