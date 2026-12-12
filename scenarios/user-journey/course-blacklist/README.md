# Course Blacklist

正面 journey，涵蓋課程黑名單。**不呼叫模型**，沒有 LLM 也能完整執行。

| Case | 檔案 | 驗證內容 |
| --- | --- | --- |
| Blacklist Lifecycle | `01-blacklist.http` | 封鎖從未加入的使用者回 404；封鎖助教回 400；封鎖學生回 204，學生因此離開課程；老師可以讀取黑名單，學生與助教讀取回 403；黑名單中的學生以邀請碼加入回 400，指派為助教也回 400；解除黑名單後學生可以再次加入（200）；最後刪除課程 |

## 執行

在本資料夾把 `.env.example` 複製成 `.env`，填入老師帳密（見 [docs/測試資料.md](../../../docs/測試資料.md)）。

```sh
httpyac send scenarios/user-journey/course-blacklist/01-blacklist.http --name deleteCourseAfterBlacklist
```
