# Squicrates 後端

## 學生個人報告顯示語言

學生的 `GET`／`POST /sessions/{sessionId}/report` 依帳號已儲存的語言偏好（zh-TW／en／es）提供報告說明文字的譯文。切換語言後，前端沿用既有選單重新讀取報告；不重新評估或產生報告，不更動報告狀態、原始 `result_json`、native evidence、統計及版本。全班摘要流程保持原有行為。

老師端沿用 `GET /topics/{topicId}/reports`：不帶 query 時列出原始報告，不觸發全班逐份翻譯。按「檢視」時帶 `?session_id={sessionId}`，先驗證授課權限與 Session 所屬題目，再只回該份報告並依「查看者（老師）」的語言翻譯說明文字與 Q1 開場；統計仍為全題目的統計，跨題目 Session 回 404。學生端與老師端共用同一份報告、相同目標語言的譯文快取；開場沿用既有 `translated_opening` 快取，不放寬學生對話紀錄 API 的本人限制。老師端切換語言會刷新已開啟報告視窗；每份報告的說明與開場可能依序各等待最多 50 秒，因此單份查詢前端等待上限為 120 秒，整班列表維持 15 秒。列表的原始觀點文字和全班分類名稱不在本次翻譯範圍。

翻譯限於觀點總結、立場、理由、挑戰、修訂、探究連結、未解問題、限制及時間軸觀點描述。學生原話、引用 ID、回合和 evidence／attribution 等 enum 保留原值，引用區域可能仍是原對話語言。報告畫面的 Q1 問題沿用既有訊息 API 回傳的開場譯文，與對話頁一致，不另做一次報告開場翻譯；原始報告的問題文字與後續問題保留。對話紀錄尚未取得時先用已保存的問題文字；開場翻譯失敗時依下述備援流程處理，不自動把原文當作譯文。

翻譯失敗沿用 PR #341 的互動：學生報告與老師的單份報告視窗在 502／503／504、逾時（報告另含翻譯文字超額 413）時提供「再試一次翻譯」與「載入原文」。學生讀取 `GET /sessions/{sessionId}/report?original=true`，同時以 `GET /sessions/{sessionId}/messages?original=true` 讀取原始開場；老師讀取 `GET /topics/{topicId}/reports?session_id={sessionId}&original=true`。這些 GET 不呼叫翻譯模型、不重新產生報告，仍驗證原有權限。原文與譯文使用不同前端快取鍵；原文畫面持續顯示提示，重試翻譯成功後恢復譯文。更換 Session 或帳號語言時重設原文模式，不會為了看原文改動帳號語言。403／404 等權限／不存在錯誤維持原有處理。已在背景執行的報告生成不會因讀原文而取消。

來源語言優先採產生報告時保存的 `report_source.material.interfaceLanguage`；舊報告無此資訊時沿用題目語言。譯文以報告內容、來源／目標語言、模型及提示版本為鍵，存入該 ReportAttempt 原有 `generation_meta`；透過 JSONB 合併保留來源快照與其他欄位，不新增資料表或 migration。不同個人報告不共用譯文。

同語言或已有有效快取時不呼叫模型。首次讀取另一語言會使用課程擁有者金鑰，計入 report 用量。Redis 分散式鎖協調同一份報告譯文的並行請求，工作上限 50 秒、鎖租期 90 秒；其他請求只等待及讀取結果。失敗回 502／503，頁面沿用既有重新載入操作；不儲存不完整或多餘欄位。文字輸入合計超過 20,000 字元時回 413，不呼叫模型。服務商已處理但後端在保存前中斷時，日後重試仍可能再次計費。

## 學生開場訊息翻譯

既有 `GET /sessions/{sessionId}/messages` 會依學生已儲存的語言偏好（繁中、英文、西文）翻譯開場的顯示文字。老師的設定及資料庫原始訊息保留原文，後續學生／AI 歷史訊息不翻譯。同語言直接使用原文；譯文以來源、來源／目標語言、提示版本及模型為鍵，存於產生譯文的 Session 既有 `generation_meta`，不新增資料表。

