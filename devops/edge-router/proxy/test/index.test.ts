import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import worker, { type Env } from "../src/index.ts";

const env = (ACTIVE_VM: string): Env => ({ ACTIVE_VM, OLD_VM: "old.example", NEW_VM: "new.example" });
const upstream = (response = new Response("ok")) =>
	mock.method(globalThis, "fetch", async () => response).mock;

afterEach(() => mock.restoreAll());

for (const [active, host] of [
	["OLD_VM", "old.example"],
	["NEW_VM", "new.example"],
	["TEMP_VM", "squicrates-temp.tsou.me"],
]) {
	test(`${active} 送到 ${host}，請求內容不變`, async () => {
		const calls = upstream();
		await worker.fetch(
			new Request("https://squicrates.example/api/v1/x?a=1&b=%2F", {
				method: "POST",
				body: "內容",
				headers: { Cookie: "session=1" },
			}),
			env(active),
		);
		const [sent] = calls.calls[0].arguments as unknown as [Request];
		assert.equal(sent.url, `https://${host}/api/v1/x?a=1&b=%2F`);
		assert.equal(sent.method, "POST");
		assert.equal(sent.headers.get("Cookie"), "session=1");
		assert.equal(await sent.text(), "內容");
	});
}

test("上游的回應原樣回傳", async () => {
	const response = new Response(null, { status: 302, headers: { Location: "/login" } });
	upstream(response);
	assert.equal(await worker.fetch(new Request("https://x.example/"), env("OLD_VM")), response);
});

for (const active of ["MAINTENANCE", "", "typo"]) {
	test(`ACTIVE_VM=${active || "（空白）"} 時回維護中，不送到任何 VM`, async () => {
		const calls = upstream();
		const api = await worker.fetch(new Request("https://x.example/api/v1/me"), env(active));
		assert.equal(api.status, 503);
		assert.deepEqual(await api.json(), { detail: "maintenance" });
		const page = await worker.fetch(new Request("https://x.example/teacher"), env(active));
		assert.equal(page.status, 503);
		assert.match(await page.text(), /系統維護中/);
		assert.equal(calls.callCount(), 0);
	});
}
