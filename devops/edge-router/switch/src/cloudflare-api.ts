export type ApiEnv = { CF_ACCOUNT_ID: string; CF_API_TOKEN: string };

type Settings = { bindings: { name: string; text?: string }[] };

async function callSettings(env: ApiEnv, init: RequestInit): Promise<Settings> {
	const response = await fetch(
		`https://api.cloudflare.com/client/v4/accounts/${env.CF_ACCOUNT_ID}/workers/scripts/squicrates-edge-proxy/settings`,
		{
			...init,
			headers: { Authorization: `Bearer ${env.CF_API_TOKEN}` },
			signal: AbortSignal.timeout(10_000),
		},
	);
	if (!response.ok) throw new Error(`Cloudflare API: HTTP ${response.status}`);
	const { success, result } = (await response.json()) as { success: boolean; result: Settings };
	if (!success) throw new Error("Cloudflare API: success: false");
	return result;
}

async function onFallback(env: ApiEnv): Promise<boolean> {
	const { bindings } = await callSettings(env, { method: "GET" });
	return bindings.find(({ name }) => name === "ACTIVE_VM")?.text === "TEMP_VM";
}

/** Data written on the fallback computer stays there, so only a person may move traffic away. */
export async function setRoute(env: ApiEnv, target: string, by: string): Promise<void> {
	if (await onFallback(env)) {
		// Visitors do not reach the VMs now, so a switch can go on and start the backend.
		if (target === "MAINTENANCE") return;
		throw new Error("流量在備援電腦上，要在那台電腦執行 make -C devops temp-off 才能移回 VM");
	}
	const change = {
		bindings: [
			{ name: "OLD_VM", type: "inherit" },
			{ name: "NEW_VM", type: "inherit" },
			{ name: "ACTIVE_VM", type: "plain_text", text: target },
		],
		annotations: { "workers/message": `${target} by ${by}`.slice(0, 100) },
	};
	const body = new FormData();
	body.set("settings", new Blob([JSON.stringify(change)], { type: "application/json" }));
	await callSettings(env, { method: "PATCH", body });
}
