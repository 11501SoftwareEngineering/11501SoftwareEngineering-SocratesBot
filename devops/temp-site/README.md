# 用另一台電腦上線

兩台 VM 都故障時，用另一台電腦（例如 Mac）提供 `https://squicrates.ntnu.cc`。網站用 `make deploy` 部署，使用者看到的和平常一樣，差別只有資料。只要有一台 VM 正常，就改用切換頁（見 `devops/edge-router/README.md`）。

使用者在流量改變時要重新登入。這段期間產生的資料不會併回 VM。

## 上線

需要 Docker（Mac 上用 OrbStack 或 Docker Desktop）和 tunnel token。用獨立的 clone 執行，不要用平常開發的那一份，並先停止開發環境。

```
make -C devops temp-on [BACKUP=<備份檔的完整路徑>]
```

`BACKUP` 是**選用**的：

| 執行方式 | 使用的資料 |
| --- | --- |
| `make -C devops temp-on BACKUP=$HOME/backup.dump` | 指定的備份。現有帳號可以登入，備份之後的資料不在 |
| `make -C devops temp-on` | 這台電腦 `~/db-backups` 裡最新的備份。沒有任何備份時，從空的資料庫開始 |

從空的資料庫開始時，**現有帳號都無法登入**。腳本會建立一組老師（`teacher`）與五組學生（`student-1` 到 `student-5`），密碼在 `devops/temp-site/runtime/accounts.txt`。

它會產生缺少的設定、執行 `make deploy`、匯入備份、接上 tunnel，確認能從外部連到後詢問是否更改流量。回答不要就只是試跑，可以平時先做一次，真的故障時會快很多。

- 第一次會詢問 AI key 與 tunnel token，不需要 Cloudflare 帳號。
- 要使用老師存在備份裡的 AI key，先把 VM 的 `backend/.env` 複製過來。自動產生的設定無法解密它們，老師要重新填寫。
- 網站已經在執行時不會重新部署。更新程式：`git pull && make -C devops deploy`。
- 流量由 GitHub 的 **Deploy Workers** 更改，需要 repo 寫入權限。已登入 `gh` 時會自動觸發，否則依畫面說明到網頁上按。約需 2 分鐘。

### 事先準備

- `tsou.me` 的擁有者執行一次 `make -C devops temp-tunnel`（需要 `jq` 與已登入的 `cf`），用密碼管理器把顯示的 tunnel token 分享給負責的組員。
- 選用：定期複製一份備份到那台電腦，兩台 VM 都故障後就無法取得。備份是 `pg_dump` 產生的 `.dump` 檔，在待命 VM 的 `~/db-backups/minute/`，檔名是 UTC 時間。它含有學生個資，只放在硬碟有加密的電腦，不要上傳到其他地方。

### 注意

- **同一時間只能有一台電腦這樣做。** 兩台用同一個 token 時，訪客會隨機連到其中一台。
- 會防止電腦閒置睡眠，但闔上螢幕仍會中斷網站。請接上電源。
- 更改流量前，先到切換頁確認自動切換是「關閉」（只有擁有者能改），而且沒有進行中的切換。
- 流量在這台時，切換頁不會更改流量方向；切換會先啟動目標 VM 的 backend，再停在「把流量導向新主機」並寄通知給擁有者，執行 `temp-off` 後才會完成。

## 回到 VM

```
make -C devops temp-off
```

只會指回健康檢查正常的 VM。

只有待命的 VM 恢復時，它的 backend 是停止的，`temp-off` 會說兩台都沒有恢復。先在切換頁強制切換到那台，等 backend 顯示「執行中」後再執行 `temp-off`。

之後可以執行 `make -C devops db-prod-down` 停止本機的網站。

修改腳本後執行 `make -C devops temp-test`。
