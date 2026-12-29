# Production Deploy Guideline

## 一鍵部署

需要先準備：

- `backend/.env`：依照 `backend/.env.example`，`APP_ENV=production`。JWT／Teacher 金鑰仍是範例值，或 `CORS_ORIGINS` 含 `*` 時，backend 不會啟動
- `backend/config.yaml`：backend 容器以 uid 1000 執行，檔案要讓它讀得到（例如 `chmod 644`）
- `devops/prod/db_default_user_password.txt`：第一行放 PostgreSQL 密碼，與 `backend/.env` 的 `POSTGRES_PASSWORD` 相同
- `devops/prod/monitoring.env`：複製 `monitoring.env.example`，三個密碼都用 `openssl rand -hex 24` 產生（見下方「監控」）

在 repo 根目錄執行：

```
git pull
sudo make -C devops deploy
```

帳號在 `docker` 群組時，不需要 `sudo`。

`deploy` 依序執行：

1. `prod-check`：檢查 sudo、`backend/.env`（`APP_ENV`、DB 密碼一致、JWT/Teacher 金鑰），問題一次列出
2. `images-prod`：目前的 commit 有版本標籤時，從 GHCR 拉取 backend 與 frontend 映像檔。沒有標籤，或 GHCR 無法使用時，改在本機建置
3. `db-prod`：`db-network-prod` 網段不是 `10.200.200.0/24` 就重建、Redis volume 擁有者改為 999，啟動 PostgreSQL / Redis 並等待 healthy
4. `frontend-prod-build`：`frontend/dist` 改為 uid 1000 所有，從映像檔輸出前端檔案
5. `backend-prod-deploy`：容器內 `alembic upgrade head` → 重建並等待 healthy。單獨執行時會 reload 運作中的 nginx，完整部署則由下一步重建
6. `nginx-prod`：重建 nginx（重新解析 backend、套用新的 `nginx.conf`）
7. `monitoring-prod`：更新監控用的 DB 角色權限（`monitoring-db-roles`），啟動 Grafana、Prometheus、exporters 與 Alloy、Tempo、Loki
8. `prod-status`：列出容器，檢查首頁與 nginx → backend → PostgreSQL/Redis，且沒有容器在 Restarting

每一步都可以單獨執行，例如只更新前端：`sudo make -C devops frontend-prod-build`。`sudo make -C devops db-prod-down` 會依序停掉 nginx → 監控 → backend → db。

注意：

- 所有 compose 檔共用 project `prod`，orphan 警告已關閉，不要加 `--remove-orphans`（會停掉其他服務）
- 不要用 `down -v`，會刪掉 PostgreSQL 與 Redis 的資料
- backend 的 env 含 secrets，貼 log 時只 grep 錯誤行

## 資料庫備份（兩台 VM）

正在執行 backend 的 VM 是主機，每分鐘把 `pg_dump` 經 SSH 傳到另一台待命機。兩台都安裝相同的排程，腳本會自己判斷角色：主機只傳送，待命機只接收。切換後不用改設定。

待命機把備份放在 `~/db-backups`，保留最近 60 份每分鐘、24 份每小時、7 份每日的備份，並在每小時 30 分試還原最新一份。

安裝（兩台都要做）：

1. 兩台的執行帳號都要能不用 `sudo` 執行 `docker`，並能免互動 SSH 到對方。
2. 複製 `prod/backup.env.example` 為 `prod/backup.env`，填入對方的位址。
3. 執行 `sudo make -C devops backup-install`。用其他帳號安裝時加上 `BACKUP_USER=<執行帳號>`。

更新腳本只要 `git pull`。`backup/systemd/` 有變更時，才要重跑 `backup-install`。

查看狀態：

```
systemctl list-timers 'squicrates-backup*'
journalctl -u squicrates-backup -u squicrates-backup-check --since '10 min ago'
```

安裝切換頁與代理程式後，待命機超過 3 分鐘沒收到備份會寄 email（見 `devops/edge-router/README.md`）。每小時試還原的失敗只記錄在 journal。

還原到新的資料庫，不會覆寫現有資料庫：

```
devops/backup/restore.sh ~/db-backups/minute/<時間>.dump <新資料庫名稱>
```

修改腳本後執行 `make -C devops backup-test`（需要 Docker，約 30 秒）。停用備份：`sudo make -C devops backup-uninstall`。

## 只接受本機連線

