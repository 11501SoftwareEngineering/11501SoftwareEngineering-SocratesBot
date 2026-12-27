import { bindings, defineConfig } from "cf/config";
import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

const { ACTIVE_VM } = process.env;
if (!ACTIVE_VM) throw new Error("請先設定 ACTIVE_VM，見 README.md");

export default defineConfig({
	worker: {
		name: "squicrates-edge-proxy",
		compatibilityDate: "2026-12-22",
		entrypoint,
		workersDev: false,
		previewUrls: false,
		env: {
			ACTIVE_VM: bindings.text(ACTIVE_VM),
			OLD_VM: bindings.text("squicrates-old.tsou.me"),
			NEW_VM: bindings.text("squicrates-new.tsou.me"),
		},
	},
});
