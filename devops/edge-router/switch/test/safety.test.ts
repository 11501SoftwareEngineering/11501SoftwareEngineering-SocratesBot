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
	assert.ok(done(), "沒有在時限內達成");
}
const phase = (sim: Simulation) => sim.controller.state.phase;

test("匯入途中取消：等匯入結束並停止後，舊主機才啟動", async () => {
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

test("接手後失聯的新主機會自行停止，舊主機才恢復", async () => {
	const sim = await switching((s) => (s.vms.NEW_VM.tunnel = false));
	await until(sim, () => sim.vms.NEW_VM.backend);
	sim.vms.NEW_VM.connected = false;
	await until(sim, () => phase(sim) === "serving");
	assert.equal(sim.route, "OLD_VM");
	assert.equal(sim.bothRunning, 0);
});

test("匯入時新主機離線或一直失敗，自動恢復舊主機", async () => {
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

test("沒開自動切換時，主機失聯不代表已停止", async () => {
	const sim = new Simulation();
	await sim.run(4);
	sim.vms.OLD_VM.connected = false;
	await sim.run(20);
	assert.equal(sim.vms.OLD_VM.backend, true, "切換頁連不上不該讓網站停止");
	await sim.controller.setAuto("on");
	sim.vms.OLD_VM.tunnel = false;
	await sim.run(40);
	assert.deepEqual(sim.restored, []);
	assert.ok(sim.subjects().includes("舊 VM 故障"));
	sim.vms.OLD_VM.alive = false;
	assert.equal(await sim.controller.begin("alice", true), "");
	await until(sim, () => sim.route === "NEW_VM");
});

test("主機還沒回報會自行停止就失聯時，自動切換不接手", async () => {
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
	assert.equal(stopped(state, sim.now, "OLD_VM"), false, "失聯不等於已停止");
});

test("自動切換時待命機短暫離線，恢復後繼續接手", async () => {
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

test("取消後舊主機無法恢復：可以再切換；開啟自動切換時會自動再試", async () => {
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

test("備份過舊或沒有備份時的拒絕原因", async () => {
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

test("磁碟、代理程式錯誤、備援失效、切換卡住都會通知", async () => {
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