由 Cloudflare Tunnel 提供服務的 VM 不需要對外開放 80 port。在 `devops/prod/.env` 加上 `NGINX_BIND=127.0.0.1`，再執行 `make -C devops nginx-prod`。沒有設定時維持 `0.0.0.0`。

## 監控（Grafana）

網址：`https://squicrates.ntnu.cc/grafana/`，管理員頁左側選單的「監控儀表板」也會連過去。

- **登入**：Grafana 使用自己的帳號系統，與本系統的帳號分開，因此後端或資料庫停止運作時仍可登入。nginx 只負責轉發 `/grafana/`，並對 `/grafana/login` 的登入請求（POST）套用與系統登入相同的頻率限制（每分鐘 20 次），但兩者分開計算
  - 初始管理員帳號為 `grafana-admin`，密碼為 `monitoring.env` 中的 `GRAFANA_ADMIN_PASSWORD`。此設定僅在 Grafana 首次啟動時寫入
  - 帳號名稱與密碼可在登入 Grafana 後自行修改
  - 帳號資料儲存在 `grafana_data_prod` volume 中，重新啟動或重新部署都會保留。只有刪除 volume 後，才會恢復為初始帳號與密碼
  - 其他使用者由管理員在 Grafana 中建立，預設角色為 Viewer（僅能檢視）；需要編輯儀表板者，可調整為 Editor。不開放自行註冊
  - 忘記管理員密碼時，可執行 `sudo docker exec socrates-grafana grafana cli admin reset-admin-password '<新密碼>'` 重設
- **元件**（`docker-compose.monitoring.yml`，都在 `db-network-prod` 上；Prometheus、Loki、Tempo 的 port 只開在本機的 `127.0.0.1`）
  - Grafana：儀表板放在 `devops/monitoring/grafana/dashboards/*.json`，用 provisioning 載入，UI 上改了不會存回去。要改儀表：在 UI 調整 → 匯出 JSON → 覆蓋檔案並 commit
  - Prometheus（保留 30 天）：只負責儲存，由 Alloy 每 15 秒收集後寫入（`devops/monitoring/alloy/metrics.alloy`，dev 共用）：backend `/metrics`、`/api/v1/health` 探測（blackbox exporter）、postgres_exporter、redis_exporter。backend 的 `/metrics` 只在內部網路，nginx 對外回 404
  - nginxlog exporter：nginx 用 syslog（UDP，固定 IP `10.200.200.251`）送一份精簡的 access log 過來，轉成指標，用來看 nginx 自己擋下的請求（例如 `limit_req` 的 429，這些不會到後端）。原本的 `access.log` 照舊
  - Alloy：backend 用 OpenTelemetry 把 trace 和日誌以 OTLP 送到 `socrates-alloy:4318`（`docker-compose.backend.yml` 的 `OTEL_EXPORTER_OTLP_ENDPOINT`），Alloy 轉給 Tempo 和 Loki。Alloy 停掉時 backend 照常運作，這段期間的 trace 和日誌只留在 backend 的 console（`docker logs socrates-backend`）
  - Tempo（trace，保留 7 天）、Loki（日誌，保留 30 天）：資料在 `tempo_data_prod`、`loki_data_prod` volume。回應標頭 `X-Request-ID` 就是該請求的 trace id：在 Grafana 的 Explore 選 Tempo 貼上即可開啟；日誌展開後可從 `trace_id` 跳到 trace，trace 的 span 也可跳回同一個 trace 的日誌。Grafana 未安裝 Logs / Traces Drilldown（`GF_PLUGINS_PREINSTALL_DISABLED`），請用 Explore 或儀表板
- **兩台 VM 同步**：每台的 Alloy 只收集自己這台，再同時寫到兩台，所以在任一台的 Grafana 都看得到兩台的紀錄，並用 `vm` 標籤區分。API 健康度、PostgreSQL、Redis 儀表板可以選 VM；待命的 VM 沒有執行 backend，選它時 API 健康度會顯示離線。沒有設定時只存在本機
  1. 兩台各自在 `monitoring.env` 填 `MONITORING_VM`（這台的名稱，`old` 或 `new`）和 `MONITORING_PEER`（另一台的 Tailscale IP，`tailscale ip -4 <主機名稱>`）
  2. Tailscale 的存取規則只允許兩台 VM 互連 TCP 3100、4317、9090。這些服務沒有密碼，**不要開放給其他裝置**：日誌可能含有使用者資料
  3. 兩台各執行一次 `sudo make -C devops monitoring-share`，再執行 `make -C devops monitoring-prod`。待命 VM 的資料庫還沒有網站的資料表時會顯示警告，監控照常啟動，接手時會自動補上資料庫權限
  - 只同步啟用之後的紀錄。另一台離線時，這台照常記錄：恢復後會補傳最近約 8 小時內的指標；日誌和 trace 約 5 分鐘內恢復才會補傳。這段期間 Alloy 重新啟動的話，尚未送出的會遺失
  - 停用：清空 `MONITORING_PEER` 後執行 `make -C devops monitoring-prod`，再執行 `sudo tailscale serve reset`（會清除這台所有的 serve 設定）
