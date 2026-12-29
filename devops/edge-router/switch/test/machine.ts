import type { Backup, Command, Report } from "../src/model.ts";

const FENCE_MS = 45_000;
export const stampOf = (ms: number) => new Date(ms).toISOString().replace(/[-:]|\.\d+/g, "");

export class Machine {
	alive = true;
	tunnel = true;
	connected = true;
	backend: boolean;
	fence = false;
	lastContact: number;
	received: Backup | null = null;
	diskPercent = 50;
	revision = "";
	problem = "";
	backupTooNew = false;
	rehearsal: Report["rehearsal"] = null;
	error = "";
	restoreSteps = 0;
	drainSteps = 0;
	drained: Report["drained"] = null;
	taken: string | null = null;
	#stoppedByAgent = false;
	#restoring: { id: string; left: number } | null = null;

	constructor(backend: boolean, now: number) {
		this.backend = backend;
		this.lastContact = now;
	}

	get serving(): boolean {
		return this.alive && this.tunnel && this.backend;
	}

	receive(backup: Backup): void {
		if (this.alive && !this.backend) this.received = backup;
	}

	report(): Report {
		const { fence, received, drained, taken, diskPercent, error } = this;
		const backend = this.backend || this.#restoring !== null;
		const { revision, problem, backupTooNew, rehearsal } = this;
		const checks = { revision, problem, backupTooNew, rehearsal };
		return { backend, fence, received, drained, taken, diskPercent, error, ...checks };
	}

	obey(command: Command, backup: () => string | null): boolean {
		if (this.#restoring) return false;
		if (command.action === "serve" && this.#stoppedByAgent) {
			this.backend = true;
			this.#stoppedByAgent = false;
		}
		if (command.action === "standby" && this.backend) this.#stop();
		if (command.action === "drain" && this.drained?.id !== command.id) {
			this.#stop();
			const sha = this.drainSteps-- > 0 ? null : backup();
			if (sha) this.drained = { id: command.id, sha };
		}
		if (command.action === "take_over" && this.taken !== command.id) {
			this.#restoring = { id: command.id, left: this.restoreSteps };
			return true;
		}
		return false;
	}

	work(now: number): void {
		const expired = this.fence && now - this.lastContact >= FENCE_MS;
		if (this.#restoring && --this.#restoring.left < 0) {
			if (!expired) {
				this.backend = true;
				this.taken = this.#restoring.id;
				this.#stoppedByAgent = false;
			}
			this.#restoring = null;
		}
		if (expired && this.backend) this.#stop();
	}

	#stop(): void {
		this.backend = false;
		this.#stoppedByAgent = true;
	}
}
