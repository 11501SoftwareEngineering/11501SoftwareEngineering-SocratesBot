import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { setRoute } from "../src/cloudflare-api.ts";

const env = { CF_ACCOUNT_ID: "account", CF_API_TOKEN: "token" };
const live = (text: string) =>
	Response.json({ success: true, result: { bindings: [{ name: "ACTIVE_VM", text }] } });
const respond = (response: Response, active = "OLD_VM") =>
	mock.method(globalThis, "fetch", async (_url: string, init: RequestInit) =>
		init.method === "GET" ? live(active) : response,
	).mock;
afterEach(() => mock.restoreAll());

test("changes only ACTIVE_VM, keeps the other variables, and records the operator", async () => {
	const request = respond(Response.json({ success: true }));
	await setRoute(env, "NEW_VM", "alice");
	const [url, init] = request.calls[1].arguments as unknown as [string, RequestInit];
	assert.match(url, /\/accounts\/account\/workers\/scripts\/squicrates-edge-proxy\/settings$/);
	assert.equal(init.method, "PATCH");
	const sent = JSON.parse(await ((init.body as FormData).get("settings") as Blob).text());
	assert.deepEqual(sent.bindings, [
		{ name: "OLD_VM", type: "inherit" },
		{ name: "NEW_VM", type: "inherit" },
		{ name: "ACTIVE_VM", type: "plain_text", text: "NEW_VM" },
	]);
	assert.equal(sent.annotations["workers/message"], "NEW_VM by alice");
});

test("treats HTTP errors and success: false as failures", async () => {
	respond(new Response("", { status: 403 }));
	await assert.rejects(setRoute(env, "NEW_VM", "alice"), /403/);
	mock.restoreAll();
	respond(Response.json({ success: false }));
	await assert.rejects(setRoute(env, "NEW_VM", "alice"));
});

test("never moves traffic away from the fallback computer", async () => {
	for (const target of ["NEW_VM", "OLD_VM"]) {
		const request = respond(Response.json({ success: true }), "TEMP_VM");
		await assert.rejects(setRoute(env, target, "auto"), /temp-off/);
		assert.equal(request.callCount(), 1);
		mock.restoreAll();
	}
});

test("skips maintenance mode while the fallback computer serves the site", async () => {
	const request = respond(Response.json({ success: true }), "TEMP_VM");
	await setRoute(env, "MAINTENANCE", "alice");
	assert.equal(request.callCount(), 1);
});
