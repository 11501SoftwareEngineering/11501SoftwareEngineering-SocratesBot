export type Env = {
	ACTIVE_VM: string;
	OLD_VM: string;
	NEW_VM: string;
};

// Not a binding: the switch page keeps only OLD_VM and NEW_VM when it changes ACTIVE_VM.
const TEMP_HOST = "squicrates-temp.tsou.me";

const MAINTENANCE_PAGE = `<!doctype html>
<html lang="zh-Hant">
	<head>
		<meta charset="utf-8" />
		<meta name="viewport" content="width=device-width, initial-scale=1" />
		<meta http-equiv="refresh" content="30" />
		<title>Squicrates 維護中</title>
	</head>
	<body>
		<h1>系統維護中</h1>
		<p>通常幾分鐘內就會恢復，本頁每 30 秒自動重新整理。</p>
	</body>
</html>`;

function maintenance(path: string): Response {
	const init = { status: 503, headers: { "Cache-Control": "no-store", "Retry-After": "30" } };
	if (path.startsWith("/api/")) return Response.json({ detail: "maintenance" }, init);
	const response = new Response(MAINTENANCE_PAGE, init);
	response.headers.set("Content-Type", "text/html; charset=utf-8");
	return response;
}

export default {
	async fetch(request: Request, env: Env): Promise<Response> {
		const url = new URL(request.url);
		if (env.ACTIVE_VM === "OLD_VM") url.host = env.OLD_VM;
		else if (env.ACTIVE_VM === "NEW_VM") url.host = env.NEW_VM;
		else if (env.ACTIVE_VM === "TEMP_VM") url.host = TEMP_HOST;
		else return maintenance(url.pathname);
		return fetch(new Request(url, request));
	},
};
