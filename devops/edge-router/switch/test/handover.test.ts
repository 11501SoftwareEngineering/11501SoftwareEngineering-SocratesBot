import assert from "node:assert/strict";
import { test } from "node:test";
import { DRAIN_LIMIT_MS, OWN_DATABASE } from "../src/model.ts";
import { viewOf } from "../src/view.ts";
import { Simulation, STEP_MS } from "./simulation.ts";

async function serving(auto?: "on") {
	const sim = new Simulation();
	await sim.run(4);
	if (auto) {
		await sim.controller.setAuto(auto);
		await sim.run(2);
	}
	return sim;
}
async function until(sim: Simulation, done: () => boolean, limit = 60) {
	for (let step = 0; step < limit && !done(); step++) await sim.run(1);
	assert.ok(done(), "not reached in time");
}

test("a VM lost while failover was off is not treated as stopped when failover is on again", async () => {
	const sim = await serving("on");
	await sim.controller.setAuto("off");
	await sim.run(1);
	Object.assign(sim.vms.OLD_VM, { connected: false, tunnel: false });
	await sim.run(1);
	await sim.controller.setAuto("on");
	await sim.run(20);
	assert.equal(sim.bothRunning, 0);
	assert.equal(sim.route, "OLD_VM");
});

test("the old VM takes over with its own database when the new VM fails right after a switch", async () => {
	for (const received of [null, { stamp: "20250101T000000Z", sha: "old" }]) {
		const sim = await serving();
		await sim.controller.begin("alice", false);
		await until(sim, () => sim.route === "NEW_VM");
		sim.vms.NEW_VM.alive = false;
		sim.vms.OLD_VM.received = received;
		await sim.run(4);
		assert.match(viewOf(sim.controller.state, sim.now).forceLoss, /自己的資料庫/);
		assert.equal(await sim.controller.begin("alice", true), "");
		await until(sim, () => sim.route === "OLD_VM");
		assert.equal(sim.restored.at(-1), OWN_DATABASE);
		assert.ok(sim.mails.some(({ text }) => text.includes("自己的資料庫")));
	}
});

test("uses the new VM's backup when one arrived after the switch", async () => {
	const sim = await serving();
	await sim.controller.begin("alice", false);
	await until(sim, () => sim.route === "NEW_VM");
	await sim.run(4);
	sim.vms.NEW_VM.alive = false;
	await sim.run(4);
	assert.equal(await sim.controller.begin("alice", true), "");
	await until(sim, () => sim.route === "OLD_VM");
	assert.equal(sim.restored.at(-1), null);
});

test("a manual switch returns to the old VM when the final backup never arrives", async () => {
	const sim = await serving();
	sim.linkFails = true;
	await sim.controller.begin("alice", false);
	await until(sim, () => sim.controller.state.phase === "serving", DRAIN_LIMIT_MS / STEP_MS + 8);
	assert.equal(sim.route, "OLD_VM");
	assert.equal(sim.vms.OLD_VM.backend, true);
	assert.deepEqual(sim.restored, []);
	assert.equal(sim.bothRunning, 0);
});

test("failover waits longer for an old VM that is still handing over", async () => {
	const slow = await serving("on");
	Object.assign(slow.vms.OLD_VM, { tunnel: false, drainSteps: 12 });
	await until(slow, () => slow.route === "NEW_VM");
	assert.deepEqual(slow.restored, [slow.vms.OLD_VM.drained?.sha]);
	assert.match(slow.mails.at(-1)?.text ?? "", /沒有遺失資料/);

	const stuck = await serving("on");
	stuck.vms.OLD_VM.tunnel = false;
	stuck.linkFails = true;
	await until(stuck, () => stuck.route === "NEW_VM");
	assert.deepEqual(stuck.restored, [null]);
	assert.equal(stuck.bothRunning, 0);
});
