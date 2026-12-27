import { KvTokenStore } from "@dytsou/pattern";
import { patternAdmin } from "@dytsou/pattern/hono";
import { type Context, Hono } from "hono";
import { type AgentTokens, identify, parseReport } from "./agent-api.ts";
import { FAVICON } from "./favicon.ts";
import { type AutoMode, type Command, isAutoMode, type Report, type Vm } from "./model.ts";
import { confirmPage, messagePage, statusPage, type Viewer } from "./pages.ts";
import { PATTERN_STYLE } from "./style.ts";
import type { View } from "./view.ts";

export type ControllerApi = {
	view(): Promise<View>;
	begin(by: string, force: boolean): Promise<string>;
	cancel(): Promise<string>;
	setAuto(mode: AutoMode): Promise<void>;
	report(vm: Vm, report: Report): Promise<Command>;
};
export type AppEnv = AgentTokens & {
	PATTERN_SECRET: string;
	TOKENS: ConstructorParameters<typeof KvTokenStore>[0];
	controller: ControllerApi;
};
type Env = { Bindings: AppEnv };

async function handle(c: Context<Env>, viewer: Viewer): Promise<Response> {
	const { controller } = c.env;
	const done = (reason: string) =>
		reason ? c.html(messagePage("沒有執行", `${reason}。`, viewer), 409) : c.redirect("/admin/", 303);

	switch (`${c.req.method} ${c.req.path.replace(/\/$/, "")}`) {
		case "GET /admin":
			return c.html(statusPage(await controller.view(), viewer));
		case "GET /admin/switch":
			return c.html(confirmPage(await controller.view(), viewer));
		case "POST /admin/switch": {
			const { force } = await c.req.parseBody();
			return done(await controller.begin(viewer.name, force === "yes"));
		}
		case "POST /admin/cancel":
			return done(await controller.cancel());
		case "POST /admin/auto": {
			const { mode } = await c.req.parseBody();
			if (!isAutoMode(mode)) return c.html(messagePage("沒有執行", "沒有這個模式。", viewer), 400);
			await controller.setAuto(mode);
			return c.redirect("/admin/", 303);
		}
		default:
			return c.notFound();
	}
}

export const app = new Hono<Env>();

app.get("/", (c) => c.redirect("/admin/"));

app.get("/favicon.ico", (c) =>
	c.body(FAVICON, 200, { "Content-Type": "image/x-icon", "Cache-Control": "public, max-age=86400" }),
);

app.post("/agent/report", async (c) => {
	const vm = await identify(c.req.header("Authorization"), c.env);
	if (!vm) return c.json({ error: "unauthorized" }, 401);
	const report = parseReport(await c.req.json().catch(() => null));
	if (!report) return c.json({ error: "invalid_report" }, 400);
	return c.json(await c.env.controller.report(vm, report));
});

app.use("/admin/*", async (c, next) => {
	await next();
	if (!/^\/admin\/(login|manage)/.test(c.req.path)) return;
	if (!c.res.headers.get("Content-Type")?.startsWith("text/html")) return;
	const page = await c.res.text();
	c.res = new Response(page.replace("</head>", () => `<style>${PATTERN_STYLE}</style></head>`), c.res);
});

app.route(
	"/",
	patternAdmin<Env>({
		basePath: "/admin",
		title: "Squicrates 主機切換",
		locale: "zh-Hant",
		secret: (c) => c.env.PATTERN_SECRET,
		store: (c) => new KvTokenStore(c.env.TOKENS, { requireRecord: true }),
		member: {
			grants: [
				{ method: "GET", path: "/admin" },
				{ method: "GET", path: "/admin/switch" },
				{ method: "POST", path: "/admin/switch" },
				{ method: "POST", path: "/admin/cancel" },
			],
		},
		fallback: (c, claims) =>
			handle(c, { name: claims.name ?? claims.jti, owner: claims.kind === "delegation" }),
	}),
);

app.onError((error, c) => {
	console.error(error);
	return c.html(messagePage("發生錯誤", "操作可能沒有完成，請返回確認目前狀態。"), 500);
});