同一題目的學生共用相同版本譯文，不共用學生對話或其他私人資料。Redis 快取保留 30 天，遺失／到期後可由資料庫既有譯文恢復，不必重新翻譯。不同資料庫、課程或題目不共用 Redis 快取；開場、語言、模型或提示版本改變後使用新的快取鍵。

首次讀取尚未快取的譯文會使用課程擁有者的模型與額度，計入 dialogue 用量。沿用既有 Redis 分散式鎖，讓不同後端程序的同時請求只有鎖擁有者呼叫模型；取得鎖後再次檢查快取。其他請求最多等待 50 秒並共用結果，失敗或等待逾時回 503，不自行追加模型請求。鎖租期 90 秒，大於整個工作 50 秒的時限；程序異常終止後鎖會到期。Redis 無法使用時回 503，不退回無鎖翻譯。模型失敗回 502／503，不寫入無效快取。

若服務商已處理請求，但後端在保存結果前當機或斷線，日後重試仍可能再次計費；本機鎖與快取無法保證服務商費用恰好一次。持久譯文隨承載它的 Session 刪除；若資料庫與 Redis 譯文均不存在，才需要重新生成。

沿用既有語言選單；偏好成功儲存後重新讀取訊息，串流進行中延後刷新，避免覆蓋尚未完成的回覆。翻譯失敗（502／503／逾時）時，學生對話頁不會停在錯誤頁，而是提示「再試一次翻譯」並提供「載入原文」；載入原文呼叫 `GET /sessions/{sessionId}/messages?original=true`，直接回老師原文、不呼叫模型。未新增頁面或獨立服務。

## 環境建置

1. 請確認本機已安裝以下工具：
    - Docker & Docker Compose
    - uv
    - Makefile

2. 複製環境設定檔：
    在專案根目錄:
    ```bash
    cp backend/.env.example backend/.env
    cp backend/config.yaml.example backend/config.yaml
    ```
    範本填的是正式環境的值。在本機要把 `backend/.env` 裡有 `dev:` 註解的項目改成註解裡的值，並為 `JWT_SECRET_KEY` 和 `TEACHER_API_KEY_SECRET` 各產生一把金鑰。
    `.env` 放密鑰；`config.yaml` 放非密鑰本機設定（見下方 Super Admin）。
    老師自備的 OpenRouter key 會加密後存進資料庫。`.env` 的 `TEACHER_API_KEY_SECRET` 是解密用的伺服器金鑰，至少 32 字元，可用 `openssl rand -hex 32` 產生。所有課程 AI 工作（含助教／學生觸發與背景報告）使用課程擁有者的 key；沒設時不能建立、發布活動或呼叫 AI（409）。`OPENROUTER_API_KEYS`（系統 key，可用逗號隔開多把，輪流使用）只供「AI 事件分析」使用，不會替老師付費。換掉 `TEACHER_API_KEY_SECRET` 之後，已存的老師 key 無法解密。

3. 在 repo 根目錄安裝鎖定的 Python 套件並啟用 pre-commit：
    ```bash
    make -C backend setup
    ```
    `make -C backend setup` 會依 `backend/uv.lock` 安裝套件並安裝 Git hook。提交時 Ruff 會修正 backend Python 的 lint 與格式問題，Gitleaks 會掃描整個 repo 的 staged 內容。

## 設定 Super Admin

管理員權限是靠 `backend/config.yaml` 的帳號名單提升，**不是**改資料庫的 `role`。名單內帳號在 login / `/users/me` 只回 `["SUPERADMIN"]`，只有他們能打 `/admin/*`，而且不論資料庫的 `role` 是什麼，都不能使用學生、老師的 API（403）。從名單移除並重啟後，就恢復成資料庫的身份。

1. 先用一般流程註冊並確認帳號的 `account_id`（註冊／登入用的帳號字串）。
2. 編輯 `backend/config.yaml`（沒有就從 example 複製）：

    ```yaml
    # Schema: app.core.yaml_config.YamlConfig
    SUPER_ADMIN_ACCOUNTS: [alice]
    ```

    把 `alice` 換成你的 `account_id`。不需要 admin 時設成 `[]`。
