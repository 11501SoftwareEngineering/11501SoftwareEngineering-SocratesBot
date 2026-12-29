import { backupIsFresh, blocker, online } from "./conditions.ts";
import {
	BACKUP_MAX_AGE_MS,
	DISK_LIMIT_PERCENT,
	FAILURES_TO_ACT,
	other,
	STUCK_MS,
	type State,
	VM_NAMES,
} from "./model.ts";
import type { Notifier } from "./notifier.ts";

export function watch(state: State, now: number, notifier: Notifier): void {
	const { active, change, phase, closed } = state;
	notifier.check(
		change !== null && now - change.startedAt > STUCK_MS,
		"stuck",
		"切換超過 5 分鐘還沒完成",
		`目前步驟：${phase}。網站${closed ? "維護中" : "仍在服務"}，請到切換頁處理。`,
	);
	if (phase !== "serving") return;

	notifier.check(
		state.failures >= FAILURES_TO_ACT,
		"active",
		`${VM_NAMES[active]} 故障`,
		`健康檢查連續失敗，沒有切換。原因：${blocker(state, now, true) || "自動切換未啟用，或不符合條件"}`,
	);
	if (state.failures === 0) notifier.clear("observe");

	const standby = other(active);
	if (!state.last || now - state.last.at > BACKUP_MAX_AGE_MS) {
		const connected = online(state, now, standby);
		notifier.check(
			!connected || !backupIsFresh(state, now, standby),
			"standby",
			"備援失效",
			`${VM_NAMES[standby]} ${connected ? "超過 3 分鐘沒有收到新備份" : "的代理程式離線"}。`,
		);
	}
	const { problem, backupTooNew } = state.reports[standby] ?? {};
	notifier.check(
		Boolean(problem || backupTooNew),
		"unready",
		`${VM_NAMES[standby]} 無法接手`,
		problem || "它的程式比主機舊。主機故障時無法接手。確認新版本沒有問題後，在它上面執行 make deploy-standby；執行後就不能切回舊版。",
	);
	for (const vm of [active, standby]) {
		const report = state.reports[vm];
		if (!report) continue;
		const { diskPercent, error } = report;
		notifier.check(
			diskPercent > DISK_LIMIT_PERCENT,
			"disk",
			`${VM_NAMES[vm]} 磁碟快滿`,
			`已使用 ${diskPercent}%。`,
			vm,
		);
		notifier.check(error !== "", "error", `${VM_NAMES[vm]} 的動作失敗`, error, vm);
	}
}
