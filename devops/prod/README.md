# Production Deploy Guideline

## 一鍵部署

需要先準備：

- `backend/.env`：依照 `backend/.env.example`，`APP_ENV=production`
- `devops/prod/db_default_user_password.txt`：第一行放 PostgreSQL 密碼，與 `backend/.env` 的 `POSTGRES_PASSWORD` 相同
- `devops/prod/monitoring.env`：複製 `monitoring.env.example`，三個密碼都用 `openssl rand -hex 24` 產生（見下方「監控」）

在 repo 根目錄執行：

```
git pull
sudo make -C devops deploy
```

第一次部署（還沒有 `socrates-cloudflared` 容器）需要用 `sudo -E` 帶入 tunnel 的 connector token（`eyJ` 開頭，不是 tunnel ID），之後 `deploy` 會沿用容器裡的 token。看到「貼上 tunnel token：」後貼上 token（顯示為 `*`）再按 Enter，token 不會留在 shell history 或指令列：

```
cd ~/11501SoftwareEngineering-SocratesBot && CLOUDFLARE_TUNNEL_TOKEN="$(systemd-ask-password '貼上 tunnel token：')" && export CLOUDFLARE_TUNNEL_TOKEN && sudo -E make -C devops deploy
```

`deploy` 依序執行：

1. `prod-check`、`tunnel-check`：檢查 sudo、`backend/.env`（`APP_ENV`、DB 密碼一致、JWT/Teacher 金鑰）與 tunnel token，問題一次列出
2. `db-prod`：`db-network-prod` 網段不是 `10.200.200.0/24` 就重建、Redis volume 擁有者改為 999，啟動 PostgreSQL / Redis 並等待 healthy
3. `frontend-prod-build`：`frontend/dist` 改為 uid 1000 所有，build 並輸出
4. `backend-prod-deploy`：build 映像 → 容器內 `alembic upgrade head` → 重建並等待 healthy → nginx 在跑就 reload，重新解析 backend
5. `monitoring-prod`：更新監控用的 DB 角色權限（`monitoring-db-roles`），啟動 Grafana、Prometheus 與 exporters
6. `tunnel-prod`：重建 Cloudflare Tunnel
7. `nginx-prod`：重建 nginx（重新解析 backend、套用新的 `nginx.conf`）
8. `prod-status`：列出容器，檢查首頁與 nginx → backend → PostgreSQL/Redis，且沒有容器在 Restarting

每一步都可以單獨執行，例如只更新前端：`sudo make -C devops frontend-prod-build`。`sudo make -C devops db-prod-down` 會依序停掉 tunnel → nginx → backend → db；tunnel 容器刪掉後，下次部署要照第一次部署的方式帶入 token。

注意：

- 所有 compose 檔共用 project `prod`，orphan 警告已關閉，不要加 `--remove-orphans`（會停掉其他服務）
- 不要用 `down -v`，會刪掉 PostgreSQL 與 Redis 的資料
- backend 的 env 含 secrets，貼 log 時只 grep 錯誤行

## 監控（Grafana）

網址：`https://squicrates.ntnu.cc/grafana/`，管理員頁左側選單的「監控儀表板」也會連過去。

- **登入**：跟系統共用。nginx 對每個 `/grafana/` 請求先問後端 `GET /api/v1/auth/grafana`（只讀 refresh cookie、不輪替），是 super admin（`SUPER_ADMIN_ACCOUNTS`）才放行，並用 `X-WEBAUTH-USER` 告訴 Grafana 是誰（Grafana 的 auth proxy，第一次進來會自動建立帳號，角色 Editor）。沒登入會被導到 `/login`，登入後回 Grafana；登出後最多 30 秒（nginx 快取）就進不去
- **只有 nginx 可以帶 `X-WEBAUTH-USER`**：nginx 的 IP 固定為 `10.200.200.250`（`docker-compose.nginx.yml`），Grafana 只信任這個 IP；Grafana 本身不對外開 port
- **元件**（`docker-compose.monitoring.yml`，都在 `db-network-prod` 上、不對外開 port）
  - Grafana：儀表板放在 `devops/monitoring/grafana/dashboards/*.json`，用 provisioning 載入，UI 上改了不會存回去。要改儀表：在 UI 調整 → 匯出 JSON → 覆蓋檔案並 commit
  - Prometheus（保留 30 天）：抓 backend `/metrics`、`/api/v1/health` 探測（blackbox exporter）、postgres_exporter、redis_exporter。backend 的 `/metrics` 只在內部網路，nginx 對外回 404
  - nginxlog exporter：nginx 用 syslog（UDP，固定 IP `10.200.200.251`）送一份精簡的 access log 過來，轉成指標，用來看 nginx 自己擋下的請求（例如 `limit_req` 的 429，這些不會到後端）。原本的 `access.log` 照舊
- **儀表板**：AI 呼叫監控（趨勢與異常；各老師、課程的用量和單筆事件在管理員頁的「AI 用量與事件」）、平台使用狀況（讀 PostgreSQL）、API 健康度（總覽、流量、路由明細、錯誤、延遲；不含健康檢查和 Grafana 登入檢查的請求）、PostgreSQL、Redis（讀 Prometheus）
- **DB 角色**（`devops/monitoring/sql/monitoring_roles.sql`）
  - `grafana_ro`：唯讀、30 秒查詢上限，只能讀統計需要的表與欄位，讀不到對話內容、密碼、token、AI key
  - `postgres_exporter`：只有內建的 `pg_monitor`
  - **每次 migration 後要重跑** `sudo make -C devops monitoring-db-roles`（`deploy` 會自動跑），新的表或欄位才會有權限
- **Grafana 內建管理員** `grafana-admin`（密碼在 `monitoring.env`）只在緊急時用：登入表單已關閉，要用時暫時把 `GF_AUTH_DISABLE_LOGIN_FORM` 改成 false
- 單獨更新：`sudo make -C devops monitoring-prod`；停止：`sudo make -C devops monitoring-prod-down`（資料在 volume，不會刪）

### 本機（dev）

1. `devops/dev/monitoring.env`：一樣複製 `prod/monitoring.env.example` 並填入密碼
2. 啟動 DB（`make -C devops db-dev` 或 `docker compose -f devops/dev/docker-compose.db.yml up -d`）和本機後端（`make -C backend dev`）
3. `make -C devops monitoring-dev`（會先建立 DB 角色；`make db-reset` 之後要再跑一次 `make -C devops monitoring-dev-db-roles`）
4. 前端用 `pnpm dev`（不是 `dev:mock`）以 super admin 登入，再開 `http://localhost:8080/grafana/`；Prometheus 在 `http://localhost:9090`。dev nginx 也把 `/api/` 轉到本機後端，登入 API 有跟 prod 一樣的 rate limit，可以打 `http://localhost:8080/api/v1/auth/login` 測 nginx 的 429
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

4. If `db-network-prod` already exists with a different subnet, stop the stack (`sudo make -C devops db-prod-down`), then bring it back up with `sudo make -C devops db-prod`. Restart nginx and the tunnel afterwards.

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

### Nginx:
1.
```
sudo make -C devops nginx-prod
```

### To check containers
```
sudo docker ps
```

open your local browser and type: `https://squicrates.ssr.ntnu.cc`