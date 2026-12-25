import assert from "node:assert/strict";
import { test } from "node:test";
import { Simulation } from "./simulation.ts";

test("手動切換：先關流量、取得最後一份備份，再開放新主機", async () => {
	const sim = new Simulation();
	await sim.run(4);
	assert.equal(await sim.controller.begin("alice", false), "");
	assert.equal(sim.route, "MAINTENANCE");
	await sim.run(4);
	assert.equal(sim.route, "NEW_VM");
	assert.equal(sim.controller.state.phase, "serving");
	assert.equal(sim.controller.state.active, "NEW_VM");
	assert.deepEqual(sim.restored, [sim.vms.OLD_VM.drained?.sha]);
	assert.equal(sim.vms.OLD_VM.backend, false);
	assert.equal(sim.bothRunning, 0);
	assert.deepEqual(sim.savedWhenRouting, ["draining", "opening"], "改流量方向前要先存檔");
	assert.deepEqual(sim.subjects(), ["已切換到新 VM"]);
	assert.match(sim.mails[0].text, /操作者：alice[\s\S]*沒有遺失資料/);
});

test("切過去之後可以再切回來", async () => {
	const sim = new Simulation();
	await sim.run(4);
	await sim.controller.begin("alice", false);
	await sim.run(20);
	assert.equal(await sim.controller.begin("bob", false), "");
	await sim.run(4);
	assert.equal(sim.route, "OLD_VM");
	assert.equal(sim.bothRunning, 0);
});

test("最後一份備份沒送到新主機時不會繼續，可以取消", async () => {
	const sim = new Simulation();
	await sim.run(4);
	await sim.controller.begin("alice", false);
	const received = sim.vms.NEW_VM.received;
	await sim.run(1);
	for (let step = 0; step < 8; step++) {
		sim.vms.NEW_VM.received = received;
		await sim.run(1);
	}
	assert.equal(sim.controller.state.phase, "draining");
	assert.deepEqual(sim.restored, []);
	assert.equal(await sim.controller.cancel(), "");
	await sim.run(3);
	assert.equal(sim.route, "OLD_VM");
	assert.equal(sim.controller.state.active, "OLD_VM");
	assert.equal(sim.vms.OLD_VM.backend, true);
	assert.equal(sim.bothRunning, 0);
});

test("新主機已啟動後取消：先停新主機，舊主機才恢復", async () => {
	const sim = new Simulation();
	await sim.run(4);
	await sim.controller.begin("alice", false);
	sim.vms.NEW_VM.tunnel = false;
	await sim.run(6);
	assert.equal(sim.controller.state.phase, "restoring");
	assert.equal(sim.vms.NEW_VM.backend, true);
	await sim.controller.cancel();
	await sim.run(4);
	assert.equal(sim.route, "OLD_VM");
	assert.equal(sim.vms.NEW_VM.backend, false);
	assert.equal(sim.bothRunning, 0);
});

test("Cloudflare API 失敗時不停機，恢復後繼續", async () => {
	const sim = new Simulation();
	await sim.run(4);
	sim.routeFails = true;
	await sim.controller.begin("alice", false);
	await sim.run(4);
	assert.equal(sim.vms.OLD_VM.backend, true);
	assert.equal(sim.subjects().filter((subject) => subject === "無法更改流量方向").length, 1);
	sim.routeFails = false;
	await sim.run(6);
	assert.equal(sim.route, "NEW_VM");
});

test("改成維護中時逾時但已生效，取消後仍會恢復流量", async () => {
	const sim = new Simulation();
	await sim.run(4);
	sim.routeFails = true;
	await sim.controller.begin("alice", false);
	sim.route = "MAINTENANCE";
	sim.routeFails = false;
	await sim.controller.cancel();
	assert.equal(sim.route, "OLD_VM");
	assert.equal(sim.controller.state.phase, "serving");
});

test("Durable Object 在任何一步重新啟動都能接著做完", async () => {
	for (let restartAt = 0; restartAt < 5; restartAt++) {
		const sim = new Simulation();
		await sim.run(4);
		await sim.controller.begin("alice", false);
		await sim.run(restartAt);
		sim.restart();
		await sim.run(6);
		assert.equal(sim.route, "NEW_VM", `restart at ${restartAt}`);
		assert.equal(sim.restored.length, 1);
		assert.equal(sim.bothRunning, 0);
	}
});

test("不能切換的情況", async () => {
	const sim = new Simulation();
	assert.match(await sim.controller.begin("a", true), /新 VM 的代理程式離線/);
	await sim.run(4);
	sim.now += 4 * 60_000;
	sim.vms.OLD_VM.alive = false;
	await sim.run(1);
	assert.match(await sim.controller.begin("a", false), /舊 VM 的代理程式離線/);
	assert.equal(await sim.controller.begin("a", true), "");
	assert.match(await sim.controller.begin("a", true), /正在切換中/);
});
