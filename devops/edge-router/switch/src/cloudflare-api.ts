export type ApiEnv = { CF_ACCOUNT_ID: string; CF_API_TOKEN: string };

async function patchSettings(env: ApiEnv, body: FormData): Promise<void> {
	const response = await fetch(
		`https://api.cloudflare.com/client/v4/accounts/${env.CF_ACCOUNT_ID}/workers/scripts/squicrates-edge-proxy/settings`,
		{
			method: "PATCH",
			body,
			headers: { Authorization: `Bearer ${env.CF_API_TOKEN}` },
			signal: AbortSignal.timeout(10_000),
		},
	);
	if (!response.ok) throw new Error(`HTTP ${response.status}`);
	const { success } = (await response.json()) as { success: boolean };
	if (!success) throw new Error("success: false");
}

export async function setRoute(env: ApiEnv, target: string, by: string): Promise<void> {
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
	await patchSettings(env, body);
}