3. **重啟** `make -C backend dev`（設定在行程啟動時載入，改檔後不會熱更新）。
4. `config.yaml` 已 gitignore，不要 commit。

格式範本：`backend/config.yaml.example`。

## 開發用假資料（seed）

本機要測已合併的 auth／admin／學生 session API 時，用固定 catalog 灌入帳號與一門示範課（**僅** `APP_ENV=development`）。

前端／帳密／邀請碼／Topic ID 以 [docs/測試資料.md](../docs/測試資料.md) 為準。後端操作：

```bash
make -C backend db-dev          # 若 Postgres 尚未啟動
make -C backend seed            # 灌 DB + 協助把 dev-admin 寫進 config.yaml
make -C backend db-reset        # 互動確認後清空 schema 再 upgrade + seed
make -C backend db-reset CONFIRM=1   # 非互動（腳本用）
```

- 帳號：`dev-student` / `dev-teacher` / `dev-admin`；共用密碼 `password1`
- 邀請碼：`DEVSEED2`；topic id：`00000000-0000-4000-8000-000000000201`
- `make seed` 可重複執行（已存在的列會跳過）；改 `config.yaml` 後需**重啟** server
- 可選：在 `.env` 設 `SEED_DEV_DATA=true`，`make -C backend dev` 啟動時（migration 後）只灌 DB、**不**寫 `config.yaml`；預設 `false`

### `SEED_PACKS`（可選：只跑部分 seed pack）

Seed 依 **pack** 分段灌資料。平常不設即可；預設會跑完整核心組，等同前端測試資料文件裡的整套 catalog。

| Pack | 灌入內容 |
|------|----------|
| `auth` | 三個固定帳號（`dev-student` / `dev-teacher` / `dev-admin`）與共用密碼 |
| `course_graph` | 示範課程、邀請碼、topic，並把 `dev-student` 加進該課（依賴上面的帳號已存在） |
| `demo` | PR 展示用的示範課程、對話、報告、全班摘要和 AI 用量。預設不跑，平常用 `make -C backend demo`（見 [docs/PR展示.md](../docs/PR展示.md)） |

`SEED_PACKS` 用來**覆寫**這次要跑哪些 pack（逗號分隔、空白會被忽略）。讀取順序與其他設定相同：行程環境變數或 `backend/.env`（經 `settings`）。

- **未設或空字串** → 跑預設 `auth,course_graph`（順序固定：先 `auth` 再 `course_graph`）
- **有設定** → 只跑列出的 pack；未知名稱會報錯並中止
- **`course_graph` 必須同時含 `auth`**（否則拒絕）；若你寫 `course_graph,auth`，執行時仍會依依賴排成 `auth` → `course_graph`

適用時機例如：只想重灌帳號、暫時不要動課程圖。對 `make seed`、`make db-reset`，以及 `SEED_DEV_DATA=true` 的 lifespan 灌 DB 都生效（後者一樣不寫 `config.yaml`）。

```bash
# backend/.env 或匯出到 shell
SEED_PACKS=auth                 # 只灌帳號
# SEED_PACKS=auth,course_graph  # 與預設相同（可省略）
```

## 啟動開發伺服器
1. 啟動 docker 容器，裡面有 PostgreSQL 和 Redis. 
    在專案根目錄執行：
    ```bash
    make -C backend db-dev
    ```

    檢查容器狀態：
    ```bash
    docker compose ps
    ```

    關閉容器
    ```bash
    make -C backend db-dev-down
    ```

2. 啟動 FastAPI：
```bash
make -C backend dev
```
API 文件（只在 `APP_ENV` 為 `development` 或 `test` 時提供）:
http://localhost:8000/docs 
http://localhost:8000/redoc

確認 PostgreSQL 與 Redis 連線狀態:
http://localhost:8000/api/v1/health

### GitHub Pages 預覽（靜態 OpenAPI）

