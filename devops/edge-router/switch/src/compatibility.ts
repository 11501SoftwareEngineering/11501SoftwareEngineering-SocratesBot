import { other, type State, VM_NAMES, type Vm } from "./model.ts";

const rehearsalOf = (state: State, vm: Vm) => {
	const rehearsal = state.reports[vm]?.rehearsal;
	return rehearsal?.to === state.reports[other(vm)]?.revision ? rehearsal : null;
};

/** The rehearsal on current data. One from before the switch says nothing about newer rows. */
function downgradeOf(state: State) {
	const rehearsal = rehearsalOf(state, state.active);
	return rehearsal?.live ? rehearsal : null;
}

export function downgradeReady(state: State): boolean {
	const rehearsal = downgradeOf(state);
	return rehearsal !== null && !rehearsal.upgrade && !rehearsal.downgrade;
}

/** Why the target cannot use the database that the running VM would hand over. */
export function migrationBlocker(state: State): string {
	const { active } = state;
	const target = other(active);
	const [from, to] = [state.reports[active]?.revision, state.reports[target]?.revision];
	if (!from || !to || from === to || downgradeReady(state)) return "";
	if (state.reports[target]?.backupTooNew) {
		const rehearsal = downgradeOf(state);
		if (!rehearsal) return `${VM_NAMES[active]} 還在試跑資料庫降版，完成後才能切換`;
		return `資料庫無法降回${VM_NAMES[target]} 的版本：${rehearsal.upgrade || rehearsal.downgrade}`;
	}
	const rehearsal = rehearsalOf(state, target);
	if (!rehearsal) return `${VM_NAMES[target]} 還在試跑 migration，完成後才能切換`;
	return rehearsal.upgrade && `${VM_NAMES[target]} 的 migration 試跑失敗：${rehearsal.upgrade}`;
}

export function returnWarning(state: State): string {
	const target = other(state.active);
	const error = rehearsalOf(state, target)?.downgrade;
	return error ? `切換後無法切回${VM_NAMES[state.active]}，資料庫降版試跑失敗：${error}` : "";
}
