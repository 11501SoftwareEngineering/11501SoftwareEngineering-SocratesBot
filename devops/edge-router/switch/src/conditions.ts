import { downgradeReady, migrationBlocker } from "./compatibility.ts";
import {
	BACKUP_MAX_AGE_MS,
	FENCED_MS,
	OFFLINE_MS,
	other,
	RESTORE_LIMIT_MS,
	STUCK_MS,
	type State,
	type Switch,
	VM_NAMES,
	type Vm,
} from "./model.ts";

export const silence = (state: State, now: number, vm: Vm): number =>
	now - (state.reports[vm]?.at ?? Number.NEGATIVE_INFINITY);

export const online = (state: State, now: number, vm: Vm): boolean =>
	silence(state, now, vm) <= OFFLINE_MS;

const backupTime = (stamp: string): number =>
	Date.parse(stamp.replace(/^(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z$/, "$1-$2-$3T$4:$5:$6Z"));

export function backupAge(state: State, now: number, vm: Vm): number {
	const stamp = state.reports[vm]?.received?.stamp;
	return stamp ? now - backupTime(stamp) : Number.POSITIVE_INFINITY;
}

export const backupIsFresh = (state: State, now: number, vm: Vm): boolean =>
	backupAge(state, now, vm) <= BACKUP_MAX_AGE_MS;

export function stopped(state: State, now: number, vm: Vm): boolean {
	const report = state.reports[vm];
	if (!report) return false;
	if (silence(state, now, vm) > FENCED_MS) return report.fence;
	const starting = report.ordered === "serve" || report.ordered === "take_over";
	return online(state, now, vm) && !report.backend && !starting;
}

export function sourceStopped(state: State, now: number, change: Switch): boolean {
	const { from, confirmed } = change;
	return stopped(state, now, from) || (confirmed && silence(state, now, from) > FENCED_MS);
}

export function restoreFailed(state: State, now: number, { from, to }: Switch): boolean {
	const lost = silence(state, now, to) > FENCED_MS;
	return online(state, now, from) && (lost || now - state.since > RESTORE_LIMIT_MS);
}

export function revertFailed(state: State, now: number, { from }: Switch): boolean {
	return !online(state, now, from) || now - state.since > STUCK_MS;
}

export function ownDatabaseIsNewer(state: State, vm: Vm): boolean {
	if (state.last?.from !== vm) return false;
	const stamp = state.reports[vm]?.received?.stamp;
	return !stamp || backupTime(stamp) < state.last.at;
}

export function blocker(state: State, now: number, force: boolean): string {
	const { phase, active } = state;
	if (phase !== "serving" && phase !== "reverting") return "正在切換中";
	const target = other(active);
	const report = state.reports[target];
	if (!report || !online(state, now, target)) return `${VM_NAMES[target]} 的代理程式離線`;
	if (report.backend) return `${VM_NAMES[target]} 的 backend 還在執行`;
	if (report.problem) return `${VM_NAMES[target]} 的 backend 無法啟動：${report.problem}`;
	if (!report.received && !ownDatabaseIsNewer(state, target))
		return `${VM_NAMES[target]} 沒有任何備份`;
	const backendRunning = state.reports[active]?.backend === true;
	if (force) {
		if (!report.backupTooNew || ownDatabaseIsNewer(state, target)) return "";
		const reason = `${VM_NAMES[target]} 的程式比備份舊`;
		if (!online(state, now, active)) return `${reason}，請先更新它（make deploy-standby）`;
		const repair = backendRunning ? "恢復備份" : `重新啟動${VM_NAMES[active]} 的 backend`;
		return `${reason}，請先${repair}，或處理資料庫降版的問題`;
	}
	if (!online(state, now, active)) return `${VM_NAMES[active]} 的代理程式離線，無法取得最後一份備份`;
	// A running backend without new backups means the last one could not be sent either.
	const backupExpected = backendRunning || !downgradeReady(state);
	if (backupExpected && !backupIsFresh(state, now, target)) return "超過 3 分鐘沒有新備份";
	return migrationBlocker(state);
}