CI 會把與本機 `/docs` 同款的靜態 Swagger UI 發到 GitHub Pages（需在 repo Settings → Pages 將 Source 設為 **GitHub Actions**，並視情況保護 `github-pages` Environment）。僅在變更 `backend/**` 或此 workflow 時部署（可用 Actions → API Docs Pages → Run workflow 手動重建）：

- Swagger：`https://<owner>.github.io/<repo>/docs/`
- Redocly：`https://<owner>.github.io/<repo>/redoc/`
- 同 repo PR：`https://<owner>.github.io/<repo>/pr-preview/pr-<n>/docs/`（fork PR 不處理）

本機匯出／預覽（檔案預設在 `docs/openapi/`；`openapi-site` 預覽 URL 仍是 `/docs/`）：

```bash
make -C backend openapi-export               # → docs/openapi/openapi.json
make -C backend openapi-site                 # 建站並在 :8080 起 server → /docs/
make -C backend openapi-site PORT=9000       # 改 port
make -C backend openapi-site OUT=/tmp/site   # 改輸出路徑（此時 URL 為 /）
```

## 開發前檢查

在 repo 根目錄執行 `make -C backend fix` 自動修正 backend Python；送出 PR 前執行 `make -C backend check`，確認 Ruff、格式、`db-migration-check`，以及快速後端測試都通過。CI 會分開跑 Ruff 與 `db-migration-check`；pre-commit 在變更 `backend/alembic/` 時也會跑 `db-migration-check`。

## 資料庫遷移
**要修改資料庫前，請先告知其他人改動的欄位並進行討論。**

連線字串自動讀取 `config.py` 的 `DATABASE_URL`。  
新增的 model 需在 `app/models/__init__.py` import，autogenerate 才偵測得到。  

`APP_ENV=development` 時，啟動 FastAPI 會自動 upgrade head。  

請用 Make 目標（內部走 `scripts/run_alembic.py`），**不要**直接跑 `alembic` / `uv run alembic`：Alembic 1.20 用系統 locale 讀 `alembic.ini`，在 Windows CP950 下會因 UTF-8 繁中註解失敗。

```bash
make -C backend db-revision message="描述變更"   # autogenerate，產生後請人工檢查
make -C backend db-upgrade                        # upgrade head
make -C backend db-downgrade                      # 退回一版
make -C backend db-current                        # 目前 DB revision
make -C backend db-heads                          # 目前 migration head（應只有一個）
make -C backend db-migration-check                # 檢查是否對齊 origin/main，以及會不會遺失資料
```

### downgrade 必須能執行

正式環境切回舊版時會執行 `downgrade()`（見 `devops/edge-router/README.md`），`tests/integration/test_migration_round_trip.py` 會檢查每個 migration 都能來回執行。

- **改名**：`downgrade()` 改回原本的名稱，資料不受影響。
- **刪除欄位**：不要直接用 `op.drop_column`，改用 `app.core.column_archive`，切回時才能還原資料：

	```python
	def upgrade() -> None:
	    drop_column_keeping_data("users", "nickname")


	def downgrade() -> None:
	    restore_dropped_column(
	        "users", sa.Column("nickname", sa.Text(), nullable=False, server_default="")
	    )
	```

	欄位上的索引和約束要在 `downgrade()` 自行重建。保存的資料放在 `archive` schema，確定不會再切回後，用另一個 migration 刪除。
- **補回 `NOT NULL` 欄位**：要有 `server_default`，否則新版期間新增的資料會讓降版失敗。

`make -C backend db-migration-check` 會在新增的 migration 裡檢查這些規則，CI 和 pre-commit 也會執行。確定要刪除資料時，在同一行寫下原因：

```python
op.drop_table("old_table")  # allow-data-loss: 資料已搬到 new_table
```

## Python 環境
請不要直接使用 python 或 python3 指令，用 `uv run <.py file>`。這樣才會使用 uv 的建立環境
要新增修改任何套件，也請使用 uv 操作，不要直接使用 pip

## AI Prompt 與對話上下文

