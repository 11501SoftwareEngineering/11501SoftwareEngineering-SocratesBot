export const VM_NAMES = { OLD_VM: "舊 VM", NEW_VM: "新 VM" } as const;
export type Vm = keyof typeof VM_NAMES;
export const isVm = (value: unknown): value is Vm =>
	typeof value === "string" && Object.hasOwn(VM_NAMES, value);
export const other = (vm: Vm): Vm => (vm === "OLD_VM" ? "NEW_VM" : "OLD_VM");

export const AUTO_MODES = { off: "關閉", observe: "只記錄", on: "開啟" } as const;
export type AutoMode = keyof typeof AUTO_MODES;
export const isAutoMode = (value: unknown): value is AutoMode =>
	typeof value === "string" && Object.hasOwn(AUTO_MODES, value);

export const SECOND = 1000;
export const MINUTE = 60 * SECOND;
export const TICK_MS = 15 * SECOND;
export const OFFLINE_MS = 45 * SECOND;
export const FENCED_MS = 90 * SECOND;
export const BACKUP_MAX_AGE_MS = 3 * MINUTE;
export const COOLDOWN_MS = 10 * MINUTE;
export const STUCK_MS = 5 * MINUTE;
export const DRAIN_LIMIT_MS = 5 * MINUTE;
export const RESTORE_LIMIT_MS = 15 * MINUTE;
export const OWN_DATABASE = "own";
export const FAILURES_TO_ACT = 3;
export const DISK_LIMIT_PERCENT = 85;

export type Backup = { stamp: string; sha: string };
export type Report = {
	backend: boolean;
	fence: boolean;
	received: Backup | null;
	drained: { id: string; sha: string } | null;
	taken: string | null;
	diskPercent: number;
	error: string;
	revision: string;
	problem: string;
	backupTooNew: boolean;
	rehearsal: { to: string; live: boolean; upgrade: string; downgrade: string } | null;
};
export type Command = {
	action: "serve" | "standby" | "drain" | "take_over";
	id: string;
	sha: string | null;
	fence: boolean;
	revision: string;
	active: boolean;
};

export type Switch = {
	id: string;
	from: Vm;
	to: Vm;
	by: string;
	lossy: boolean;
	confirmed: boolean;
	startedAt: number;
};
type Alert = { since: number; sentAt: number };
export type Mail = { subject: string; text: string };
export type State = {
	active: Vm;
	phase: "serving" | "draining" | "restoring" | "opening" | "reverting";
	since: number;
	change: Switch | null;
	closed: boolean;
	sha: string | null;
	auto: AutoMode;
	failures: number;
	reports: Partial<Record<Vm, Report & { at: number; ordered: Command["action"] }>>;
	last: { from: Vm; to: Vm; by: string; at: number; seconds: number } | null;
	alerts: Record<string, Alert>;
	outbox: Mail[];
};

export const initialState = (): State => ({
	active: "OLD_VM",
	phase: "serving",
	since: 0,
	change: null,
	closed: false,
	sha: null,
	auto: "off",
	failures: 0,
	reports: {},
	last: null,
	alerts: {},
	outbox: [],
});

export type Deps = {
	now(): number;
	newId(): string;
	save(state: State): Promise<void>;
	route(target: Vm | "MAINTENANCE", by: string): Promise<void>;
	healthy(vm: Vm): Promise<boolean>;
	send(mail: Mail): Promise<void>;
};
