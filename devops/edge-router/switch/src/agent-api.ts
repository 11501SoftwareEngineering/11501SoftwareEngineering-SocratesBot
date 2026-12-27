import { type Backup, isVm, type Report, type Vm } from "./model.ts";

export type AgentTokens = { AGENT_TOKEN_OLD_VM: string; AGENT_TOKEN_NEW_VM: string };

async function digest(value: string): Promise<string> {
	const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
	return new Uint8Array(hash).join();
}

export async function identify(header: string | undefined, tokens: AgentTokens): Promise<Vm | null> {
	const given = await digest(header?.replace(/^Bearer /, "") ?? "");
	for (const vm of ["OLD_VM", "NEW_VM"].filter(isVm)) {
		const token = tokens[`AGENT_TOKEN_${vm}`];
		if (token && given === (await digest(token))) return vm;
	}
	return null;
}

const text = (value: unknown, pattern: RegExp): value is string =>
	typeof value === "string" && pattern.test(value);
const SHA = /^[0-9a-f]{64}$/;
const ID = /^[\w-]{1,64}$/;

function parseBackup(value: unknown): Backup | null {
	const { stamp, sha } = (value ?? {}) as Record<string, unknown>;
	return text(stamp, /^\d{8}T\d{6}Z$/) && text(sha, SHA) ? { stamp, sha } : null;
}

export function parseReport(body: unknown): Report | null {
	if (typeof body !== "object" || body === null) return null;
	const { backend, fence, received, drained, taken, diskPercent, error } = body as Record<
		string,
		unknown
	>;
	if (typeof backend !== "boolean" || typeof fence !== "boolean") return null;
	if (typeof diskPercent !== "number") return null;
	const { id, sha } = (drained ?? {}) as Record<string, unknown>;
	return {
		backend,
		fence,
		received: parseBackup(received),
		drained: text(id, ID) && text(sha, SHA) ? { id, sha } : null,
		taken: text(taken, ID) ? taken : null,
		diskPercent,
		error: typeof error === "string" ? error.slice(0, 500) : "",
	};
}
