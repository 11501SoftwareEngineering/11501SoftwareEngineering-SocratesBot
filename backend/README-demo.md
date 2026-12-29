# Demo 課程匯入

預設讀取 `demo_topics.json`。加上 `--check` 只檢查清單，不連線資料庫。也可指定其他 JSON 路徑。

## 正式機（`APP_ENV=production`）

先在系統內建立（或確認既有）要展示用的教師帳號，再從 repo 根目錄透過執行中的 backend 容器匯入：

```bash
docker compose -f devops/prod/docker-compose.backend.yml exec backend \
  uv run --locked --no-build python -m scripts.demo_backup \
  --allow-production --teacher <既有教師帳號>
```

若要順便將既有的學生帳號加入這三門課，可加上一或多個 `--student <既有學生帳號>`；省略時不預先加入學生，腳本會印出各課程的邀請碼供學生自行加入。

正式環境不會執行開發 seed，也不會建立 `dev-teacher`、`dev-student`、`dev-admin` 等測試帳號。

## 本機開發環境（`APP_ENV=development`）

在已設定 `backend/.env`（`APP_ENV=development`）、已安裝套件且已完成 migration 的本機開發環境，從 `backend` 執行：

```powershell
uv run --locked python -m scripts.demo_backup
```

開發環境省略 `--teacher` 與 `--student` 時，預設沿用開發 seed 的 auth 初始化，補建缺少的測試帳號，既有帳號沿用原密碼。新建的教師 `dev-teacher`、學生 `dev-student` 使用開發 seed 預設密碼 `password1`。若指定 `--teacher` 和 `--student` 為其他帳號，請先建立對應帳號。

## 匯入後確認

匯入後確認校園議題 2 題、道德與標準 3 題、AI 與社會 3 題。重跑會保留已發布的同 ID 活動，並補齊新指定的學生（已離開或停權的成員會略過）。後兩門課名為暫名，部分內容依截圖補寫，正式展示前請確認題目規則。學生可讀取開場，實際 AI 回覆需要課程教師設定 OpenRouter 金鑰（或系統已設定 OpenRouter 金鑰）。
