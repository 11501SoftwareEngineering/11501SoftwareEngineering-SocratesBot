import { html, raw } from "hono/html";
import { LOGO } from "./logo.ts";
import { AUTO_MODES } from "./model.ts";
import { STYLE } from "./style.ts";
import { STAGES, type View, type VmView } from "./view.ts";

export type Content = ReturnType<typeof html>;
export type Viewer = { name: string; owner: boolean };

export function layout(title: string, content: Content, viewer?: Viewer, refresh = false): Content {
	return html`<!doctype html>
<html lang="zh-Hant">
	<head>
		<meta charset="utf-8" />
		<meta name="viewport" content="width=device-width, initial-scale=1" />
		${refresh ? html`<meta http-equiv="refresh" content="5" />` : ""}
		<title>${title} - Squicrates</title>
		<style>${raw(STYLE)}</style>
	</head>
	<body>
		<header class="site">
			<span aria-hidden="true">${raw(LOGO)}</span>
			<strong>Squicrates</strong>
			${viewer?.owner ? html`<a href="/admin/manage/">管理 PAT</a>` : ""}
			${
				viewer
					? html`<form method="post" action="/admin/logout">
							<button class="text">${viewer.name}，登出</button>
						</form>`
					: ""
			}
		</header>
		<main>
			<h1>${title}</h1>
			${content}
		</main>
	</body>
</html>`;
}

const vmCard = (vm: VmView) => html`<section class="card">
	<div class="row">
		<h2>${vm.name}</h2>
		<span class="tag ${vm.active ? "primary" : ""}">${vm.active ? "使用中" : "待命"}</span>
		${vm.online ? "" : html`<span class="tag accent">離線</span>`}
	</div>
	<dl>
		<dt>Backend</dt><dd>${vm.backend}</dd>
		<dt>磁碟使用</dt><dd>${vm.disk}</dd>
		<dt>Migration 版本</dt><dd>${vm.revision}</dd>
		${vm.backup === null ? "" : html`<dt>最新備份</dt><dd>${vm.backup}</dd>`}
	</dl>
	${vm.error ? html`<p role="alert"><strong>錯誤：</strong>${vm.error}</p>` : ""}
	${vm.problem ? html`<p role="alert"><strong>無法接手：</strong>${vm.problem}</p>` : ""}
</section>`;

const stageList = (stage: number) => html`<ol class="stages" aria-label="切換進度">
	${STAGES.map((name, index) => {
		if (index === stage) return html`<li class="current" aria-current="step">${name}</li>`;
		return html`<li class="${index < stage ? "done" : ""}">${name}</li>`;
	})}
</ol>`;

const progressCard = ({ step, stage, canCancel, by }: NonNullable<View["progress"]>) => html`<section class="card" role="status">
	<h2>切換中</h2>
	${stage === null ? "" : stageList(stage)}
	<p>${step}</p>
	<p class="muted">由 ${by} 開始，本頁每 5 秒更新。</p>
	${
		canCancel
			? html`<form method="post" action="/admin/cancel"><button class="secondary">取消切換</button></form>`
			: ""
	}
</section>`;

const switchCard = (view: View) => html`<section class="card">
	<h2>切換主機</h2>
	<p class="muted">上次切換：${view.last}</p>
	${
		view.blocked && view.forceBlocked
			? html`<p>目前不能切換：${view.blocked}。</p>
				${view.forceBlocked === view.blocked ? "" : html`<p>也不能強制切換：${view.forceBlocked}。</p>`}`
			: html`${view.blocked ? html`<p>目前不能正常切換：${view.blocked}。</p>` : ""}
				<div><a class="button" href="/admin/switch">切換到${view.target}</a></div>`
	}
</section>`;

const autoCard = (auto: View["auto"], owner: boolean) => html`<section class="card">
	<h2>自動切換</h2>
	<p class="muted">主機連續故障時，自動由待命的 VM 接手。</p>
	${
		owner
			? html`<form class="row" method="post" action="/admin/auto">
					<label for="mode">模式</label>
					<select id="mode" name="mode">
						${Object.entries(AUTO_MODES).map(
							([value, label]) =>
								html`<option value="${value}" ${value === auto ? "selected" : ""}>${label}</option>`,
						)}
					</select>
					<button class="secondary">儲存</button>
				</form>`
			: html`<p>目前模式：${AUTO_MODES[auto]}</p>`
	}
</section>`;

export function statusPage(view: View, viewer: Viewer): Content {
	const { progress, health } = view;
	const content = html`
		<div class="row"><span class="tag ${health.failing ? "accent" : "primary"}">${health.label}</span></div>
		${progress ? progressCard(progress) : ""}
		<div class="cards">${view.vms.map(vmCard)}</div>
		<div class="cards">
			${!progress || progress.canSwitch ? switchCard(view) : ""}
			${autoCard(view.auto, viewer.owner)}
		</div>`;
	return layout("主機切換", content, viewer, progress !== null);
}

export function confirmPage(view: View, viewer: Viewer): Content {
	const force = view.blocked !== "";
	return layout(
		`切換到${view.target}？`,
		html`<section class="card">
			<p>網站會先進入維護模式，完成後由${view.target} 提供服務。所有使用者都會受影響。</p>
			${view.returnWarning ? html`<p role="alert"><strong>注意：</strong>${view.returnWarning}</p>` : ""}
			<form class="stack" method="post" action="/admin/switch">
				${
					force
						? html`<p role="alert"><strong>無法保證資料完整：</strong>${view.blocked}。${view.forceLoss}。</p>
							<label class="row">
								<input type="checkbox" name="force" value="yes" required />
								我確認原本的主機已經停止，並接受遺失上述資料
							</label>`
						: html`<p>會先取得最後一份備份，不會遺失資料。</p>`
				}
				<div class="row">
					<button class="${force ? "danger" : ""}">確定切換</button>
					<a class="button secondary" href="/admin/">返回</a>
				</div>
			</form>
		</section>`,
		viewer,
	);
}

export const messagePage = (title: string, message: string, viewer?: Viewer): Content =>
	layout(
		title,
		html`<section class="card">
			<p role="alert">${message}</p>
			<div><a class="button" href="/admin/">返回</a></div>
		</section>`,
		viewer,
	);
