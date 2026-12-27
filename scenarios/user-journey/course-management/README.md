# Course Management

正面 journey，涵蓋課程的更新、各角色在課程列表與題目列表看到的欄位、局外人的 404，以及課程刪除的冪等。**不呼叫模型**，沒有 LLM 也能完整執行。

| Case | 檔案 | 驗證內容 |
| --- | --- | --- |
| Course Rename And Views | `01-course-management.http` | 老師建課，列表顯示 `my_role` 為 teacher 與學生人數；更新名稱與描述，邀請碼不變；空名稱回 422；學生加入，助教被指派為 `view_members`；助教在列表看到 `my_permissions` 與學生人數，學生看不到人數與權限；沒有題目的課程，題目列表對各角色都是空陣列，老師與助教的列表帶身分與邀請碼；局外人讀取題目列表回 404；刪除不存在的課程回 204（冪等）；學生刪除課程回 403；老師刪除後查無此課程（404） |

## 執行

在本資料夾把 `.env.example` 複製成 `.env`，填入老師帳密（見 [docs/測試資料.md](../../../docs/測試資料.md)）。

```sh
httpyac send scenarios/user-journey/course-management/01-course-management.http --name courseGoneAfterDelete
```
