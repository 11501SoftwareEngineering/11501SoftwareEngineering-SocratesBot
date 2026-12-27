# 主機切換

`https://squicrates.ntnu.cc` 由兩台 VM 其中一台提供服務。使用中的 VM 每分鐘把資料庫備份傳給待命的 VM（見 `devops/prod/README.md`）。

| 目錄 | 內容 |
| --- | --- |
| `proxy/` | `squicrates-edge-proxy`：依變數 `ACTIVE_VM` 把流量送到 `OLD_VM` 或 `NEW_VM`。其他值都回維護中 |

## 開發

```
pnpm install
pnpm test
pnpm typecheck
```

每個檔案不超過 200 行。

## 部署 proxy

部署會覆寫 `ACTIVE_VM`。先到 Cloudflare dashboard 或切換頁確認目前的值，再帶入：

```
cd proxy
ACTIVE_VM=<目前的值> pnpm exec cf build
pnpm exec cf deploy --prebuilt
```

沒有帶入時建置會失敗，避免把流量切回舊的 VM。

Route 不在設定檔裡，由 `tsou.me` 的擁有者設定一次：`squicrates.tsou.me/*`，額度用完時設為 fail closed。`squicrates.ntnu.cc` 目前是 proxied，Route 寫 `squicrates.ntnu.cc/*` 不會觸發 Worker。
