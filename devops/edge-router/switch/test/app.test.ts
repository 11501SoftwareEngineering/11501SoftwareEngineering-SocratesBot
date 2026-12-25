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

test("成員可以看狀態、切換、取消，紀錄使用 PAT 的名稱", async () => {
	const { token } = await member(await owner());
	const page = await (await get("/admin/", token)).text();
	assert.match(page, /舊 VM/);
	assert.doesNotMatch(page, /管理 PAT|name="mode"/);
	assert.equal((await post("/admin/switch", token)).status, 303);
	assert.equal((await post("/admin/switch", token, { force: "yes" })).status, 303);
	assert.equal((await post("/admin/cancel", token)).status, 303);
	assert.deepEqual(calls, [["begin", "組員", false], ["begin", "組員", true], ["cancel"]]);
});

test("成員不能管理 PAT，也不能改自動切換", async () => {
	const { token } = await member(await owner());
	assert.equal((await get("/admin/manage/tokens", token)).status, 403);
	assert.equal((await post("/admin/auto", token, { mode: "on" })).status, 403);
	assert.deepEqual(calls, []);
});

test("擁有者可以改自動切換，不接受不認得的模式", async () => {
	const token = await owner();
	assert.match(await (await get("/admin/", token)).text(), /管理 PAT/);
	assert.equal((await post("/admin/auto", token, { mode: "on" })).status, 303);
	assert.equal((await post("/admin/auto", token, { mode: "x" })).status, 400);
	assert.deepEqual(calls, [["setAuto", "on"]]);
});

test("沒有 PAT、已撤銷、跨站請求、代理程式的 token 都不能切換", async () => {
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

test("不能切換時顯示原因", async () => {
	env.controller.begin = async () => "正在切換中";
	const response = await post("/admin/switch", await owner());
	assert.equal(response.status, 409);
	assert.match(await response.text(), /正在切換中/);
});

test("取消卡住時仍可以切換，匯入時只能取消", async () => {
	const token = await owner();
	const change = { id: "1", from: "OLD_VM", to: "NEW_VM", by: "a", lossy: false, confirmed: false, startedAt: 0 } as const;
	const page = async (phase: "reverting" | "restoring") => {
		env.controller.view = async () => {
			const report = { backend: false, fence: true, received: { stamp: "20260101T000000Z", sha: "a" }, drained: null, taken: null, diskPercent: 1, error: "", at: Date.now(), ordered: "standby" } as const;
			return viewOf({ ...initialState(), phase, change, reports: { NEW_VM: report } }, Date.now());
		};
		return (await get("/admin/", token)).text();
	};
	const reverting = await page("reverting");
	assert.match(reverting, /href="\/admin\/switch"/);
	assert.doesNotMatch(reverting, /取消切換/);
	const restoring = await page("restoring");
	assert.doesNotMatch(restoring, /href="\/admin\/switch"/);
	assert.match(restoring, /取消切換/);
});

test("PAT 名稱會跳脫，不能注入 HTML", async () => {
	const response = await send("/admin/bootstrap", {
		method: "POST",
		headers: { "X-Pattern-Secret": SECRET, "Content-Type": "application/json" },
		body: JSON.stringify({ name: "<img src=x>" }),
	});
	const { token } = (await response.json()) as { token: string };
	assert.doesNotMatch(await (await get("/admin/", token)).text(), /<img/);
});

test("代理程式由 token 判斷身分，格式不對就拒絕", async () => {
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
	assert.deepEqual(calls, [
		["report", "NEW_VM", { backend: true, fence: false, received: null, drained: null, taken: null, diskPercent: 40, error: "" }],
	]);
});
