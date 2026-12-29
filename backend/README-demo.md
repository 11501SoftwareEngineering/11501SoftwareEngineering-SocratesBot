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

依專案 README 啟動後端和前端。用以下開發帳號登入，確認「蘇格拉底探究課堂 Demo」裡有兩題。

| 身分 | 帳號 | 新建帳號的預設密碼 |
| --- | --- | --- |
| 老師 | dev-teacher | password1 |
| 學生 | dev-student | password1 |

腳本沿用專案的開發帳號初始化流程，會補建缺少的測試帳號。既有帳號沿用原密碼。學生進入題目後應看到開場訊息。匯入與查看原語言開場不需模型呼叫。要讓學生送出回答並取得 AI 回覆，請先由課程老師在備用機設定 OpenRouter 金鑰，確認模型可用。

## 3. 換成正式題目

清單預放「電車難題與選擇責任」和「生成式 AI 與作業公平」兩個範例。請在首次匯入前編輯 demo_topics.json，以 UTF-8 儲存。每題使用唯一且固定的 id，完整填寫 setup 的八欄。年齡層為 13-15、16-18 或 university_plus，回合上限為 5、10 或 15。活動語言固定為繁體中文。

在 backend 目錄先檢查清單，這一步只讀取檔案：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.demo_backup demo_topics.json --check
```

重跑時會跳過已發布的同 id 活動。要加入新版題目，請使用新的 id。課程使用固定識別碼，首次建立後請維持課程名稱。每題分別發布，若中途失敗，修正後可重跑。這份清單只還原專用課程及活動設定，原課程的對話、報告與金鑰需另外處理。

## 4. 已驗證範圍

在獨立 Docker PostgreSQL 18 與 Redis 8 上，兩次還原均成功，第二次沒有重複建立。FastAPI 登入、師生查閱兩題、學生建立對話及讀取開場均通過。瀏覽器操作和真實模型回覆尚待現場驗證。
