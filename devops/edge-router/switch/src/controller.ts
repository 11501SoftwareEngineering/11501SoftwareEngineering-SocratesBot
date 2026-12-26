import { commandFor } from "./command.ts";
import { Exclusive } from "./exclusive.ts";
import type { AutoMode, Command, Deps, Report, State, Vm } from "./model.ts";
import { Notifier } from "./notifier.ts";
import { Steps } from "./steps.ts";
import { watch } from "./watch.ts";

export class Controller {
	readonly state: State;
	readonly #deps: Deps;
	readonly #notifier: Notifier;
	readonly #steps: Steps;
	readonly #exclusive = new Exclusive();

	constructor(state: State, deps: Deps) {
		this.state = state;
		this.#deps = deps;
		this.#notifier = new Notifier(state, deps.now);
		this.#steps = new Steps(state, deps, this.#notifier);
	}

	begin(by: string, force: boolean): Promise<string> {
		return this.#exclusive.run(async () => {
			const reason = this.#steps.begin(by, force);
			if (!reason) await this.#tick();
			return reason;
		});
	}

	cancel(): Promise<string> {
		return this.#exclusive.run(async () => {
			const { phase } = this.state;
			if (phase !== "draining" && phase !== "restoring") return "目前沒有可以取消的切換";
			this.#steps.enter("reverting");
			await this.#tick();
			return "";
		});
	}

	setAuto(mode: AutoMode): Promise<void> {
		this.state.auto = mode;
		return this.#deps.save(this.state);
	}

	tick(): Promise<void> {
		return this.#exclusive.run(() => this.#tick());
	}

	async report(vm: Vm, report: Report): Promise<Command> {
		const at = this.#deps.now();
		this.state.reports[vm] = { ...report, at, ordered: "standby" };
		const command = commandFor(this.state, at, vm);
		this.state.reports[vm].ordered = command.action;
		this.state.reports[vm].fence = report.fence && command.fence;
		await this.#deps.save(this.state);
		return command;
	}

	async #tick(): Promise<void> {
		await this.#deps.save(this.state);
		await this.#steps.advance();
		watch(this.state, this.#deps.now(), this.#notifier);
		await this.#notifier.flush(this.#deps.send);
		await this.#deps.save(this.state);
	}
}
