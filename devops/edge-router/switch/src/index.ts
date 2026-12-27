import { DurableObject } from "cloudflare:workers";
import { type AppEnv, app, type ControllerApi } from "./app.ts";
import { type ApiEnv, setRoute } from "./cloudflare-api.ts";
import { Controller } from "./controller.ts";
import { type AutoMode, type Command, initialState, type Report, type State, TICK_MS, type Vm } from "./model.ts";
import { type View, viewOf } from "./view.ts";

type Env = Omit<AppEnv, "controller"> &
	ApiEnv & { EMAIL: SendEmail; ALERT_TO: string; ALERT_FROM: string; OLD_VM: string; NEW_VM: string };

async function healthy(host: string): Promise<boolean> {
	try {
		const response = await fetch(`https://${host}/api/v1/health`, {
			redirect: "manual",
			signal: AbortSignal.timeout(5_000),
		});
		return response.status === 200;
	} catch {
		return false;
	}
}

export class SwitchController extends DurableObject<Env> implements ControllerApi {
	#controller!: Controller;

	constructor(ctx: DurableObjectState, env: Env) {
		super(ctx, env);
		ctx.blockConcurrencyWhile(async () => {
			const state = (await ctx.storage.get<State>("state")) ?? initialState();
			this.#controller = new Controller(state, {
				now: Date.now,
				newId: () => crypto.randomUUID(),
				save: (next) => ctx.storage.put("state", next),
				route: (target, by) => setRoute(env, target, by),
				healthy: (vm) => healthy(env[vm]),
				send: async (mail) => {
					await env.EMAIL.send({ from: env.ALERT_FROM, to: env.ALERT_TO, ...mail });
				},
			});
			if ((await ctx.storage.getAlarm()) === null) await ctx.storage.setAlarm(Date.now() + TICK_MS);
		});
	}

	async alarm(): Promise<void> {
		await this.ctx.storage.setAlarm(Date.now() + TICK_MS);
		await this.#controller.tick();
	}

	async view(): Promise<View> {
		return viewOf(this.#controller.state, Date.now());
	}

	begin(by: string, force: boolean): Promise<string> {
		return this.#controller.begin(by, force);
	}

	cancel(): Promise<string> {
		return this.#controller.cancel();
	}

	setAuto(mode: AutoMode): Promise<void> {
		return this.#controller.setAuto(mode);
	}

	report(vm: Vm, report: Report): Promise<Command> {
		return this.#controller.report(vm, report);
	}
}

export default {
	fetch(request, env, ctx) {
		const exports = ctx.exports as unknown as {
			SwitchController: DurableObjectNamespace<SwitchController>;
		};
		const controller = exports.SwitchController.getByName("main") as unknown as ControllerApi;
		return app.fetch(request, { ...env, controller }, ctx);
	},
} satisfies ExportedHandler<Env>;
