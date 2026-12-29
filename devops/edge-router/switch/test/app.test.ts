import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { type AppEnv, app } from "../src/app.ts";
import { initialState } from "../src/model.ts";
import { viewOf } from "../src/view.ts";

const ORIGIN = "https://switch.example";
const SECRET = "s".repeat(32);
let calls: unknown[][];
let env: AppEnv;

function memoryKv() {
	const values = new Map<string, string>();
	return {
		get: async (key: string, type?: unknown) => {
			const value = values.get(key) ?? null;
			return value && type ? JSON.parse(value) : value;
		},
		put: async (key: string, value: string) => void values.set(key, value),
		delete: async (key: string) => void values.delete(key),
		list: async ({ prefix = "" } = {}) => ({
			keys: [...values.keys()].filter((key) => key.startsWith(prefix)).map((name) => ({ name })),
			list_complete: true,
		}),
	} as unknown as AppEnv["TOKENS"];
}

beforeEach(() => {
	calls = [];
	const record = (name: string, result: unknown) => async (...args: unknown[]) => {
		calls.push([name, ...args]);
		return result as never;
	};
	env = {
		PATTERN_SECRET: SECRET,
		TOKENS: memoryKv(),
		AGENT_TOKEN_OLD_VM: "old-token",
		AGENT_TOKEN_NEW_VM: "new-token",
		controller: {
			view: async () => viewOf(initialState(), Date.now()),
			begin: record("begin", ""),
			cancel: record("cancel", ""),
			setAuto: record("setAuto", undefined),
			report: record("report", { action: "serve" }),
		},
	};
});

const send = (path: string, init?: RequestInit) => app.request(`${ORIGIN}${path}`, init, env);
const post = (path: string, token: string, fields: Record<string, string> = {}, origin = ORIGIN) =>
	send(path, {
		method: "POST",
		headers: { Cookie: `pattern_admin=${token}`, Origin: origin },
		body: new URLSearchParams(fields),
	});
const get = (path: string, token: string) => send(path, { headers: { Cookie: `pattern_admin=${token}` } });

async function owner(): Promise<string> {
	const response = await send("/admin/bootstrap", {
		method: "POST",
		headers: { "X-Pattern-Secret": SECRET, "Content-Type": "application/json" },
		body: JSON.stringify({ name: "擁有者" }),
	});
	return ((await response.json()) as { token: string }).token;
}
async function member(ownerToken: string): Promise<{ token: string; jti: string }> {
	const response = await send("/admin/manage/tokens", {
		method: "POST",
		headers: { Authorization: `Bearer ${ownerToken}`, "Content-Type": "application/json" },
		body: JSON.stringify({ name: "組員", days: 7 }),
	});
	return (await response.json()) as { token: string; jti: string };
}

test("members can view, switch, and cancel, recorded under their token name", async () => {
	const { token } = await member(await owner());
	const page = await (await get("/admin/", token)).text();
	assert.match(page, /舊 VM/);
	assert.doesNotMatch(page, /管理 PAT|name="mode"/);
	assert.equal((await post("/admin/switch", token)).status, 303);
	assert.equal((await post("/admin/switch", token, { force: "yes" })).status, 303);
	assert.equal((await post("/admin/cancel", token)).status, 303);
	assert.deepEqual(calls, [["begin", "組員", false], ["begin", "組員", true], ["cancel"]]);
});

test("members cannot manage tokens or change automatic failover", async () => {
	const { token } = await member(await owner());
	assert.equal((await get("/admin/manage/tokens", token)).status, 403);
	assert.equal((await post("/admin/auto", token, { mode: "on" })).status, 403);
	assert.deepEqual(calls, []);
});

test("owners can change automatic failover, and unknown modes are rejected", async () => {
	const token = await owner();
	assert.match(await (await get("/admin/", token)).text(), /管理 PAT/);
	assert.equal((await post("/admin/auto", token, { mode: "on" })).status, 303);
	assert.equal((await post("/admin/auto", token, { mode: "x" })).status, 400);
	assert.deepEqual(calls, [["setAuto", "on"]]);
});

