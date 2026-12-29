import { backupAge, blocker, online, ownDatabaseIsNewer } from "./conditions.ts";
import { returnWarning } from "./compatibility.ts";
import { AUTO_MODES, FAILURES_TO_ACT, other, type State, VM_NAMES, type Vm } from "./model.ts";

export type VmView = {
	name: string;
	active: boolean;
	online: boolean;
	backend: string;
	disk: string;
	backup: string | null;
	error: string;
	problem: string;
	revision: string;
};
export type View = {
	vms: VmView[];
	target: string;
	progress: { step: string; stage: number | null; canCancel: boolean; canSwitch: boolean; by: string } | null;
	health: { label: string; failing: boolean };
	blocked: string;
	forceBlocked: string;
	forceLoss: string;
	returnWarning: string;
	auto: keyof typeof AUTO_MODES;
	last: string;
};

const STEPS = {
	serving: "",
	draining: "停止舊主機，取得最後一份備份",
	restoring: "新主機匯入備份並啟動",
	opening: "把流量導向新主機",
	reverting: "取消中，等待原本的主機恢復服務",
};

export const STAGES = ["進入維護", "最後備份", "匯入啟動", "開放流量"];

function stageOf({ phase, closed }: State): number | null {
	if (phase === "draining") return closed ? 1 : 0;
	if (phase === "restoring") return 2;
	return phase === "opening" ? 3 : null;
}

function duration(ms: number): string {
	if (!Number.isFinite(ms)) return "還沒收到";
	const seconds = Math.max(0, Math.round(ms / 1000));
	return seconds < 120 ? `${seconds} 秒前` : `${Math.round(seconds / 60)} 分鐘前`;
}

const taipei = (ms: number) => new Date(ms).toLocaleString("zh-TW", { timeZone: "Asia/Taipei" });

function vmView(state: State, now: number, vm: Vm): VmView {
	const report = state.reports[vm];
	const active = vm === state.active;
	return {
		name: VM_NAMES[vm],
		active,
		online: online(state, now, vm),
		backend: report ? (report.backend ? "執行中" : "停止") : "未知",
		disk: report ? `${report.diskPercent}%` : "未知",
		backup: active ? null : duration(backupAge(state, now, vm)),
		error: report?.error ?? "",
		problem: report?.problem ?? "",
		revision: report?.revision || "未知",
	};
}

function forceLoss(state: State, target: Vm): string {
	if (state.last && ownDatabaseIsNewer(state, target))
		return `會使用${VM_NAMES[target]} 自己的資料庫，${taipei(state.last.at)} 切換之後的資料會遺失`;
	return `會使用${VM_NAMES[target]} 收到的最新備份，之後的資料會遺失`;
}

export function viewOf(state: State, now: number): View {
	const { active, phase, change, last, failures, auto } = state;
	const canCancel = phase === "draining" || phase === "restoring";
	return {
		vms: (["OLD_VM", "NEW_VM"] as const).map((vm) => vmView(state, now, vm)),
		target: VM_NAMES[other(active)],
		progress: change && {
			step: STEPS[phase],
			stage: stageOf(state),
			canCancel,
			canSwitch: phase === "reverting",
			by: change.by,
		},
		health: {
			label: failures === 0 ? "網站正常" : `健康檢查連續失敗 ${failures} 次`,
			failing: failures >= FAILURES_TO_ACT,
		},
		blocked: blocker(state, now, false),
		forceBlocked: blocker(state, now, true),
		forceLoss: forceLoss(state, other(active)),
		returnWarning: returnWarning(state),
		auto,
		last: last
			? `${taipei(last.at)}由 ${last.by} 切換到${VM_NAMES[last.to]}，花費 ${last.seconds} 秒`
			: "還沒有切換過",
	};
}
