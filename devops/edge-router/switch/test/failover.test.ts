import assert from "node:assert/strict";
import { test } from "node:test";
import { FENCED_MS } from "../src/model.ts";
import { Simulation } from "./simulation.ts";

async function serving(auto: "off" | "observe" | "on") {
	const sim = new Simulation();
	await sim.run(4);
	await sim.controller.setAuto(auto);
	await sim.run(2);
	return sim;
}

test("takes over a dead VM only after it must have stopped writing", async () => {
	const sim = await serving("on");
	sim.vms.OLD_VM.alive = false;
	const died = sim.vms.OLD_VM.lastContact;
	for (let step = 0; step < 20 && sim.restored.length === 0; step++) await sim.run(1);
	assert.equal(sim.restored.length, 1);
	assert.ok(sim.now - died > FENCED_MS, "must not take over inside the fencing window");
	await sim.run(2);
	assert.equal(sim.route, "NEW_VM");
	assert.ok(sim.now - died < 4 * 60_000);
	const mail = sim.mails.find(({ subject }) => subject.includes("已切換"));
	assert.match(mail?.text ?? "", /操作者：auto[\s\S]*可能遺失/);
});

test("loses no data when only the tunnel fails", async () => {
	const sim = await serving("on");
	sim.vms.OLD_VM.tunnel = false;
	await sim.run(8);
	assert.equal(sim.route, "NEW_VM");
	assert.deepEqual(sim.restored, [sim.vms.OLD_VM.drained?.sha]);
	assert.equal(sim.bothRunning, 0);
	assert.match(sim.mails.at(-1)?.text ?? "", /沒有遺失資料/);
});

test("a recovered old VM stays on standby", async () => {
	const sim = await serving("on");
	sim.vms.OLD_VM.alive = false;
	await sim.run(15);
	sim.vms.OLD_VM.alive = true;
	await sim.run(4);
	assert.equal(sim.route, "NEW_VM");
	assert.equal(sim.vms.OLD_VM.backend, false);
});

for (const auto of ["off", "observe"] as const) {
	test(`only notifies when automatic failover is ${auto}`, async () => {
		const sim = await serving(auto);
		sim.vms.OLD_VM.tunnel = false;
		await sim.run(10);
		assert.equal(sim.route, "OLD_VM");
		assert.ok(sim.subjects().includes("舊 VM 故障"));
		assert.equal(sim.subjects().includes("原本會自動切換"), auto === "observe");
	});
}

test("does not fail over on a short failure, when both VMs are down, or right after a switch", async () => {
	const brief = await serving("on");
	brief.vms.OLD_VM.tunnel = false;
	await brief.run(2);
	brief.vms.OLD_VM.tunnel = true;
	await brief.run(2);
	assert.equal(brief.route, "OLD_VM");

	const both = await serving("on");
	both.vms.OLD_VM.alive = false;
	both.vms.NEW_VM.alive = false;
	await both.run(20);
	assert.deepEqual(both.restored, []);
	both.vms.OLD_VM.alive = true;
	await both.run(4);
	assert.equal(both.route, "OLD_VM", "the site must recover with the old VM");

	const cooldown = await serving("on");
	await cooldown.controller.begin("alice", false);
	await cooldown.run(6);
	cooldown.vms.NEW_VM.tunnel = false;
	await cooldown.run(12);
	assert.equal(cooldown.controller.state.active, "NEW_VM");
	await cooldown.run(40);
	assert.equal(cooldown.controller.state.active, "OLD_VM");
});

test("sends one email per hour for the same failure and one on recovery", async () => {
	const sim = await serving("off");
	sim.vms.OLD_VM.tunnel = false;
	await sim.run(4 * 60 * 2 + 4);
	const count = (text: string) => sim.subjects().filter((subject) => subject === text).length;
	assert.equal(count("舊 VM 故障"), 3);
	sim.vms.OLD_VM.tunnel = true;
	await sim.run(4);
	assert.equal(count("已恢復：主機故障"), 1);
});

test("a failed email does not block the switch and is sent later", async () => {
	const sim = await serving("off");
	sim.mailFails = true;
	await sim.controller.begin("alice", false);
	await sim.run(6);
	assert.equal(sim.route, "NEW_VM");
	assert.deepEqual(sim.mails, []);
	sim.mailFails = false;
	await sim.run(1);
	assert.deepEqual(sim.subjects(), ["已切換到新 VM"]);
});

test("starts a recovered standby VM while the fallback computer keeps the traffic", async () => {
	const sim = new Simulation();
	await sim.run(4);
	sim.vms.OLD_VM.alive = sim.vms.NEW_VM.alive = false;
	sim.route = "TEMP_VM";
	await sim.run(8);
	sim.vms.NEW_VM.alive = true;
	await sim.run(1);
	assert.equal(await sim.controller.begin("alice", true), "");
	await sim.run(12);
	assert.ok(sim.vms.NEW_VM.serving);
	assert.equal(sim.route, "TEMP_VM");
	assert.equal(sim.controller.state.phase, "opening");

	sim.route = "NEW_VM"; // temp-off
	await sim.run(2);
	assert.equal(sim.controller.state.phase, "serving");
	assert.equal(sim.controller.state.active, "NEW_VM");
	assert.equal(sim.bothRunning, 0);
});
