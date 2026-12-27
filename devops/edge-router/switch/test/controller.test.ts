import assert from "node:assert/strict";
import { test } from "node:test";
import { Simulation } from "./simulation.ts";

test("manual switch closes the site and takes the final backup before it opens the new VM", async () => {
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
	assert.deepEqual(sim.savedWhenRouting, ["draining", "opening"], "state must be saved before the route changes");
	assert.deepEqual(sim.subjects(), ["已切換到新 VM"]);
	assert.match(sim.mails[0].text, /操作者：alice[\s\S]*沒有遺失資料/);
});

test("can switch back after a switch", async () => {
	const sim = new Simulation();
	await sim.run(4);
	await sim.controller.begin("alice", false);
	await sim.run(20);
	assert.equal(await sim.controller.begin("bob", false), "");
	await sim.run(4);
	assert.equal(sim.route, "OLD_VM");
	assert.equal(sim.bothRunning, 0);
});

test("waits for the final backup to reach the new VM, and can be cancelled", async () => {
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

test("cancelling after the new VM started stops it before the old VM resumes", async () => {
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

test("keeps serving while the Cloudflare API fails, then continues", async () => {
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

test("cancelling restores the route when a timed-out maintenance change took effect", async () => {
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

test("finishes the switch after a Durable Object restart at any step", async () => {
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

test("refuses to switch when it is not possible", async () => {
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