test("missing or revoked tokens, cross-site requests, and agent tokens cannot switch", async () => {
	const ownerToken = await owner();
	const { token, jti } = await member(ownerToken);
	assert.equal((await post("/admin/switch", token, {}, "https://evil.example")).status, 403);
	await send(`/admin/manage/tokens/${jti}/revoke`, {
		method: "POST",
		headers: { Authorization: `Bearer ${ownerToken}` },
	});
	for (const bad of [token, "", "old-token"]) {
		assert.ok([302, 303, 401, 403].includes((await post("/admin/switch", bad)).status));
	}
	assert.deepEqual(calls, []);
});

test("shows why a switch is not possible", async () => {
	env.controller.begin = async () => "正在切換中";
	const response = await post("/admin/switch", await owner());
	assert.equal(response.status, 409);
	assert.match(await response.text(), /正在切換中/);
});

test("shows the stage of a switch and the actions that are possible in it", async () => {
	const token = await owner();
	const change = { id: "1", from: "OLD_VM", to: "NEW_VM", by: "a", lossy: false, confirmed: false, startedAt: 0 } as const;
	const page = async (phase: "draining" | "reverting" | "restoring" | "opening", closed = true) => {
		env.controller.view = async () => {
			const report = { backend: false, fence: true, received: { stamp: "20260101T000000Z", sha: "a" }, drained: null, taken: null, diskPercent: 1, error: "", revision: "", problem: "", backupTooNew: false, rehearsal: null, at: Date.now(), ordered: "standby" } as const;
			return viewOf({ ...initialState(), phase, closed, change, reports: { NEW_VM: report } }, Date.now());
		};
		return (await get("/admin/", token)).text();
	};
	const reverting = await page("reverting");
	assert.match(reverting, /href="\/admin\/switch"/);
	assert.doesNotMatch(reverting, /取消切換/);
	const restoring = await page("restoring");
	assert.doesNotMatch(restoring, /href="\/admin\/switch"/);
	assert.match(restoring, /取消切換/);

	const current = (text: string) => text.match(/aria-current="step">([^<]+)/)?.[1];
	assert.equal(current(await page("draining", false)), "進入維護");
	assert.equal(current(await page("draining")), "最後備份");
	assert.equal(current(restoring), "匯入啟動");
	assert.equal(restoring.match(/class="done"/g)?.length, 2);
	assert.equal(current(await page("opening")), "開放流量");
	assert.doesNotMatch(reverting, /class="stages"/);
});

test("escapes token names so they cannot inject HTML", async () => {
	const response = await send("/admin/bootstrap", {
		method: "POST",
		headers: { "X-Pattern-Secret": SECRET, "Content-Type": "application/json" },
		body: JSON.stringify({ name: "<img src=x>" }),
	});
	const { token } = (await response.json()) as { token: string };
	assert.doesNotMatch(await (await get("/admin/", token)).text(), /<img/);
});

test("identifies agents by token and rejects malformed reports", async () => {
	const report = (token: string, body: unknown) =>
		send("/agent/report", {
			method: "POST",
			headers: { Authorization: `Bearer ${token}` },
			body: JSON.stringify(body),
		});
	const valid = { backend: true, fence: false, received: { stamp: "bad", sha: "bad" }, diskPercent: 40 };
	assert.equal((await report("wrong", valid)).status, 401);
	assert.equal((await report("", valid)).status, 401);
	assert.equal((await report("new-token", { backend: "yes" })).status, 400);
	assert.equal((await report("new-token", valid)).status, 200);
	const empty = { received: null, drained: null, taken: null, error: "", problem: "" };
	const versions = { revision: "", backupTooNew: false, rehearsal: null };
	assert.deepEqual(calls, [
		["report", "NEW_VM", { backend: true, fence: false, diskPercent: 40, ...empty, ...versions }],
	]);
});

test("serves the favicon without a login", async () => {
	const response = await send("/favicon.ico");
	assert.equal(response.status, 200);
	assert.equal(response.headers.get("Content-Type"), "image/x-icon");
	assert.deepEqual([...new Uint8Array(await response.arrayBuffer()).slice(0, 4)], [0, 0, 1, 0]);
});
