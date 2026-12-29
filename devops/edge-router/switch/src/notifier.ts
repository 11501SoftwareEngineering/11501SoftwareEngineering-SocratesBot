import { type Mail, MINUTE, type State, VM_NAMES } from "./model.ts";

const ALERT_NAMES = {
	stuck: "切換卡住",
	active: "主機故障",
	route: "無法更改流量方向",
	observe: "自動切換條件",
	standby: "備援失效",
	unready: "待命機無法接手",
	disk: "磁碟空間",
	error: "代理程式動作",
};
type AlertName = keyof typeof ALERT_NAMES;
const URGENT: AlertName[] = ["stuck", "active", "route"];

export class Notifier {
	readonly #state: State;
	readonly #now: () => number;

	constructor(state: State, now: () => number) {
		this.#state = state;
		this.#now = now;
	}

	mail(subject: string, text: string): void {
		const { outbox, active } = this.#state;
		const time = new Date(this.#now()).toLocaleString("zh-TW", { timeZone: "Asia/Taipei" });
		outbox.push({
			subject: `[Squicrates] ${subject}`,
			text: `${text}\n\n時間：${time}\n目前主機：${VM_NAMES[active]}`,
		});
		outbox.splice(0, outbox.length - 20);
	}

	check(failing: boolean, name: AlertName, subject: string, text: string, detail = ""): void {
		if (failing) this.raise(name, subject, text, detail);
		else this.clear(name, detail);
	}

	raise(name: AlertName, subject: string, text: string, detail = ""): void {
		const { alerts } = this.#state;
		const key = name + detail;
		const now = this.#now();
		const repeat = (URGENT.includes(name) ? 1 : 24) * 60 * MINUTE;
		if (alerts[key] && now - alerts[key].sentAt < repeat) return;
		alerts[key] = { since: alerts[key]?.since ?? now, sentAt: now };
		this.mail(subject, text);
	}

	clear(name: AlertName, detail = ""): void {
		const { alerts } = this.#state;
		const alert = alerts[name + detail];
		if (!alert) return;
		delete alerts[name + detail];
		const minutes = Math.round((this.#now() - alert.since) / MINUTE);
		this.mail(`已恢復：${ALERT_NAMES[name]}`, `持續了約 ${minutes} 分鐘。`);
	}

	async flush(send: (mail: Mail) => Promise<void>): Promise<void> {
		const { outbox } = this.#state;
		while (outbox.length > 0) {
			try {
				await send(outbox[0]);
			} catch (error) {
				console.error("mail failed, will retry", error);
				return;
			}
			outbox.shift();
		}
	}
}