- **儀表板**：AI 呼叫監控（趨勢與異常，不顯示花費；各老師、課程的用量和單筆事件在管理員頁的「AI 用量與事件」）、平台使用狀況（即時上線人數讀 Prometheus，其餘讀 PostgreSQL）、API 健康度（總覽、流量、路由明細、錯誤、延遲；不含健康檢查的請求）、PostgreSQL、Redis（讀 Prometheus）、日誌與追蹤（日誌量、WARNING/ERROR 日誌、AI 失敗事件、慢或失敗的 trace；讀 Loki、Tempo）、AI 事件分析（見下一項）
- **AI 事件分析**：對一個失敗請求的 trace 產生報告，內容有錯誤類別、根因、要修改的檔案與函式、修正建議，以及重現錯誤的 Python 腳本
  - 開始分析：前端管理員後台的「AI 事件分析」（只有 Super Admin）。「日誌與追蹤」的 trace 表格與 Loki 日誌的 `trace_id` 都有「用 AI 分析」連結，另開分頁到這一頁並帶上 trace id。Grafana 會在站內路徑前面加 `/grafana`，所以連結寫成 `/grafana/../admin/incidents`，由瀏覽器解析成 `/admin/incidents`
  - 分析在 backend 進行：backend 讀 Tempo 和 Loki（`docker-compose.backend.yml` 的 `INCIDENT_ANALYSIS_TEMPO_URL`、`INCIDENT_ANALYSIS_LOKI_URL`），附上 traceback 中我們自己程式碼的片段，再用跟 AI 機器人相同的 `OPENROUTER_BASE_URL`、server key 與 `OPENROUTER_DEFAULT_MODEL` 呼叫模型（`INCIDENT_ANALYSIS_MODEL` 可另外指定模型）。正式環境只產生腳本，不會執行
  - 看報告：Grafana 的「AI 事件分析」儀表板，讀 Loki 的 `incident_report` 日誌（每個分析結束時一筆，含完整報告與腳本），跟日誌一樣保留 30 天。不寫資料庫；進行中的分析只在 backend 的記憶體，backend 重啟時會中斷
  - 在本機重現報告裡的錯誤：見 `backend/README.md` 的「AI 事件分析」
- **DB 角色**（`devops/monitoring/sql/monitoring_roles.sql`）
  - `grafana_ro`：唯讀、30 秒查詢上限，只能讀統計需要的表與欄位，讀不到對話內容、密碼、token、AI key
  - `postgres_exporter`：只有內建的 `pg_monitor`
  - **每次 migration 後要重跑** `sudo make -C devops monitoring-db-roles`（`deploy` 會自動跑），新的表或欄位才會有權限
- 單獨更新：`sudo make -C devops monitoring-prod`；停止：`sudo make -C devops monitoring-prod-down`（資料在 volume，不會刪）

### 本機（dev）

1. `devops/dev/monitoring.env`：一樣複製 `prod/monitoring.env.example` 並填入密碼
2. 啟動 DB（`make -C devops db-dev` 或 `docker compose -f devops/dev/docker-compose.db.yml up -d`）；要看 API 的指標、trace 和日誌再啟動本機後端（`make -C backend dev`）。後端要送 trace 和日誌，`backend/.env` 需設 `OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318`（Alloy 只開在本機的 4317/4318）
3. `make -C devops monitoring-dev`（會先建立 DB 角色；`make db-reset` 之後要再跑一次 `make -C devops monitoring-dev-db-roles`）。dev 的 Tempo 與 Loki 開在本機的 3200 與 3100，本機後端的 AI 事件分析預設就讀它們；dev nginx 會把「用 AI 分析」連結的 `/admin/` 轉到前端的 Vite 開發伺服器（`http://localhost:5173`）
4. 開啟 `http://localhost:8080/grafana/`，以 `grafana-admin` 和 `dev/monitoring.env` 中的 `GRAFANA_ADMIN_PASSWORD` 登入（若已在 Grafana 中修改過，請使用修改後的帳號密碼）；Prometheus 位於 `http://localhost:9090`。Tempo 保留 3 天、Loki 保留 7 天。dev nginx 也會將 `/api/` 轉發至本機後端，登入 API 套用與正式環境相同的頻率限制，可以對 `http://localhost:8080/api/v1/auth/login` 發送請求，測試 nginx 回傳的 429
5. 停止：`make -C devops monitoring-dev-down`

