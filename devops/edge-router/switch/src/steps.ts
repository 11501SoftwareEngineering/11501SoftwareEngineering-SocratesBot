import {
	backupIsFresh,
	blocker,
	online,
	restoreFailed,
	revertFailed,
	sourceStopped,
	stopped,
} from "./conditions.ts";
import {
	COOLDOWN_MS,
	type Deps,
	FAILURES_TO_ACT,
	FENCED_MS,
	other,
	SECOND,
	type State,
	type Switch,
	VM_NAMES,
	type Vm,
} from "./model.ts";
import type { Notifier } from "./notifier.ts";

export class Steps {
	readonly #state: State;
	readonly #deps: Deps;
	readonly #notifier: Notifier;

	constructor(state: State, deps: Deps, notifier: Notifier) {
		this.#state = state;
		this.#deps = deps;
		this.#notifier = notifier;
	}

	enter(phase: State["phase"]): void {
		this.#state.phase = phase;
		this.#state.since = this.#deps.now();
	}

	async advance(): Promise<void> {
		const { phase, change } = this.#state;
		if (phase === "serving") return this.#serve();
		if (!change) throw new Error(`phase ${phase} without a switch`);
		if (phase === "draining") return this.#drain(change);
		if (phase === "restoring") return this.#restore(change);
		if (phase === "opening") return this.#open(change);
		return this.#revert(change);
	}

	begin(by: string, force: boolean, confirmed = force): string {
		const state = this.#state;
		const now = this.#deps.now();
		const reason = blocker(state, now, force);
		if (reason) return reason;
		const id = this.#deps.newId();
		const [from, to] = [state.active, other(state.active)];
		state.change = { id, from, to, by, lossy: force, confirmed, startedAt: now };
		this.enter("draining");
		state.sha = null;
		return "";
	}

	async #serve(): Promise<void> {
		const state = this.#state;
		const now = this.#deps.now();
		state.failures = (await this.#deps.healthy(state.active)) ? 0 : state.failures + 1;
		if (state.failures < FAILURES_TO_ACT || state.auto === "off") return;
		if (blocker(state, now, true) || !backupIsFresh(state, now, other(state.active))) return;
		if (state.last && now - state.last.at < COOLDOWN_MS) return;
		if (state.auto === "observe") {
			this.#notifier.raise("observe", "原本會自動切換", "目前是只記錄模式，沒有切換。");
			return;
		}
		if (!state.reports[state.active]?.fence) return;
		await this.#failOver();
	}

	async #failOver(): Promise<void> {
		if (!this.begin("auto", true, false)) await this.advance();
	}

	async #drain(change: Switch): Promise<void> {
		const state = this.#state;
		const now = this.#deps.now();
		if (!online(state, now, change.to)) {
			if (online(state, now, change.from)) this.enter("reverting");
			return;
		}
		if (!state.closed) {
			if (!(await this.#route("MAINTENANCE", change.by))) return;
			state.closed = true;
		}
		const drained = state.reports[change.from]?.drained;
		if (drained?.id === change.id) {
			if (state.reports[change.to]?.received?.sha !== drained.sha) return;
			state.sha = drained.sha;
			this.enter("restoring");
			return;
		}
		const waited = now - change.startedAt > FENCED_MS;
		if (change.lossy && waited && sourceStopped(state, now, change)) this.enter("restoring");
	}

	async #restore(change: Switch): Promise<void> {
		const now = this.#deps.now();
		const report = this.#state.reports[change.to];
		const taken = report?.taken === change.id && report.backend;
		if (!online(this.#state, now, change.to) || !taken || !(await this.#deps.healthy(change.to))) {
			if (restoreFailed(this.#state, now, change)) this.enter("reverting");
			return;
		}
		this.enter("opening");
		await this.#deps.save(this.#state);
		await this.#open(change);
	}

	async #open(change: Switch): Promise<void> {
		const state = this.#state;
		if (!(await this.#route(change.to, change.by))) return;
		const { from, to, by } = change;
		const at = this.#deps.now();
		const seconds = Math.round((at - change.startedAt) / SECOND);
		state.active = to;
		state.last = { from, to, by, at, seconds };
		const stamp = state.reports[to]?.received?.stamp;
		const loss = state.sha
			? "舊主機已交出最後一份備份，沒有遺失資料。"
			: `舊主機沒有交出最後一份備份，${stamp} 之後的資料可能遺失。`;
		this.#finish();
		this.#notifier.mail(`已切換到${VM_NAMES[to]}`, `操作者：${by}\n花費 ${seconds} 秒。\n${loss}`);
	}

	async #revert(change: Switch): Promise<void> {
		const state = this.#state;
		if (state.closed) {
			const now = this.#deps.now();
			const running = state.reports[change.from]?.backend && stopped(state, now, change.to);
			if (!running || !(await this.#deps.healthy(change.from))) {
				if (state.auto === "on" && revertFailed(state, now, change)) await this.#failOver();
				return;
			}
		}
		if (!(await this.#route(change.from, change.by))) return;
		this.#finish();
		this.#notifier.mail("已取消切換", `${VM_NAMES[change.from]} 恢復服務。`);
	}

	#finish(): void {
		this.enter("serving");
		Object.assign(this.#state, { change: null, closed: false, failures: 0 });
	}

	async #route(target: Vm | "MAINTENANCE", by: string): Promise<boolean> {
		try {
			await this.#deps.route(target, by);
		} catch (error) {
			console.error("route failed", error);
			this.#notifier.raise("route", "無法更改流量方向", `Cloudflare API 失敗：${error}`);
			return false;
		}
		this.#notifier.clear("route");
		return true;
	}
}
