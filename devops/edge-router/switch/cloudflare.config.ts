import { bindings, defineConfig, exports } from "cf/config";
import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

export default defineConfig({
	worker: {
		name: "squicrates-edge-switch",
		compatibilityDate: "2026-12-22",
		entrypoint,
		workersDev: false,
		previewUrls: false,
		domains: ["squicrates-switch.tsou.me"],
		exports: {
			SwitchController: exports.durableObject({ storage: "sqlite" }),
		},
		env: {
			OLD_VM: bindings.text("squicrates-old.tsou.me"),
			NEW_VM: bindings.text("squicrates-new.tsou.me"),
			ALERT_FROM: bindings.text("squicrates-alert@dy.tsou.me"),
			EMAIL: bindings.sendEmail(),
			TOKENS: bindings.kv(),
			PATTERN_SECRET: bindings.secret(),
			ALERT_TO: bindings.secret(),
			CF_ACCOUNT_ID: bindings.secret(),
			CF_API_TOKEN: bindings.secret(),
			AGENT_TOKEN_OLD_VM: bindings.secret(),
			AGENT_TOKEN_NEW_VM: bindings.secret(),
		},
	},
});
