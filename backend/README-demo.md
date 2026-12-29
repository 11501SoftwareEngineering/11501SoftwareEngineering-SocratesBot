# SocratesBot｜Windows 備用機 Demo 還原

適用於已安裝的 SocratesBot 專案，測試基準為 main 的 a37386a。請在備用機的開發環境使用。

## 1. 準備備用機

將 ZIP 解壓到專案根目錄，讓裡面的 backend 合併到既有 backend。確認三個檔案的位置：

- backend/restore-demo.cmd：雙擊執行
- backend/scripts/demo_backup.py：建立課程、加入成員並發布題目
- backend/demo_topics.json：可編輯的題目清單

開啟 Docker Desktop。在專案根目錄開啟 PowerShell，確認 backend/.env 已設定 APP_ENV=development，且資料庫指向備用機本機。首次安裝時可從 backend/.env.example 複製並填寫設定。請保留已有的 .env。

```powershell
docker info --format "{{.ServerVersion}}"
docker compose -f devops/dev/docker-compose.db.yml up -d
docker ps
cd backend
uv sync --locked --no-build --python 3.13
.\.venv\Scripts\python.exe -X utf8 -c "from app.core.migration import _upgrade_to_head; _upgrade_to_head()"
```

等 PostgreSQL 和 Redis 都顯示 healthy 再執行 migration。若已完成安裝，只需確認 Docker 和資料庫已啟動。

## 2. 還原與驗收

雙擊 backend/restore-demo.cmd，看到 Demo ready. 即完成。也可以在 backend 目錄執行 .\restore-demo.cmd。

依專案 README 啟動前後端。確認「校園議題」2 題、「道德與標準」3 題、「AI 與社會」3 題。後兩個課名為暫名，八欄依截圖補寫，正式展示前請核對原始設定。使用專案自動生成的邀請碼，原課程成員與對話不會複製。

| 身分 | 帳號 | 新建帳號的預設密碼 |
| --- | --- | --- |
| 老師 | dev-teacher | password1 |
| 學生 | dev-student | password1 |

腳本沿用專案的開發帳號初始化流程，會補建缺少的測試帳號。既有帳號沿用原密碼。學生進入題目後應看到開場訊息。匯入與查看原語言開場不需模型呼叫。要讓學生送出回答並取得 AI 回覆，請先由課程老師在備用機設定 OpenRouter 金鑰，確認模型可用。

## 3. 換成正式題目

編輯 demo_topics.json，使用 UTF-8。courses 內每門課有唯一且固定的 id、course、description、topics。每題在所屬課程內使用唯一 id，填完 setup 八欄。活動語言為繁體中文，年齡層 16-18，回合上限 10 或 15。

在 backend 目錄先檢查清單，這一步只讀取檔案：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.demo_backup demo_topics.json --check
```

重跑會跳過相同 ID 的已發布活動。要加入新版題目請使用新的 id。首次建立後請維持課程名稱。每題分別發布，可修正後重跑。舊版單一示範課程會獨立保留。

## 4. 已驗證範圍

在獨立 Docker PostgreSQL 18 與 Redis 8 上重跑兩次，確認三門課與八題沒有重複。透過 FastAPI 驗證師生登入、三門課的題目與回合設定、學生建立八個對話及開場內容。尚未驗證瀏覽器及真實 AI 回覆。