所有模型工作的 system prompt 放在 `app/core/prompts/*.toml`，由 `app/core/prompts.py` 依 stage 載入，例如 `dialogue`、`validity`、`status`、`personal_report` 與 `class_summary`。修改 prompt 文字時，請在同一個變更中更新該檔的 `version`，並保留文末的「版本：…」字面值與現有 strict JSON schema。版本字串格式為 `<stage>-<描述>-<版本>`，例如 `stage1-validated-complete-3.2.0`。

成功生成結果的 prompt 版本存在各表的 `generation_meta`（JSONB）欄位中，內容為 `{prompt_stage, prompt_version}`。`sessions.generation_meta.context_summary` 保存滾動摘要 checkpoint（摘要文字、已涵蓋訊息數與產生它的 prompt 版本）。舊資料沒有這些細節時為 NULL。學生回覆存於 assistant 的 `DialogueMessage`，設定生成存於 `InquiryRevision`，背景報告與班級摘要則存於各自的 attempt。完整對話仍保存在 `DialogueMessage`；若上下文超出預算，`Session` 只額外保存目前的摘要 checkpoint 和已涵蓋訊息數，舊訊息不會刪除。

`DIALOGUE_CONTEXT_TOKEN_BUDGET` 預設為 12,000，計算 system prompt、對話資料、strict schema、訊息格式、安全餘裕和輸出 token 預留。估算使用 `tiktoken` 的 `o200k_base`；OpenAI 以外的模型沒有本機 tokenizer，估算值多留 30%（`app/services/token_budget.py`）。各 stage 的輸出上限由 prompt registry 設定。

Prompt 和 tokenizer 在應用程式行程內載入；PostgreSQL 保存完整 transcript、prompt 來源 metadata 和目前摘要 checkpoint。此流程不使用 Redis 作為對話資料或 prompt 快取，之後若要加快速度，先依實際流量與 profiling 找出瓶頸。

## Stage 2 對話流程

每個學生回合依序執行三個模型階段（`app/services/dialogue_turn.py`）：

1. **validity**：判斷學生回答是否切題並說明理由（YES / NO）。NO 時只呼叫這一次，回覆為固定的離題訊息（`app/core/dialogue_messages.toml`），不呼叫後兩個階段。
2. **status**：產生這一回合的完整 progress 快照。
3. **planning**：產生可見回覆與提問方式（`present_counterexample` 或 `change_one_condition`）。

就緒由伺服器判定（`app/services/dialogue_progress.py`），不由模型決定。`goal_reached` 為真，需同時符合：

- 至少 3 個學生回合；
- 四個里程碑（position、reason、examination、response）都已達成，且每個證據都指向目前或之前的學生回合；
- response 在 examination 之後；
- 模型在 status 回報 `ready`。

儲存方式：

- `sessions.generation_meta.progress`：最新的 progress 快照。
- `dialogue_messages.generation_meta.analysis`：每則 AI 回覆的 move、status、safetyLevel，以及各階段的 prompt 版本。
- 寫入前 `save_exchange` 會先 `SELECT … FOR UPDATE` 鎖住 session，progress 與 goal 的更新在同一交易內序列化。

既有 session 沒有 progress：在它的第一個新回合前，會呼叫一次 status，對整段對話（附 exchange 編號）做補算，之後照常運作。這個補算每個 session 只做一次。

## 模型設定

- `OPENROUTER_DEFAULT_MODEL` 預設為 `openai/gpt-6-luna`。所有課程 AI 工作（包含 validity、個人報告、班級摘要）優先使用題目所選模型，未設定才用此預設。
- 各任務的 timeout 與 `max_tokens` 上限（`app/services/model_client.py`）：
  - 課程設定（`inquiry_setup`）：90 秒，上限 6400 tokens；推理模型送 `reasoning: {effort: low}`。
  - 開場訊息（`inquiry_opening`）：45 秒，上限 1200 tokens。
  - 其他任務：60 秒，上限 4500 tokens。
  - 呼叫端可以要求更小的值，不能超過上限。超時會拋出 `ModelTimeoutError`。
