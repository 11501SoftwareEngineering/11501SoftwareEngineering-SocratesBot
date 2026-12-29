import { Controller } from "../src/controller.ts";
import { type Command, initialState, type Mail, other, type State, type Vm } from "../src/model.ts";
import { Machine, stampOf } from "./machine.ts";

export const STEP_MS = 15_000;

export class Simulation {
	now = Date.UTC(2026, 0, 1);
	route = "OLD_VM";
	routeFails = false;
	mailFails = false;
	linkFails = false;
	mails: Mail[] = [];
	bothRunning = 0;
	savedWhenRouting: State["phase"][] = [];
	restored: (string | null)[] = [];
	vms: Record<Vm, Machine>;
	controller: Controller;
	#saved: State = initialState();

	constructor() {
		this.vms = { OLD_VM: new Machine(true, this.now), NEW_VM: new Machine(false, this.now) };
		this.controller = this.restart();
	}

	restart(): Controller {
		let ids = 0;
		this.controller = new Controller(structuredClone(this.#saved), {
			now: () => this.now,
			newId: () => `switch-${this.now}-${ids++}`,
			save: async (state) => {
				this.#saved = structuredClone(state);
			},
			route: async (target) => {
				this.savedWhenRouting.push(this.#saved.phase);
				if (this.routeFails) throw new Error("HTTP 500");
				if (this.route === "TEMP_VM") {
					if (target === "MAINTENANCE") return;
					throw new Error("on the fallback computer");
				}
				this.route = target;
			},
			healthy: async (vm) => this.vms[vm].serving,
			send: async (mail) => {
				if (this.mailFails) throw new Error("mail down");
				this.mails.push(mail);
			},
		});
		return this.controller;
	}

	#backup(from: Vm): string | null {
		if (this.linkFails) return null;
		const sha = `${from}-${this.now}`;
		this.vms[other(from)].receive({ stamp: stampOf(this.now), sha });
		return sha;
	}

	async #poll(vm: Vm): Promise<void> {
		const machine = this.vms[vm];
		if (!machine.alive) return;
		if (machine.connected) {
			const command: Command = await this.controller.report(vm, machine.report());
			machine.lastContact = this.now;
			machine.fence = command.fence;
			const restored = machine.obey(command, () => this.#backup(vm));
			if (restored) this.restored.push(command.sha);
		}
		machine.work(this.now);
	}

	async run(steps: number): Promise<void> {
		for (let step = 0; step < steps; step++) {
			this.now += STEP_MS;
			for (const vm of ["OLD_VM", "NEW_VM"] as const) {
				if (this.vms[vm].alive && this.vms[vm].backend) this.#backup(vm);
				await this.#poll(vm);
			}
			await this.controller.tick();
			if (Object.values(this.vms).every(({ alive, backend }) => alive && backend)) this.bothRunning++;
		}
	}

	subjects = () => this.mails.map(({ subject }) => subject.replace("[Squicrates] ", ""));
}
