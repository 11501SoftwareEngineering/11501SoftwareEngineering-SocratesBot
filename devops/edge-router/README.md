# 主機切換

`https://squicrates.ntnu.cc` 由兩台 VM 其中一台提供服務。使用中的 VM 每分鐘把資料庫備份傳給待命的 VM（見 `devops/prod/README.md`）。

| 目錄 | 內容 |
| --- | --- |
| `proxy/` | `squicrates-edge-proxy`：依變數 `ACTIVE_VM` 把流量送到 `OLD_VM`、`NEW_VM` 或 `TEMP_VM`（見 `devops/temp-site/README.md`）。其他值都回維護中 |
| `switch/` | `squicrates-edge-switch`：切換頁、健康檢查、自動切換與通知 |
| `agent/` | 每台 VM 執行的代理程式：回報狀態、停止或啟動 backend、匯入備份 |

## 開發

```
pnpm install
pnpm test
pnpm typecheck
```

每個檔案不超過 200 行。

## 從 GitHub 部署

有 repo 寫入權限的組員都能部署 `main` 上的版本：Actions → **Deploy Workers** → Run workflow，選擇 `switch` 或 `proxy`。

- `switch`：先確認切換頁的自動切換是「關閉」。只有擁有者能改這個設定。
- `proxy`：`active_vm` 選 `keep` 時沿用線上的 `ACTIVE_VM`。切換進行中時會拒絕部署，等切換完成再執行一次。
- `active_vm` 的其他選項只在用另一台電腦上線時使用（見 `devops/temp-site/README.md`），目標的健康檢查不正常時會拒絕。兩台 VM 之間一律用切換頁切換。
- `tsou.me` 的 Bot Fight Mode 可能要求 GitHub 的機器驗證，這時無法檢查網站，執行紀錄會顯示警告。請自己開啟警告裡的網址確認。

第一次使用前，由 repo 管理員設定一次：

1. 建立 Cloudflare 的 account API token：Workers `Editor`，範圍只選 `squicrates-edge-proxy` 和 `squicrates-edge-switch`。不要和切換頁的 `CF_API_TOKEN` 共用。
2. 在 GitHub 建立 environment `edge-workers`，Deployment branches 只允許 `main`。
3. 在這個 environment 加入 secrets `CLOUDFLARE_API_TOKEN` 和 `CLOUDFLARE_ACCOUNT_ID`。

## 手動部署 proxy

部署會覆寫 `ACTIVE_VM`。先到 Cloudflare dashboard 或切換頁確認目前的值，再帶入：

```
cd proxy
ACTIVE_VM=<目前的值> pnpm exec cf build
pnpm exec cf deploy --prebuilt
```

沒有帶入時建置會失敗，避免把流量切回舊的 VM。

Route 不在設定檔裡，由 `tsou.me` 的擁有者設定一次：`squicrates.tsou.me/*`，額度用完時設為 fail closed。`squicrates.ntnu.cc` 目前是 proxied，Route 寫 `squicrates.ntnu.cc/*` 不會觸發 Worker。

## 切換頁

`switch/`（`squicrates-edge-switch`）提供 `https://squicrates-switch.tsou.me`。它不經過任何 VM，所以主機故障時仍能使用。

- 手動切換：先把網站改成維護中，等舊主機停止並交出最後一份備份，新主機匯入並啟動後才開放流量。
- 自動切換：每 15 秒檢查一次，連續失敗 3 次才動作。預設關閉，擁有者可以在頁面改成「只記錄」或「開啟」。
- 只有確定舊主機不再寫入時才會接手：它回報已停止，或失聯超過 90 秒而且先前回報過失聯時會自行停止。只是失聯不算停止。
- 舊主機在線時，最多等 5 分鐘讓它交出最後一份備份。手動切換超過時限會自動取消；自動切換會改用上一份備份。
- 新主機匯入時離線或超過 15 分鐘，會自動取消，讓舊主機恢復服務。舊主機也無法恢復時，頁面可以再次切換。
- 強制切換時，操作者要自己確認舊主機已經停止，並接受遺失頁面上列出的資料。目標主機如果是上次切換前的主機，而且之後沒收過新備份，會使用它自己的資料庫。
- 待命的 VM 每次換映像檔或改 `backend/.env`，都會檢查 backend 能不能載入設定。不能載入時無法切換，也會寄通知。
- 故障、切換結果和備援失效會寄 email 給 `ALERT_TO`。

**「開啟」模式下，或切換進行中，VM 連不上切換頁 45 秒就會自行停止 backend。** 部署切換頁前先改成「關閉」。

### 第一次部署

1. 先部署 proxy，再建立 Cloudflare API token：Workers `Editor`，範圍只選 `squicrates-edge-proxy`。拿到這個 token 的人能讀到所有正式流量。
2. 設定 secrets：

	| 名稱 | 內容 |
	| --- | --- |
	| `PATTERN_SECRET` | `openssl rand -base64 32` |
	| `CF_ACCOUNT_ID`、`CF_API_TOKEN` | 上一步的帳號與 token |
	| `AGENT_TOKEN_OLD_VM`、`AGENT_TOKEN_NEW_VM` | 各自用 `openssl rand -hex 32` 產生 |
	| `ALERT_TO` | Cloudflare 上已驗證的收件地址 |