- `REASONING_MODELS`：模型目錄中的 8 個 OpenAI 模型。2026-11-20 於 OpenRouter 公開模型清單確認，這 8 個都列出 `reasoning` 參數。OpenAI 以外的模型則每個任務都送低推理強度。
- 對話回覆使用 topic 上設定的模型，沒有才使用 `OPENROUTER_DEFAULT_MODEL`。

## 個人報告的 progress 快照

- `report_attempts.generation_meta.progress` 在建立 attempt 時寫入當下的 `sessions.generation_meta.progress`。之後對話再變動，報告的依據不會改變。只有建立新 attempt 時才會取新快照；教師 retry 對 ready 或有效的執行中 attempt 會沿用，不強制重新產生。
- 沒有快照的 attempt（舊資料，或從未有 progress 的對話）只根據對話紀錄產生報告，快照欄位為 `NULL`。

## 尚未實作與刻意的設計選擇

- 離題回覆不顯示模型的內部推理（`thinkingProgress`），只顯示固定的說明文字。
- `safety_interruption` 與 `student_requested_stop` 尚未結束對話。`sessions.outcome` 目前有 CHECK 約束，新增 `interrupted` 需要先決定 migration 方式。
- 報告 schema 尚未映射新欄位，`ReportBody` 的形狀不變。

## 已知限制（部署前需處理）

- **tokenizer 估計限制**：所有模型都以 o200k_base 估算，OpenAI 以外的模型多留 30%。這是估計，未證明與 provider token 計數完全相同。
- 既有 session 的 progress 補算只在它的下一個新回合發生；既有 report attempt 不會回補快照。

## 課程設定（Stage 1）

- 建立 topic 時，課程描述在模型呼叫前經過守門（`app/services/teacher_input.py`）：長度 20 到 6000 字；拒絕鍵盤序列、重複填充、沒有字母的文字，以及單一字母佔比過高的內容。不通過回 422，不呼叫模型。
- 模型輸出的 topic、core_question、inquiry_focus 若為占位值（未指定、N/A 等），回 503，不儲存。
- 未指定背景時可補充通用概念；待查證條件列於 `warnings`，不假裝已搜尋。未指定排除事項時提供可編輯的適齡建議，保留相關教育主題的必要討論。
- 核心問題預設約 150–250 個中文字，交代情境、角色、衝突與條件，最後提出一個主問題。探究重點預設約 400–700 字，以 5–6 項展開比較面向、理由或證據及反例。篇幅是預設目標，教師明確指定其他長度時優先遵守，避免湊字數。
- 沿用原有八欄生成、依回饋修訂與開場重生流程；不新增前端控制項、單欄輔助 API 或網路搜尋功能。
- 課程設定超過 90 秒，回 504，教師的輸入保留在前端。
- 客戶端中止回 499 尚未實作。FastAPI 不會因為客戶端斷線而取消 handler，需要另外設計。

API transport, lifecycle and retry contracts: [integration guide](../docs/AI_BACKEND_CONTRACT.md).


### Stage3 原生班級統整

個人報告各自在對話結束後產生並供學生閱讀。班級摘要需等所有已建立對話結束、所有 completed/ended 對話的最新報告 ready，才可開始。缺少原生證據的舊報告須由教師重試端點重新產生。最多50份；超出輸入或token預算不會截斷資料。

使用原生 CentralReport 與動態觀點分組，模型只輸出定性群組，後端驗證成員與計算比例。無法分類的報告仍列入分母；全無足夠證據時直接產生結構化結果，不呼叫模型。私有原生結果保存在既有 JSON 欄位；既有教師編輯／審核／發布／撤回及學生 DTO 不變。詳見 docs/AI_BACKEND_CONTRACT.md。無新增 migration。

測試：`pytest tests/unit/test_central_synthesis.py tests/unit/test_stage3_jobs.py tests/api/v1/test_summary_routes.py -q`。真實資料庫測試為 `tests/integration/test_native_stage3_postgres.py`，需要 disposable `SESSION_TEST_DATABASE_URL`。httpyac 手動驗收見 `scenarios/user-journey/native-stage3/README.md`，不能將未執行的 scenario 視為測試通過。


### Teacher usage metering

