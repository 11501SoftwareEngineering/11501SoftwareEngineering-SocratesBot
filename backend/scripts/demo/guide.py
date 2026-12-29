"""Text for the terminal and for docs/PR展示.md."""

from __future__ import annotations

from pathlib import Path

from scripts.demo.registry import PrDemo, Registry
from scripts.seed import demo_catalog as c
from scripts.seed.catalog import SHARED_PASSWORD

GUIDE_PATH = Path(__file__).resolve().parents[3] / "docs" / "PR展示.md"
FRONTEND_URL = "http://localhost:5173"
NEEDS = {
    "ai": "有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）",
    "system_ai": "系統的 OpenRouter API key（backend/.env 的 OPENROUTER_API_KEYS）",
    "monitoring": "Grafana（make -C devops monitoring-dev）",
}

_INTRO = f"""# PR 展示

<!-- 由 backend/scripts/demo/prs.yaml 產生，請改那個檔案後執行 make -C backend demo-docs。 -->

每個已合併的 PR 要用哪個帳號、打開哪一頁、會看到什麼。資料只給本機開發用。

## 開始

以下指令都在 repo 根目錄執行。第一次使用時先建立設定檔。`.env.example` 是正式環境的值，第二行會換成 `# dev:` 註解裡的開發用值。已經有 `backend/.env` 就跳過：

```bash
cp backend/.env.example backend/.env
perl -0pi -e 's/^# dev: (\\w+)=(.*)\\n\\1=.*$/$1=$2/mg' backend/.env
```

啟動：

```bash
make -C backend db-dev                 # 啟動資料庫和 Redis
make -C backend demo                   # 灌入展示資料，可以重複執行
make -C backend dev                    # 啟動後端
cd frontend && pnpm install && pnpm dev    # 另一個終端，啟動前端
```

其他指令：

```bash
make -C backend demo-show PR=337       # 看一個 PR 的展示步驟
make -C backend demo-replay PR=283     # 在終端重播對話優化的 PR，不需要 API key 和資料庫
make -C backend demo-check             # 對本機後端檢查所有 PR 的展示資料
make -C backend demo-check PR=337      # 只檢查一個 PR
make -C backend demo RESET=1           # 展示完把資料還原
```

對話重播裡，AI 的回答是預先寫好的，其他都是後端實際的程式。第一次執行要能連網，下載計算 token 用的檔案。

`RESET=1` 只會刪除並重建三門示範課程、示範的 AI 事件和假的 API key，也會還原示範帳號的密碼和語言，不會動到其他資料。你自己加入的 API key 會保留。

老師的 API key 都是假的，只用來展示畫面。步驟寫著需要有效的 API key 時，先用那門課的老師登入（主要示範課程是 `demo-teacher`），到「AI 用量與金鑰」加入一把 OpenRouter 的 key，再拖曳到最上面。

## 帳號

密碼都是 `{SHARED_PASSWORD}`。管理員用原本的 `dev-admin`。
"""


def _table_text(text: str) -> str:
    return text.replace("|", "\\|")


def demo_lines(demo: PrDemo) -> list[str]:
    """One PR for the terminal."""
    lines = [f"PR {demo.pr}  {demo.title}", demo.url, ""]
    if demo.none:
        return [*lines, f"沒有可以展示的功能：{demo.none}"]
    if demo.account:
        lines.append(f"帳號：{demo.account}（密碼 {SHARED_PASSWORD}）")
    if demo.page:
        lines.append(f"網址：{FRONTEND_URL}{demo.page}")
    lines += [f"還需要：{NEEDS[need]}" for need in demo.needs]
    return [*lines, f"步驟：{demo.steps}"]


def _demo_section(demo: PrDemo) -> list[str]:
    lines = [f"### [PR {demo.pr}]({demo.url}) {demo.title}", ""]
    if demo.account:
        lines.append(f"- 帳號：`{demo.account}`")
    if demo.page:
        lines.append(f"- 網址：<{FRONTEND_URL}{demo.page}>")
    lines += [f"- 還需要：{NEEDS[need]}" for need in demo.needs]
    return [*lines, f"- 步驟：{demo.steps}", ""]


def render_guide(registry: Registry) -> str:
    shown = [demo for demo in reversed(registry.prs) if demo.steps]
    hidden = [demo for demo in reversed(registry.prs) if demo.none]
    lines = [_INTRO, "| 帳號 | 姓名 | 狀態 |", "|---|---|---|"]
    lines += [
        f"| `{account.account_id}` | {account.name} | {c.ACCOUNT_NOTES[account.account_id]} |"
        for account in c.DEMO_ACCOUNTS
    ]
    lines += [
        "",
        f"示範課程「{c.COURSE_NAME}」的課程代碼是 `{c.COURSE_CODE}`。",
        "",
        f"## 可以展示的 PR（{len(shown)} 個）",
        "",
    ]
    for demo in shown:
        lines += _demo_section(demo)
    lines += [
        f"## 沒有可以展示的功能（{len(hidden)} 個）",
        "",
        "| PR | 標題 | 原因 |",
        "|---|---|---|",
    ]
    lines += [
        f"| [{demo.pr}]({demo.url}) | {_table_text(demo.title)} | {_table_text(demo.none or '')} |"
        for demo in hidden
    ]
    numbers = "、".join(str(number) for number in sorted(registry.dependabot))
    lines += [
        "",
        f"另外 {len(registry.dependabot)} 個是 Dependabot 的套件更新，只有版本號改變：{numbers}。",
    ]
    return "\n".join(lines) + "\n"
