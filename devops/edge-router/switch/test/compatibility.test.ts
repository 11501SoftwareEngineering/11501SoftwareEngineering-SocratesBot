import assert from "node:assert/strict";
import { test } from "node:test";
import { statusPage } from "../src/pages.ts";
import { viewOf } from "../src/view.ts";
import { Simulation } from "./simulation.ts";

async function versions(oldVm: string, newVm: string) {
	const sim = new Simulation();
	sim.vms.OLD_VM.revision = oldVm;
	sim.vms.NEW_VM.revision = newVm;
	await sim.run(4);
	return sim;
}
const begin = (sim: Simulation, force = false) => sim.controller.begin("alice", force);
const passed = (to: string, live = false) => ({ to, live, upgrade: "", downgrade: "" });
const view = (sim: Simulation) => viewOf(sim.controller.state, sim.now);

test("a VM whose backend cannot start never stops the running one", async () => {
	const sim = await versions("a", "a");
	sim.vms.NEW_VM.problem = "ANTHROPIC_API_KEY Field required";
	await sim.run(1);
	assert.match(await begin(sim), /ANTHROPIC_API_KEY/);
	assert.match(await begin(sim, true), /ANTHROPIC_API_KEY/);
	assert.equal(sim.route, "OLD_VM");
	assert.ok(sim.vms.OLD_VM.backend);
	assert.ok(sim.subjects().includes("新 VM 無法接手"));
});

test("switching to newer code waits for a successful migration rehearsal", async () => {
	const sim = await versions("a", "b");
	assert.match(await begin(sim), /還在試跑 migration/);
	sim.vms.NEW_VM.rehearsal = { ...passed("a"), upgrade: "bad column" };
	await sim.run(1);
	assert.match(await begin(sim), /bad column/);
	sim.vms.NEW_VM.rehearsal = passed("a");
	await sim.run(1);
	assert.equal(await begin(sim), "");
	await sim.run(6);
	assert.equal(sim.route, "NEW_VM");
});

test("warns before the switch when there will be no way back", async () => {
	const sim = await versions("a", "b");
	sim.vms.NEW_VM.rehearsal = { ...passed("a"), downgrade: "cannot downgrade" };
	await sim.run(1);
	assert.match(view(sim).returnWarning, /cannot downgrade/);
	assert.equal(view(sim).blocked, "");
});

test("switching back to older code needs a successful downgrade rehearsal", async () => {
	const sim = await versions("b", "a");
	sim.vms.NEW_VM.backupTooNew = true;
	await sim.run(1);
	assert.match(await begin(sim), /還在試跑資料庫降版/);
	sim.vms.OLD_VM.rehearsal = passed("something else", true);
	await sim.run(1);
	assert.match(await begin(sim), /還在試跑資料庫降版/);
	sim.vms.OLD_VM.rehearsal = passed("a");
	await sim.run(1);
	assert.match(await begin(sim), /還在試跑資料庫降版/, "a rehearsal from before the switch");
	sim.vms.OLD_VM.rehearsal = { ...passed("a", true), downgrade: "duplicate key" };
	await sim.run(1);
	assert.match(await begin(sim), /duplicate key/);
	sim.vms.OLD_VM.rehearsal = passed("a", true);
	await sim.run(1);
	const command = await sim.controller.report("OLD_VM", sim.vms.OLD_VM.report());
	assert.equal(command.revision, "a");
	assert.equal(command.active, true);
	assert.equal(await begin(sim), "");
	await sim.run(6);
	assert.equal(sim.route, "NEW_VM");
});

test("can switch back while the backend of the newer version is down", async () => {
	const sim = await versions("b", "a");
	sim.vms.NEW_VM.backupTooNew = true;
	sim.vms.OLD_VM.backend = false;
	await sim.run(16);
	assert.match(await begin(sim), /超過 3 分鐘沒有新備份/);
	assert.match(await begin(sim, true), /重新啟動舊 VM 的 backend/);
	sim.vms.OLD_VM.rehearsal = passed("a", true);
	await sim.run(1);
	const page = String(await statusPage(view(sim), { name: "alice", owner: false }));
	assert.match(page, /href="\/admin\/switch"/);
	assert.equal(await begin(sim), "");
	await sim.run(6);
	assert.equal(sim.route, "NEW_VM");
});

test("cannot switch back while the running VM fails to send backups", async () => {
	const sim = await versions("b", "a");
	sim.vms.NEW_VM.backupTooNew = true;
	sim.vms.OLD_VM.rehearsal = passed("a", true);
	sim.linkFails = true;
	await sim.run(16);
	assert.match(await begin(sim), /超過 3 分鐘沒有新備份/);
	assert.match(await begin(sim, true), /恢復備份/);
	assert.equal(sim.route, "OLD_VM");
	sim.linkFails = false;
	await sim.run(1);
	assert.equal(await begin(sim), "");
});

test("never fails over to code that is older than the backup", async () => {
	const sim = await versions("b", "a");
	sim.vms.NEW_VM.backupTooNew = true;
	await sim.controller.setAuto("on");
	await sim.run(1);
	sim.vms.OLD_VM.alive = false;
	await sim.run(20);
	assert.equal(sim.controller.state.phase, "serving");
	assert.match(await begin(sim, true), /程式比備份舊/);
});

test("agents that do not report versions yet can still switch", async () => {
	const sim = await versions("", "b");
	assert.equal(await begin(sim), "");
});