3. 部署：`cd switch && pnpm exec cf build && pnpm exec cf deploy --prebuilt`
4. 建立擁有者的 PAT：`PATTERN_SECRET=... pnpm exec pattern-admin bootstrap https://squicrates-switch.tsou.me`
5. 登入後到「管理 PAT」，為每位組員各發一個，名稱填本人。

擁有者的 PAT 90 天到期，到期後它發出的 PAT 也會失效。

## VM 代理程式

代理程式每 15 秒主動連到切換頁，VM 不用開放任何 port。它只會執行固定的動作，不接受任意指令。

安裝（兩台都要做，先完成 `devops/prod/README.md` 的備份設定）：

1. 複製 `devops/prod/agent.env.example` 為 `devops/prod/agent.env`，填入這台 VM 的 token，權限設為 `600`。
2. `sudo make -C devops agent-install BACKUP_USER=<執行帳號>`
3. 切換頁顯示兩台都在線上。

查看紀錄：`journalctl -u squicrates-agent -f`

接手時，原本的資料庫會改名為 `production_before_<時間>` 保留，最多留 3 個。舊主機故障前沒傳出去的資料可以從那裡找回。

### 部署新版本（藍綠部署）

先在待命的 VM 準備好新版本，再切過去。有問題時可以切回舊版。

1. 切換頁的自動切換改成「關閉」。
2. 待命的 VM：`git pull && make -C devops deploy-standby`。這一步不會啟動 backend，也不會更動正在使用的資料庫。
3. 等切換頁顯示可以切換。代理程式會先用資料庫的副本試跑 migration，升級和降版都會跑一次；失敗時頁面會顯示原因，網站不受影響。
4. 在切換頁切換。新主機匯入最後一份備份、執行 migration，再啟動新版本。
5. 確認新版本沒有問題後，在另一台也執行 `git pull && make -C devops deploy-standby`，再把自動切換改回原本的模式。

第 5 步完成前，舊版的 VM 只能手動切回，不能在主機故障時接手，因為降版要由主機執行。

待命的 VM 不要執行 `deploy`，它會啟動 backend，隨後被代理程式停止。

`git pull` 有更新 `agent/` 時，要執行 `sudo systemctl restart squicrates-agent`。

### 切回舊版

新版本有問題，而且另一台還沒更新時：

1. 自動切換保持「關閉」，另一台不要執行 `deploy-standby`。
2. 開啟切換頁。使用中的 VM 接手後會用目前的資料試跑降版，之後每 5 分鐘重跑一次；沒有通過時，頁面會顯示原因並擋下切換。backend 停止時也能切回，只要代理程式還在線；backend 執行中但超過 3 分鐘沒有新備份時，要先修好備份。
3. 按下切換，並確認頁面寫著「不會遺失資料」。如果頁面要求勾選強制切換，先不要繼續，依顯示的原因處理。
4. 切換完成後，確認網站恢復正常。修正好的版本再從待命的 VM 重新部署。

主機停止 backend 後，會複製一份資料庫，用 migration 的 `downgrade()` 降到舊版認得的版本，再交給另一台。主機自己的資料庫不會更動，新版期間寫入的資料也會一起帶過去。

因此每個 migration 都要有能執行的 `downgrade()`，寫法見 `backend/README.md`。

### 切換頁無法使用時

- 自動切換是「開啟」時，主機連不上切換頁 45 秒會停止 backend。要讓網站恢復，在主機上停止代理程式再啟動 backend：

	```
	sudo systemctl stop squicrates-agent
	devops/edge-router/agent/host.sh start
	```

	**切換頁恢復後，要照順序收尾。** 代理程式停止時，切換頁仍記得這台「失聯會自行停止」。直接放著，只要健康檢查連續失敗，就會讓另一台接手，造成兩台同時執行。

	1. 到切換頁把自動切換改成「關閉」。
	2. 在主機上執行 `sudo systemctl start squicrates-agent`。
	3. 確認頁面顯示這台在線，而且 backend 是「執行中」。
	4. 把自動切換改回原本的模式。

- 停用或移除代理程式（`agent-uninstall`）前，也要先把自動切換改成「關閉」。

- 流量方向錯誤時，由 `tsou.me` 的擁有者在 dashboard 修改 proxy 的 `ACTIVE_VM`。

## 兩台必須相同的設定

- `backend/.env` 的全部內容。不一致時的影響寫在 `backend/.env.example`。
- `devops/prod/monitoring.env`，`MONITORING_VM` 和 `MONITORING_PEER` 除外（見 `monitoring.env.example`）。
- `backend/config.yaml` 和 PostgreSQL 主版本。
- 部署的程式版本，部署新版本的過程除外。

## 測試

CI（`.github/workflows/devops-quality.yml`）會執行以下測試。

| 指令 | 內容 |
| --- | --- |
| `pnpm test` | proxy、切換流程模擬、權限 |
| `make -C devops agent-test` | 代理程式與接手腳本（需要 Docker） |
| `make -C devops backup-test` | 備份與還原（需要 Docker） |
