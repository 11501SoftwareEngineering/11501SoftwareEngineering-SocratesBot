import assert from "node:assert/strict";
import { test } from "node:test";
import { stopped } from "../src/conditions.ts";
import { RESTORE_LIMIT_MS } from "../src/model.ts";
import { Simulation, STEP_MS } from "./simulation.ts";

async function switching(prepare: (sim: Simulation) => void = () => {}) {
	const sim = new Simulation();
	await sim.run(4);
	prepare(sim);
	assert.equal(await sim.controller.begin("alice", false), "");
	return sim;
}
async function until(sim: Simulation, done: () => boolean, limit = 100) {
	for (let step = 0; step < limit && !done(); step++) await sim.run(1);
	assert.ok(done(), "not reached in time");
}
const phase = (sim: Simulation) => sim.controller.state.phase;

test("cancelling during an import starts the old VM only after the new one stopped", async () => {
	for (const restoreSteps of [0, 1, 5]) {
		for (let cancelAfter = 0; cancelAfter <= restoreSteps; cancelAfter++) {
			const sim = await switching((s) => (s.vms.NEW_VM.restoreSteps = restoreSteps));
			sim.vms.NEW_VM.tunnel = false;
			await until(sim, () => phase(sim) === "restoring");
			await sim.run(cancelAfter);
			assert.equal(await sim.controller.cancel(), "");
			await until(sim, () => phase(sim) === "serving");
			assert.equal(sim.route, "OLD_VM");
			assert.equal(sim.bothRunning, 0, `${restoreSteps} steps, cancel after ${cancelAfter}`);
		}
	}
});

test("a new VM that lost contact stops itself before the old VM resumes", async () => {
	const sim = await switching((s) => (s.vms.NEW_VM.tunnel = false));
	await until(sim, () => sim.vms.NEW_VM.backend);
	sim.vms.NEW_VM.connected = false;
	await until(sim, () => phase(sim) === "serving");
	assert.equal(sim.route, "OLD_VM");
	assert.equal(sim.bothRunning, 0);
});

test("returns to the old VM when the new one goes offline or keeps failing to import", async () => {
	const lost = await switching((s) => (s.vms.NEW_VM.restoreSteps = 5));
	await until(lost, () => phase(lost) === "restoring");
	await lost.run(1);
	lost.vms.NEW_VM.alive = false;
	await until(lost, () => phase(lost) === "serving", 20);
	assert.equal(lost.route, "OLD_VM");

	const failing = await switching((s) => (s.vms.NEW_VM.restoreSteps = 80));
	await until(failing, () => phase(failing) === "reverting");
	const { startedAt } = failing.controller.state.change ?? { startedAt: 0 };
	assert.ok(failing.now - startedAt < RESTORE_LIMIT_MS + 10 * STEP_MS);
	await until(failing, () => phase(failing) === "serving");
	assert.equal(failing.route, "OLD_VM");
	assert.equal(failing.bothRunning, 0);
});

test("a silent VM does not count as stopped when failover is off", async () => {
	const sim = new Simulation();
	await sim.run(4);
	sim.vms.OLD_VM.connected = false;
	await sim.run(20);
	assert.equal(sim.vms.OLD_VM.backend, true, "losing the switch page must not stop the site");
	await sim.controller.setAuto("on");
	sim.vms.OLD_VM.tunnel = false;
	await sim.run(40);
	assert.deepEqual(sim.restored, []);
	assert.ok(sim.subjects().includes("舊 VM 故障"));
	sim.vms.OLD_VM.alive = false;
	assert.equal(await sim.controller.begin("alice", true), "");
	await until(sim, () => sim.route === "NEW_VM");
});

test("does not fail over from a VM that never confirmed it shuts itself down", async () => {
	const sim = new Simulation();
	await sim.run(4);
	sim.vms.OLD_VM.tunnel = false;
	await sim.run(4);
	await sim.controller.setAuto("on");
	await sim.controller.tick();
	sim.vms.OLD_VM.connected = false;
	await sim.run(20);
	assert.equal(phase(sim), "serving");
	assert.equal(sim.route, "OLD_VM");
	assert.equal(sim.vms.OLD_VM.backend, true);
	const { state } = sim.controller;
	assert.equal(stopped(state, sim.now, "OLD_VM"), false, "silence is not proof of a stop");
});

test("failover continues after the standby was offline for a short time", async () => {
	const sim = new Simulation();
	await sim.run(4);
	await sim.controller.setAuto("on");
	await sim.run(2);
	sim.vms.OLD_VM.alive = false;
	await until(sim, () => phase(sim) === "draining");
	sim.vms.NEW_VM.alive = false;
	await sim.run(6);
	sim.vms.NEW_VM.alive = true;
	await until(sim, () => sim.route === "NEW_VM");
	assert.equal(sim.bothRunning, 0);
});

test("a cancel with a dead old VM allows another switch, and failover retries by itself", async () => {
	for (const auto of ["off", "on"] as const) {
		const sim = await switching((s) => (s.vms.NEW_VM.restoreSteps = 5));
		await until(sim, () => phase(sim) === "restoring");
		await sim.controller.setAuto(auto);
		sim.vms.OLD_VM.alive = false;
		await sim.controller.cancel();
		await sim.run(12);
		if (auto === "off") {
			assert.equal(phase(sim), "reverting");
			assert.equal(await sim.controller.begin("bob", true), "");
		}
		await until(sim, () => sim.route === "NEW_VM");
		assert.equal(sim.bothRunning, 0);
	}
});

test("explains the refusal when the backup is stale or missing", async () => {
	const sim = new Simulation();
	await sim.run(4);
	const { received } = sim.vms.NEW_VM;
	sim.vms.NEW_VM.received = null;
	sim.vms.OLD_VM.backend = false;
	await sim.run(1);
	assert.match(await sim.controller.begin("a", true), /沒有任何備份/);
	sim.vms.NEW_VM.received = received;
	await sim.run(14);
	assert.match(await sim.controller.begin("a", false), /超過 3 分鐘/);
	sim.vms.NEW_VM.backend = true;
	await sim.controller.report("NEW_VM", sim.vms.NEW_VM.report());
	assert.match(await sim.controller.begin("a", true), /還在執行/);
});

test("notifies about disk usage, agent errors, a broken standby, and a stuck switch", async () => {
	const sim = new Simulation();
	await sim.run(4);
	Object.assign(sim.vms.NEW_VM, { diskPercent: 90, error: "migrate 失敗" });
	await sim.run(1);
	sim.vms.NEW_VM.alive = false;
	await sim.run(4);
	sim.vms.NEW_VM.alive = true;
	await sim.run(1);
	sim.routeFails = true;
	await sim.controller.begin("alice", false);
	await sim.run(24);
	for (const text of ["磁碟快滿", "動作失敗", "備援失效", "切換超過 5 分鐘"]) {
		assert.ok(sim.subjects().some((subject) => subject.includes(text)), text);
	}
});