## 單一步驟部署

Please follow this order:

### Database (Must be first to create docker network):
1. At `/devops/prob`, add `db_default_user_passwor.txt`, and put your default postgres password at the first line.

2. 
```
sudo make -C devops db-prod
```

3. One-time, only if the redis volume already exists and is owned by root (redis runs as uid 999). Confirm the volume name with `sudo docker volume ls` first (the project prefix is usually `prod_`):
```
sudo docker run --rm -v prod_redis_data_prod:/data alpine chown -R 999:999 /data
```

4. If `db-network-prod` already exists with a different subnet, stop the stack (`sudo make -C devops db-prod-down`), then bring it back up with `sudo make -C devops db-prod`. Restart nginx afterwards.

### Backend:
1. At `/backend/.env`, followed by `/backend/.env.example`
   
2. Sync DB alembic version (`alembic upgrade` is outside backend container, `POSTGRES_HOST` should be `127.0.0.1`, not `db` in `/backend/.env`)
```
POSTGRES_HOST=127.0.0.1 make -C backend db-upgrade
POSTGRES_HOST=127.0.0.1 make -C backend db-migration-check
```

3.
To update backend to newer version
```
sudo make -C devops backend-prod-build
```

To restart current version
```
sudo make -C devops backend-prod
```

### Frontend:
0. Before the first build on a new host, create the bind-mount directory owned by the `node` user (uid 1000), so Docker does not create it as root (run from the repo root):
```
mkdir -p frontend/dist && sudo chown 1000:1000 frontend/dist
```

1.
```
sudo make -C devops frontend-prod-build
```

2. check if there is new build in `/frontend/dist`.

### Nginx

從專案根目錄執行 `sh devops/prod/test-nginx.sh`。腳本會在不開放連接埠的獨立 Docker 容器中執行 `nginx -t`，以測試檔案檢查安全標頭、快取、Host、API 大小限制及 Grafana 轉址。這一步不需啟動後端或存取資料庫。

首次加入 `security_headers.conf` 掛載時，部署人員需用 `sudo make -C devops nginx-prod` 重建容器。驗收已建置的前端時，對首頁、學生端路由、`/version.json` 和實際的 `/assets/*.js` 執行 `curl -I`。本機直連容器請帶 `-H 'Host: squicrates.ntnu.cc'`，未知 Host 會直接斷線。

- 首頁、`/index.html` 及 SPA 路由應回傳 `no-cache`，`/version.json` 應為 `no-store`，帶雜湊的資源則保留一年快取及 `immutable`。
- 直接開啟或重新整理 `/login`、`/student/courses` 應回 200。`/foo` 應保留原網址並顯示 Vue 的「找不到頁面」，HTTP 狀態為 404。`/cgi-bin/formnow.cgi` 和 `/WEB-INF/lib/` 也應回 404。
- 前端在 `frontend/src/router/index.ts` 新增頂層路由時，請通知 DevOps 同步更新 `nginx.conf` 的 SPA 白名單與 `test-nginx.sh`。僅 `/admin`、`/teacher`、`/student` 接受子路徑。
- `/grafana` 應轉址至相對路徑 `/grafana/`，以保留 HTTPS。登入後確認儀表板能查詢資料，Grafana Live 的 WebSocket 能升級至 101。
- HSTS 只在 Cloudflare 設定，nginx 不送。
- COEP 使用 `require-corp`。發布前需透過 Cloudflare 驗證登入、學生語音輸入、聊天串流和 Grafana Live。若有跨來源資源受阻，依 #393 測試 `credentialless` 並記錄結果。

### To check containers
```
sudo docker ps
```

open your local browser and type: `https://squicrates.ssr.ntnu.cc`