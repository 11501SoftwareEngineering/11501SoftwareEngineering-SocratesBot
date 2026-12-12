# Admin And AI Settings

正面 journey，涵蓋管理員建立老師、老師的 AI 設定與用量，以及管理員的重設、改名與刪除。**不呼叫模型**，沒有 LLM 也能完整執行。

需要 `dev-admin` 列在後端的 `SUPER_ADMIN_ACCOUNTS` 中（`make -C backend seed` 會寫入 `config.yaml`）。角色為 TEACHER 的帳號不等於管理員。

| Case | 檔案 | 驗證內容 |
| --- | --- | --- |
| Teacher Account And AI Settings | `01-admin-and-settings.http` | 管理員列出老師；建立老師回一次性密碼，重複帳號（400）與 `ADMIN` 角色（422）被拒；老師第一次登入後改密碼，再以新密碼登入；AI 設定與用量（四個階段都會列出）；未知的預設模型（422），目錄內的模型（200）並可讀回；學生與老師被拒於管理員端點與 AI 設定的讀取（403）；管理員重設密碼後舊密碼登入失敗（401），重設後的密碼可登入；管理員的 AI 使用狀況（每位老師一列）與分頁的事件列表可讀取，起訖日期倒置回 422；讀取帳號詳情、改名、刪除（204），之後查無此帳號（404） |

## 執行

在本資料夾把 `.env.example` 複製成 `.env`，填入老師與管理員的帳密。

```sh
httpyac send scenarios/user-journey/admin-and-ai-settings/01-admin-and-settings.http --name teacherGoneAfterDelete
```
