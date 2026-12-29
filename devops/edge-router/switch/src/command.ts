import { stopped } from "./conditions.ts";
import { type Command, other, type State, type Vm } from "./model.ts";

function actionFor(state: State, now: number, vm: Vm): Command["action"] {
	const isActive = vm === state.active;
	switch (state.phase) {
		case "serving":
			return isActive ? "serve" : "standby";
		case "draining":
			if (isActive) return state.closed ? "drain" : "serve";
			return "standby";
		case "restoring":
			return isActive ? "standby" : "take_over";
		case "opening":
			return isActive ? "standby" : "serve";
		case "reverting":
			return isActive && stopped(state, now, other(vm)) ? "serve" : "standby";
	}
}

export function commandFor(state: State, now: number, vm: Vm): Command {
	const action = actionFor(state, now, vm);
	return {
		action,
		id: state.change?.id ?? "",
		sha: state.sha,
		fence: state.auto === "on" || state.change !== null || vm !== state.active,
		revision: state.reports[other(vm)]?.revision ?? "",
		active: vm === state.active,
	};
}