Usage follow-up requires Alembic revision `b8e39a1547c2`. GET `/api/v1/users/me/ai/usage` aggregates provider requests attributed to the authenticated course teacher in the current UTC month, including retries/failed output. Unknown token totals/cost are null, not zero. No historic provider-account backfill. See [API contract](../docs/AI_BACKEND_CONTRACT.md#real-usage-metering-usage-follow-up-branch-not-deployed) for ownership, failure semantics and examples. Ledger recording uses a separate DB connection; size the pool for request/job connections plus metering writes.


### AI diagnostics and response traces

AI calls emit `ai_event <event>` logs on `app.ai`; the event's fields are structured attributes, and failure events (`call_failed`, `validation_failed`, `job_failed` and similar) log at WARNING. Each model call is also a `chat <model>` span. Browser responses include `X-Request-ID` (also exposed through CORS): it is the request's OpenTelemetry trace id. Open it in Grafana Tempo, or filter Loki by `trace_id`, to find the request and its validity/status/planning call IDs; local console lines end with `trace_id=<id>`. Set `OTEL_EXPORTER_OTLP_ENDPOINT` (see `.env.example`) to send traces and logs to the monitoring stack. Background events include report/summary job IDs. Logs include requested/actual model when available, task, prompt version/hash, schema hash, output cap, response status, finish reason, token/reasoning counts, latency, provider generation ID and usage-record ID. Normal events exclude messages, responses and credentials. Exported spans and logs keep an exception's type and frames but not its message, which can hold user data; the console prints the whole traceback.

SQL query echo is now disabled by default. Set `SQL_ECHO=true` explicitly in development only if SQL debugging is needed. To inspect a model's returned output, set `AI_TRACE_ENABLED=true` with `APP_ENV=development` and restart the backend. Redacted response JSON is written to `backend/.local/ai-traces/ai-responses-<pid>.jsonl`, rotating at1MB with3 backups per worker; directory is Git-ignored. This records responses, not prompts/headers; credentials and reasoning text are removed. It is disabled by default and never enabled in production by this flag. Responses may contain student text: use only authorized development data, restrict access and delete the files after debugging.

See [AI debug playbook](../docs/AI_BACKEND_CONTRACT.md#ai-call-debugging-usage-and-diagnostics-follow-up) for pinpointing truncation versus malformed/schema/evidence/provider errors. Instrumentation does not change model selection, prompts, token limits or retry behavior, and does not prove the cause of an earlier unlogged502.


Developer handoff: the [step-by-step diagnostics walkthrough](../docs/AI_BACKEND_CONTRACT.md#developer-walkthrough) covers startup/configuration, collecting X-Request-ID, Windows/Bash log filtering, interpreting a status truncation example, reading redacted response files, missing-log troubleshooting, and the exact evidence to include in a bug report. Start there when investigating a502; the logging feature itself does not fix it.


Stage2 truncation follow-up: status prompt `stage2_status-1.0.1` provides3000 output-token headroom for both new-turn status and old-dialogue progress catch-up (formerly1000). Restart the backend after upgrading; confirm version/cap in `call_started` logs. `progress_catch_up_started` identifies catch-up. Read the [measured reproduction and compatibility notes](../docs/AI_BACKEND_CONTRACT.md#stage2-status-truncation-hot-fix-local-follow-up-above-pr274). The captured-response regression test uses mocks and makes no paid requests.

Stage2 relevance follow-up: validity prompt `stage2_validity-1.0.2` accepts relevant answers without reasons, including uncertainty and premise challenges. Status still evaluates evidence and goal readiness. See [gate correction and verification limits](../docs/AI_BACKEND_CONTRACT.md#stage2-relevance-gate-correction-pr275). Restart to load the new prompt.

Server key rotation: set OPENROUTER_API_KEYS to one key or several separated by commas, and restart. These keys serve only the admin incident analysis, never course AI;429/402 cool the failed server key and try another, at most3 distinct keys per model call. With one key, a429/503 that asks for a pause of at most two seconds is retried once. See [configuration, sequence and operational limits](../docs/AI_BACKEND_CONTRACT.md#server-key-rotation). State is per worker; additional keys do not guarantee extra OpenRouter capacity.

## AI 事件分析

管理員後台的「AI 事件分析」對一個失敗請求的 trace 產生報告：錯誤類別、根因、要修改的檔案與函式、修正建議，以及重現錯誤的 Python 腳本。完整報告在 Grafana 的「AI 事件分析」儀表板看，見 `devops/prod/README.md` 的「監控（Grafana）」。

- **流程**：`POST /api/v1/admin/incident-analyses` 收到 trace id 後，從 Tempo 與 Loki 收集證據：觸發的請求、時間軸、span 樹、前一分鐘的其他請求、錯誤日誌，以及 traceback 中屬於 `app/` 的程式碼片段（`app/services/incident_evidence.py`）。Span 與日誌各最多 100 筆：先留出錯的 span 與它的上層、錯誤與警告日誌，其餘依時間取最早的，時間軸最後一行寫出省略的數量。接著依序呼叫模型三次：分流（三種模式選一）、該模式的專家分析、產生重現腳本（`app/services/incident_runner.py`）。狀態依序是 `queued`、`collecting`、`analyzing`、`done`，任何一步出錯就變成 `failed` 並附上原因
- **模型**：用 AI 機器人的 `OPENROUTER_BASE_URL`、server key 與 `OPENROUTER_DEFAULT_MODEL`；`INCIDENT_ANALYSIS_MODEL` 可另外指定。Prompt 是 `app/core/prompts/incident_*.toml`，用繁體中文並寫明 JSON 格式；模型回覆不符合格式時，分析直接失敗，不會留下結果
- **權限**：跟其他管理員 API 一樣，只有 `SUPER_ADMIN_ACCOUNTS` 裡的帳號能用
- **儲存**：不寫資料庫。進行中的分析只在這個 process 的記憶體，最多同時 2 個（`INCIDENT_ANALYSIS_MAX_CONCURRENT`），結束後保留 1 小時讓頁面讀回；同一個 trace 進行中時，再次開始會回傳同一個分析。每個結束的分析記一筆 `incident_report` 日誌（含完整報告與腳本），由 Loki 保存

### 在本機重現報告裡的錯誤

正式環境只產生腳本，不會執行。要在自己的電腦上執行：

1. 在管理員後台「AI 事件分析」的結果按「下載事件 JSON」（分析結束後 1 小時內）。
2. 啟動本機後端（`make -C backend dev`），並確認 `dev-teacher` 能登入（`make -C backend seed`）。
3. 在 repo 根目錄執行：

   ```bash
   make -C backend repro INCIDENT="$HOME/Downloads/incident-<id>.json" BASE_URL=http://localhost:8000
   ```

`INCIDENT` 請給絕對路徑，因為 `make -C` 會先切換到 `backend/`。

腳本是模型根據正式環境的證據寫的，證據可能夾帶使用者輸入，所以每一版腳本（包括 Fix 與 Rethink 改寫的）執行前都會印出來，輸入 `y` 才會執行；其他輸入就停止，腳本留在目錄裡。`BASE_URL` 只接受 `localhost`、`127.0.0.1` 或 `::1`。

腳本以子行程執行，只拿到 `BASE_URL`、`REPRO_ACCOUNT_ID`、`REPRO_PASSWORD`（預設 `dev-teacher`、`password1`），你環境裡的 key 不會傳給它，但它仍有你帳號的檔案與網路權限。每次執行的結果分三種：

- 輸出中出現報告的預期訊號（例如 `HTTP 500 Internal Server Error`）：重現成功，結束。
- 腳本崩潰（exit code 非 0）：把腳本與錯誤輸出交給模型修正（Fix），再跑一次。
- 跑完卻沒有預期訊號，或超過 `--timeout` 秒：交給模型重新設計（Rethink），再跑一次。

最多 3 次。每次的 `repro.py` 與 `output.txt` 存在指令印出的目錄 `backend/.local/incident-repro/<時間>-<id>/attempt-<n>/`。Fix 與 Rethink 用的是你本機 `backend/.env` 的模型設定，會產生用量。
