# Negative Lifecycle

負面 journey，涵蓋帳號、課程、課程管理矩陣，以及在呼叫模型之前就被拒絕的題目請求。**不呼叫模型**，沒有 LLM 也能完整執行。

| Case | 檔案 | 驗證內容 |
| --- | --- | --- |
| Account Negatives | `01-account-negative.http` | 重複註冊、欄位缺漏、密碼過短；剛註冊的帳號錯誤密碼登入一次（401）後以正確密碼登入（200）；未帶憑證或帶無效 token 存取需登入的端點（401，並帶 `WWW-Authenticate: Bearer`）；改密碼時原密碼錯誤（400）、新密碼過短（422）、新舊密碼相同（400）；偏好語言無效（400）與缺欄位（422）；登出缺少 `X-CSRF-Token` 回 403，帶相符的 token 回 200；登出後 refresh 憑證失效（401），但登出前發出的 access token 仍回 200（P6，現行行為）；最後以原密碼登入，確認被拒的變更沒有生效 |
| Course Negatives | `02-course-negative.http` | 學生建課（403）、缺名稱建課（422）；邀請碼格式無效（422）、查無此邀請碼（404）、老師以學生身分加入（403）、學生重複加入（400）；指派助教時帳號不存在（404）、指派老師帳號（400）、未知權限（422）、`check` 非布林（422）、重複指派（400）；助教加入自己的課程（400）、助教讀取學生名單（200，成員名單對所有成員開放）、助教修改自己的權限（403）、助教退出（403）、老師退出自己的課程（403）；學生退出後、被移除後都可以用邀請碼重新加入（200）；黑名單中的學生不能加入（400）；局外人讀取課程（404）與成員名單（404） |
| Course Management Matrix | `03-course-management-matrix.http` | 老師專屬的 6 個課程管理端點（R11 矩陣），各以學生、助教、局外人嘗試，每一格都回 403；助教與局外人也以自己的使用者 ID 嘗試更新與撤銷，仍回 403。成員名單對所有成員開放：學生與助教回 200，局外人回 404；之後課程名稱、助教與學生都與設定時相同；老師對不存在的課程更新回 404 |
| Topics Before The Model | `04-topic-before-model.http` | 學生建題（403）、只具 `view_members` 的助教建題（403）；描述少於 20 字（422）、空白（422）、全為重複字元（422）、鍵盤序列（422）、只有數字（422）；`age_band` 與 `max_turns` 不合規（422）；未知 `model_id`（422，`Invalid model id`）；模型目錄：學生 403，老師與助教 200；不存在的課程（404）；不存在的題目，讀取設定、儲存、發布、背景說明、建立 Session 皆回 404；刪除不存在的題目回 204（P3） |

這些斷言都依 `docs/API功能規格.md`。學生退出或被移除後可以重新加入，黑名單中的學生不能加入（見加入、退出、移除與黑名單段落）。仍待 PM 決定的是：登出後 access token 是否立即失效（P6）、密碼的新舊相同與撤銷規則（P4）、刪除題目的冪等（P3），以及建題回應的 `warnings`（P12）。斷言旁註有對應的編號。

## 執行

在本資料夾把 `.env.example` 複製成 `.env`，填入老師帳密（見 [docs/測試資料.md](../../../docs/測試資料.md)）。

每個檔案是一條以 `# @ref` 串起的鏈，`--name` 指定的是該檔最後一個請求，所以每個 case 的指令都會跑完整個檔案：

```sh
httpyac send scenarios/user-journey/negative-lifecycle/01-account-negative.http --name confirmPasswordUnchanged
httpyac send scenarios/user-journey/negative-lifecycle/02-course-negative.http --name deleteCourseAfterNegatives
httpyac send scenarios/user-journey/negative-lifecycle/03-course-management-matrix.http --name deleteMatrixCourse
httpyac send scenarios/user-journey/negative-lifecycle/04-topic-before-model.http --name deleteCourseAfterTopicNegatives
```

每次執行都註冊新帳號、建立新課程，重跑不會因為帳號或課程名稱重複而失敗；每個 case 最後都會刪除自己建的課程。
