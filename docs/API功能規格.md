# API 功能規格

> 本文件依 PR #272（實作 cf2c335，含相依 PR）校準，尚不代表 main 或後端已部署。預覽、main 文件及 OpenAPI 產生方式見 [契約版本說明](AI_BACKEND_CONTRACT.md)。


version: 0.2

## 全域規範

- Base URL: `/api/v1`
- 認證機制: Bearer Token (JWT), Request Header: `Authorization: Bearer <access_token>`；登入時 access token 由回應的 `Authorization` 標頭提供
- Cookie: 登入同時設定 `refresh_token`（HttpOnly）與 `csrf_token` 兩個 cookie
- 自動續期: `GET` 與 `HEAD` 請求在 Bearer 缺少或失效時，若帶有效的 `refresh_token` cookie，系統自動續期：請求照常處理，回應附新的 `Authorization` 標頭並輪替兩個 cookie。若 Bearer 屬於另一個使用者（例如同一瀏覽器已換帳號登入），不續期，回 401。其他方法不續期，Bearer 缺少或失效直接回 401
- 管理員: 設定檔超級管理員只能使用 `/admin/*`、`/auth/*`、`/users/me` 與 `/users/me/preferences`；呼叫學生、老師的 API（課程、主題、對話、報告、總結、`/users/me/ai/*`）一律回 403
- CSRF: 登出需帶與 `csrf_token` cookie 相同值的 `X-CSRF-Token` 標頭，否則回 403

---

## 使用者身份

### 使用者註冊
- 功能說明: 新使用者建立帳號（全域角色為 USER）
- 呼叫方式: POST /auth/register
- 授權: 不需登入
- 輸入資料: `account_id`, `name`, `password`
- 成功回應: `account_id`, `name`, `role`, `message`
- 錯誤:
    - 欄位未填寫或格式不符 (422)
    - 帳號已存在或為保留帳號名稱 (400)

### 使用者登入
- 功能說明: 帳號密碼驗證並取得登入憑證
- 呼叫方式: POST /auth/login
- 授權: 不需登入
- 輸入資料: `account_id`, `password`
- 成功回應: 回應標頭 `Authorization` 帶 access token
    body: `account_id`, `name`, `role`（陣列，只有一個身份："USER"、"TEACHER" 或 "SUPERADMIN"；設定檔超級管理員只回 "SUPERADMIN"）, `preferred_language`, `must_change_password`
- 錯誤:
    - 帳號或密碼未輸入 (422)
    - 帳號或密碼錯誤 (401)
    - 帳號已停用 (403)

### 使用者登出
- 功能說明: 登出並清除登入狀態；該帳號所有裝置的 access token 與 refresh token 立即失效
- 呼叫方式: POST /auth/logout
- 授權: 已登入（以 refresh cookie 辨識，不需 Bearer）
- 輸入資料: 無；需帶 `X-CSRF-Token` 標頭（見全域規範）
- 成功回應: `ok`（true）
- 錯誤:
    - 缺少或不符的 CSRF token (403)

### 取得當前使用者資訊
- 功能說明: 重新確認目前帳號（頁面重整、Header 顯示及首頁導向）
- 呼叫方式: GET /users/me
- 授權: 已登入
- 輸入資料: 無
- 成功回應: `account_id`, `name`, `role`, `preferred_language`, `must_change_password`

### 修改密碼
- 功能說明: 使用者修改密碼；其他裝置立即登出，目前這台換發新的登入憑證
- 呼叫方式: PUT /auth/password
- 授權: 已登入
- 輸入資料: `old_password`, `new_password`
- 成功回應: 回應標頭 `Authorization` 帶新的 access token（舊的已失效）
    body: `message`
- 錯誤:
    - 新密碼格式不符 (422)
    - 原密碼輸入錯誤 (400)

### 更新使用者偏好
- 功能說明: 更新使用者介面偏好語言
- 呼叫方式: PATCH /users/me/preferences
- 授權: 已登入
- 輸入資料: `preferred_language`（僅接受 `zh-TW` / `en` / `es`）
- 成功回應: `preferred_language`, `message`
- 錯誤:
    - 未登入或憑證過期 (401)
    - 語言代碼無效 (400)
    - 欄位缺漏或格式不符 (422)

---

## 課程 Course

### 取得我的課程列表
- 功能說明: 取得使用者擔任老師、助教或學生的所有課程，不依身分拆成不同列表
- 呼叫方式: GET /courses
- 授權: 已登入
- 輸入資料: 無
- 成功回應: 課程清單 [`course_id`, `name`, `description`, `teacher_name`, `topic_count`, `my_role`(`teacher` / `ta` / `student`),`my_permissions`(本人在此課程的助教權限陣列，見「課程名單」的權限表；僅助教有值，其餘 role 為空陣列), `invite_code`, `student_count`(僅 `teacher`、具 `view_members` 的 TA)]

### 取得課程資訊
- 功能說明: 進入課程頁面時取得課程基本資訊及本人在此課程的身分
- 呼叫方式: GET /courses/{courseId}
- 授權: 老師、助教、學生
- 輸入資料: 無
- 成功回應: `course_id`, `name`, `description`, `teacher_name`, `my_role`, `my_permissions`, `invite_code`, `ai_key_configured`(課程建立者是否已設定 API key；學生為 null)
- 錯誤:
    - 非課程成員或查無此課程 (404)

### 建立課程
- 功能說明: 老師建立新課程，系統自動產生課程邀請碼
- 呼叫方式: POST /courses
- 授權: 全域角色為 TEACHER
- 輸入資料: `name`（必填）, `description`（選填）
- 成功回應: `course_id`, `name`, `description`, `invite_code`, `my_role`, `message`
- 錯誤:
    - 課程名稱未填寫 (422)
    - 非老師身分 (403)

### 更新課程
- 功能說明: 老師修改課程名稱及描述
- 呼叫方式: PUT /courses/{courseId}
- 授權: 老師
- 輸入資料: `name`, `description`
- 成功回應: `course_id`, `name`, `description`, `invite_code`, `message`
- 錯誤:
    - 課程名稱未填寫 (422)
    - 非該課程老師 (403)
    - 查無此課程 (404)

### 刪除課程
- 功能說明: 老師刪除整門課程，交易式連帶刪除題目、成員、對話、報告與摘要，不可回復
- 呼叫方式: DELETE /courses/{courseId}
- 授權: 老師
- 輸入資料: 無
- 成功回應: HTTP 204；課程已不存在時同樣 204（冪等）
- 錯誤:
    - 非該課程老師 (403)

### 透過邀請碼加入課程
- 功能說明: 使用者輸入老師提供的課程邀請碼，以學生身分加入課程。曾離開或被移除、且未被加入黑名單者可再次加入，沿用原成員紀錄，先前在本課程的對話仍可存取；黑名單中者無法加入（需老師先解除黑名單）
- 呼叫方式: POST /courses/join
- 授權: 全域角色為 USER（老師帳號不可加入）
- 輸入資料: `invite_code`
- 成功回應: `course_id`, `name`, `invite_code`, `my_role`, `message`
- 錯誤:
    - 邀請碼格式無效 (422)
    - 非學生帳號 (403)
    - 查無此邀請碼對應的課程 (404)
    - 已經是該課程學生 (400)
    - 已是該課程的老師或助教 (400)
    - 已被加入本課程黑名單 (400)

### 學生退出課程
- 功能說明: 學生撤銷本人在該課程的存取，不刪除整門課程；之後仍可以邀請碼重新加入（除非已被加入黑名單）
- 呼叫方式: DELETE /courses/{courseId}/member
- 授權: 學生
- 輸入資料: 無
- 成功回應: HTTP 204；已不在課程中時同樣 204
- 錯誤:
    - 老師或助教不可透過此 API 退出 (403)

---

## 課程名單
助教權限有四項，如下表說明。指派助教時可省略 `permissions`，省略即給予全部四項；其他 API 照常回傳 `permissions` / `my_permissions`，前端不需要時可忽略

| permission | 允許做的事 |
| --- | --- |
| `edit_topics` | 可建立題目、修改 `setup` 階段題目的設定（AI 產生、修訂、儲存） |
| `view_reports` | 檢視學生個人報告、觀點 tag，以及摘要分組與報告中的學生姓名 |
| `edit_summary` | 在 `summary` 階段重新產生及修訂摘要草稿；不能審閱、發布或撤回 |
| `view_members` | 在課程列表看到學生人數（`student_count`）；不能移除學生或管理助教。課程成員名單 API 已對所有成員開放，不需此權限 |

> 注意：目前全班摘要與報告的端點（`/reports`、`/summary` 系列、`/summary/discuss`、重試報告）都只允許全域老師且為課程 instructor，助教即使有 `view_reports` 或 `edit_summary` 也不能呼叫，前端對助教顯示說明、不發出這些請求。上表的 `view_reports`、`edit_summary` 是保留給日後開放助教時使用；開放前需同時調整後端的路由與服務層檢查，並更新各端點的權限說明。

### 取得課程成員名單
- 功能說明: 取得課程的老師、助教及學生名單，可用 `role` 參數篩選
- 呼叫方式: GET /courses/{courseId}/members?role={role}
- 授權: 課程任一成員（老師、助教、學生）；助教不需任何權限
- 輸入資料: `role`（query 參數，選填）
    - `teacher`: 只回傳老師
    - `ta`: 只回傳助教
    - `student`: 只回傳學生
    - 未帶: 老師、助教與學生一起回傳
- 成功回應: 成員清單[`user_id`, `account_id`, `name`, `role`(`teacher` / `ta` / `student`), `joined_at`(老師為 null), `permissions`]
    - 排序: 老師、助教、學生，同組內依 `account_id` 升冪
    - `permissions`: 呼叫者為老師時，助教列填入其權限；呼叫者為助教或學生時，所有列一律為空陣列；老師列與學生列一律為空陣列
- 錯誤:
    - `role` 值無效 (422)
    - 非課程成員，或查無此課程 (404)

### 移除學生
- 功能說明: 老師將學生從課程中移除，撤銷其課程資格；歷史資料保留政策依待決事項。被移除者之後仍可以邀請碼重新加入（除非已被加入黑名單）
- 呼叫方式: DELETE /courses/{courseId}/students/{userId}
- 授權: 老師
- 輸入資料: 無
- 成功回應: HTTP 204；學生已不在課程中時同樣 204
- 錯誤:
    - 非該課程老師 (403)
    - 查無此課程 (404)

### 指派助教
- 功能說明: 老師輸入學生帳號（全域角色為 USER），指派為本課程助教並給予權限（未指定時給予全部四項）；老師帳號與管理員不可擔任助教。原為本課程學生者改任助教時保留歷史對話，並從學生統計排除；不在本課程者直接以助教身分加入課程。確認彈窗先以 `check: true` 呼叫，只做檢查並取得姓名、不寫入，讓錯誤在按下「新增」前就能顯示；確認後再以 `check: false`（或不帶）正式指派
- 呼叫方式: POST /courses/{courseId}/tas
- 授權: 老師
- 輸入資料: `account_id`, `permissions`（選填，僅接受 edit_topics, view_reports, edit_summary, view_members；省略時給予全部四項）, `check`（選填，只接受 `true` / `false`，預設 `false`）
- 成功回應: `user_id`, `account_id`, `name`, `permissions`, `message`（`check: true` 時為 `TA can be assigned`，正式指派為 `TA assigned`）
- 錯誤:
    - 帳號未填寫、含未知權限，或 `check` 不是 `true` / `false` (422)
    - 非該課程老師 (403)
    - 查無此帳號 (404)
    - 指派對象已是本課程助教，或帳號不是學生帳號（全域角色為 TEACHER，或為管理員），或同時有其他請求變更了該帳號的課程身分 (400)
    - 指派對象在本課程黑名單中（需先解除黑名單）(400)

### 更新助教權限
- 功能說明: 老師逐項更新助教權限；儲存後下一次 API 請求立即依新權限檢查。助教已不分權限，前端不使用此 API，暫時保留
- 呼叫方式: PUT /courses/{courseId}/tas/{userId}
- 授權: 老師
- 輸入資料: `permissions`
- 成功回應: `user_id`, `permissions`, `message`
- 錯誤:
    - 含未知權限 (422)
    - 非該課程老師，或助教嘗試修改自己的權限 (403)
    - 查無此助教 (404)

### 撤銷助教
- 功能說明: 老師撤銷助教，並直接將其移出課程；助教權限與其在本課程的歷史對話一併刪除，與移除學生相同。
- 呼叫方式: DELETE /courses/{courseId}/tas/{userId}
- 授權: 老師
- 輸入資料: 無
- 成功回應: HTTP 204
- 錯誤:
    - 非該課程老師 (403)
    - 查無此助教 (404)

### 查詢黑名單
- 功能說明: 老師查詢自己所授課程中的黑名單學生，依封鎖時間由新到舊排列；帶 `course_id` 時只列出該課程
- 呼叫方式: GET /courses/blacklist?course_id={courseId}
- 授權: 全域角色為 TEACHER；帶 `course_id` 時須為該課程老師
- 輸入資料: `course_id`（query 參數，選填）
    - 帶入: 只回傳該課程的黑名單
    - 未帶: 回傳老師所有課程的黑名單
- 成功回應: 黑名單清單[`course_id`, `course_name`, `user_id`, `account_id`, `name`, `blocked_at`, `blocked_by`(執行封鎖的老師 id；該帳號刪除後為 null)]
- 錯誤:
    - `course_id` 格式無效 (422)
    - 非老師帳號 (403)
    - 查無此課程，或非 `course_id` 課程的老師 (404)

### 加入黑名單
- 功能說明: 老師將學生加入本課程黑名單。學生仍在課程中時同時移出課程；已離開或被移除者只記錄黑名單。黑名單中的學生無法以邀請碼加入，也不能被指派為助教。已在黑名單中時冪等，保留原封鎖時間與操作老師
- 呼叫方式: POST /courses/{courseId}/blacklist
- 授權: 老師
- 輸入資料: `user_id`（學生的使用者 id）
- 成功回應: HTTP 204
- 錯誤:
    - `user_id` 格式無效 (422)
    - 非該課程老師 (403)
    - 查無此課程 (404)
    - 查無此學生（該使用者從未加入本課程）(404)
    - 封鎖對象為本課程助教 (400)

### 解除黑名單
- 功能說明: 老師解除學生的黑名單。解除後學生可再以邀請碼加入，或被指派為助教；解除本身不會讓學生回到課程
- 呼叫方式: DELETE /courses/{courseId}/blacklist/{userId}
- 授權: 老師
- 輸入資料: 無
- 成功回應: HTTP 204；不在黑名單中時同樣 204（冪等）
- 錯誤:
    - 非該課程老師 (403)
    - 查無此課程 (404)

---

## 題目 TOPIC

### 題目八欄設定

| 欄位 | 欄位代碼 | 規則 |
| --- | --- | --- |
| 學習者年齡層 | `age_band` | 只接受 `13-15`、`16-18`、`university_plus` |
| 對話回合上限 | `max_turns` | 只接受整數 5、10、15 |
| 主題 | `topic` | 不得空白 |
| 核心探究問題 | `core_question` | 不得空白 |
| 探究重點 | `inquiry_focus` | 不得預先指定學生必須接受的結論 |
| 必要背景資訊 | `background_info` | 不把未查證資訊寫成事實 |
| 排除事項 | `exclusions` | 無限制時填「未指定」 |
| 開場訊息 | `opening_message` | AI 產生，可在設定階段單獨重產；可為空（AI 失敗時題目仍可建立與儲存） |

### 題目階段 `topic_status`

題目只有一個狀態欄位 `topic_status`，三個階段單向前進、不可退回；題目可在任何階段刪除。

| `topic_status` | 階段 | 進入方式 | 規則 |
| --- | --- | --- | --- |
| `setup` | 題目設定 | 建立題目 | 設定 API 可用；學生看不到此題目 |
| `conversation` | 學生對話 | 老師發布題目 | 鎖定八欄、內容語言與模型；學生可建立／繼續 Session |
| `summary` | 觀點摘要 | 老師第一次產生摘要草稿 | 學生不能再建立 Session 或送出訊息；未完成的 Session 保留但不計入完成數；摘要內的細分狀態見 `summary_status` |

- 「設定權限」指：老師、助教需 `edit_topics` 權限

### 取得可用模型清單
- 功能說明: 取得供應商目錄中的可用模型及單價
- 呼叫方式: GET /inquiry-models
- 授權: 全域角色為 TEACHER，或任一課程的助教
- 輸入資料: 無
- 成功回應: 模型清單[`model_id`, `name`, `description`, `provider_id`, `input_price_usd`, `output_price_usd`（每百萬 token）]

### 取得課程題目列表
- 功能說明: 課程頁面取得題目列表；同一端點依身分過濾資料範圍
- 呼叫方式: GET /courses/{courseId}/topics
- 授權: 老師、助教、學生
- 輸入資料: 無
- 成功回應: `course_id`, `name`, `invite_code`, `my_role`, `my_permissions`, `topics`[`topic_id`, `title`, `description`, `topic_status`（內容見上方表格）, `age_band`, `max_turns`, 依身分另含下列欄位]
    - 學生: 只列 `conversation`、`summary` 階段的題目；另含 `session_status`（此列表為 `IN_PROGRESS` / `COMPLETED`，未進入時為 null；不同於 Session API 的小寫 outcome）, `session_id`
    - 老師與助教: `answered_count`, `student_count`
- 錯誤:
    - 非課程成員或查無此課程 (404)

### 建立題目
- 功能說明: 「新增活動」頁送出後，後端以選定模型將課程描述交由 AI 產生八欄設定並建立題目，將 `topic_status` 設為 `setup`
- 呼叫方式: POST /courses/{courseId}/topics
- 授權: 老師、助教需 `edit_topics`
- 輸入資料: `age_band`, `max_turns`, `course_description`（去除前後空白後 20 至 6000 字元，品質規則見下方）, `model_id`（選填；省略時使用課程老師的預設模型，指定時須為建議清單內的模型，或課程建立者的預設模型）, `content_language`（選填；省略時使用預設語言）
- 成功回應: 同「取得題目設定」
- 錯誤:
    - 欄位未填寫或不符規則、模型代號無效 (422)
    - 課程描述未通過品質檢查 (422)，見下方
    - 無權限 (403)
    - 查無此課程 (404)
    - 課程建立者沒有設定 API key，`Teacher API key is not configured` (409)
    - AI 服務失敗 (502／503)
- 課程描述品質檢查：於呼叫模型之前執行。任一條件成立即回 422，且不呼叫模型；`detail` 會說明原因。下列第 2 至 5 項的判定，先將文字轉為小寫、全形轉半形，並去除空白、標點與符號。
    - 去除前後空白後少於 20 字元，字元數含中間的空白（超過 6000 字元另回 422）
    - 沒有任何字母，例如只有數字
    - 整段文字由 1 至 10 個字元的同一片段連續重複 4 次以上，例如 `aaaa`、`abcabcabcabc`
    - 整段文字完全由鍵盤相鄰字串組成，例如 `qwerty`、`asdf`、`zxcv`、`qazwsx`、`wasd`
    - 字母至少 12 個，只使用 3 種以內的字母，且其中一種佔全部字母的 70% 以上

### 刪除題目
- 功能說明: 老師刪除題目，連帶刪除對話、報告與摘要，沒有封存
- 呼叫方式: DELETE /topics/{topicId}
- 授權: 老師
- 輸入資料: 無
- 成功回應: HTTP 204
- 錯誤:
    - 非該課程老師 (403)
    - 查無此題目 (404)

---

## 題目設定階段

目前候選版本的實際 API、SSE、錯誤碼與時序圖見 [AI backend contract](AI_BACKEND_CONTRACT.md)。以下標註「尚未實作」的欄位或權限不是可用功能；後續修正不得只修改文件來掩蓋程式缺口。

### 取得題目設定
- 功能說明: 開啟題目設定頁（`setup` 階段可編輯，之後唯讀），null 值的欄位會省略（包含 setup 內的欄位），前端須接受缺少可選 key
- 呼叫方式: GET /topics/{topicId}/setup
- 授權: 設定權限（老師，或具 `edit_topics` 的助教）
- 輸入資料: 無
- 成功回應: `topic_id`, `course_id`, `topic_status`, `model_id`, `content_language`, `setup`{八欄設定物件，欄位見上表}
- 錯誤:
    - 無權限 (403)
    - 查無此題目 (404)

### AI 產生題目設定建議
- 呼叫方式: POST /topics/{topicId}/setup/generate
- 授權: 設定權限（老師，或具 `edit_topics` 的助教）
- 輸入資料: `age_band`, `max_turns`, `content_language`, `course_description`, `model_id`
- 成功回應: `topic_id`, `course_id`, `topic_status`, `model_id`, `content_language`, `setup`，以及 `assessments`, `clarification_questions`, `suggestions`, `warnings`
- 僅回傳建議，不儲存設定、語言或模型；採用建議時，PUT setup 或 POST publish 須明確傳入 model_id／content_language；省略時保留原值
- 錯誤: 非 setup (400)、未授權 (401／403)、題目不存在 (404)、輸入或模型不允許／語意需修訂 (422)、模型失敗 (502／503)、模型逾時 (504)
- `422.detail` 可能是請求驗證陣列，也可能是模型建議修訂的字串

### AI 依回饋修訂題目設定
- 功能說明: 「確認活動設定」頁的「重新產生」按鈕按下後呼叫，依老師回饋重新產生八欄設定及回饋；只回傳建議，不自動儲存
- 呼叫方式: POST /topics/{topicId}/setup/refine
- 授權: 設定權限（老師，或具 `edit_topics` 的助教）
- 輸入資料: `setup`, `feedback`
- 成功回應: 同「取得題目設定」
- 錯誤:
    - 欄位不符規則，或模型要求修訂描述 (422)
    - 無權限 (403)
    - 查無此題目 (404)
    - 題目已不在設定階段 (400)
    - AI 服務失敗 (502／503)
    - 模型逾時 (504)

### AI 重新產生開場訊息
- 功能說明: 「確認活動設定」頁開場訊息欄的「重新產生」按鈕按下後呼叫，依目前設定（含手動修改）重新產生並儲存 `opening_message` 與 revision；不一併儲存其他畫面欄位
- 呼叫方式: POST /topics/{topicId}/setup/opening-message
- 授權: 設定權限（老師，或具 `edit_topics` 的助教）
- 輸入資料: `setup`
- 成功回應: `opening_message`
- 錯誤:
    - 欄位不符規則 (422)
    - 無權限 (403)
    - 查無此題目 (404)
    - 題目已不在設定階段 (400)
    - AI 服務失敗 (502／503)
    - 模型逾時 (504)
    - 生成期間設定被其他請求修改 (409)

### 儲存題目設定
- 功能說明: 「確認活動設定」頁的「儲存草稿」按鈕按下後呼叫，儲存 `setup` 階段的八欄設定
- 呼叫方式: PUT /topics/{topicId}/setup
- 授權: 設定權限（老師，或具 `edit_topics` 的助教）
- 輸入資料: `setup`
- 成功回應:「取得題目設定」的回應, `message`
- 錯誤:
    - 欄位不符規則 (422)
    - 無權限 (403)
    - 查無此題目 (404)
    - 題目已不在設定階段 (400)

### 發布題目
- 功能說明: 先把畫面上的八欄存下來，設定完整才在同一筆交易把題目從 `setup` 轉為 `conversation`，固定八欄、內容語言與模型，開放學生對話；發布前前端須顯示確認。不完整的內容不會留下
- 呼叫方式: POST /topics/{topicId}/publish
- 授權: 老師
- 輸入資料: `setup`（八欄），選填 `model_id`、`content_language`；省略保留原值，null／空白不合法。模型須為建議清單內的模型、課程建立者的預設模型，或該題目目前的模型。
- 成功回應:「取得題目設定」的回應, `message`
- 錯誤:
    - 欄位不符規則，或設定未完整 (422)
    - 非該課程老師 (403)
    - 查無此題目 (404)
    - 課程建立者沒有設定 API key，`Teacher API key is not configured` (409)
    - 題目已不在設定階段 (400)

---

## 題目對話階段

### 取得題目背景說明
- 功能說明: 對話側欄顯示探究背景
- 呼叫方式: GET /topics/{topicId}/explanation
- 授權: 老師、助教、學生（學生限 `conversation`、`summary` 階段）
- 輸入資料: 無
- 成功回應: `topic_id`, `title`, `background`, `key_terms`
- 錯誤:
    - 非課程成員或查無此題目 (404)

### 建立對話 Session
- 功能說明: 首次進入時建立本人 Session；已有 Session 時回傳同一筆及其目前 outcome，不會重開已結束的對話。發布後鎖定題目設定，不代表此 API 另存完整設定快照
- 呼叫方式: POST /topics/{topicId}/sessions
- 授權: 學生
- 輸入資料: 無
- 成功回應: `session_id`, `topic_id`, `session_status`（`open` / `completed` / `ended` / `abandoned` / `closed_by_summary`）
- 錯誤:
    - 非課程學生，包含老師與助教 (403)；曾以學生身分有過對話的助教也不可進入
    - 查無此題目，或題目仍在 `setup` (404)
    - 題目已進入 `summary`，且本人還沒有 Session (400)
    - 摘要工作仍有有效 pending/processing lease，暫停建立新 Session (409)

### 取得對話紀錄
- 功能說明: 取得本人 Session 的正式訊息歷史與進度，也用於斷線後校準
- 呼叫方式: GET /sessions/{sessionId}/messages
- 授權: 本人
- 輸入資料: query `original`（選填，預設 `false`）。開場訊息預設翻成學生偏好的語言；`original=true` 時不翻譯、直接回老師原文，不呼叫模型，供翻譯失敗時「載入原文」使用
- 成功回應: `messages`[`message_id`, `sender`（`ai` / `student`）, `content`, `created_at`], `session_status`, `max_turns`, `completed_turns`, `goal_reached`, `awaiting_end_consent`, `current_progress`, `report_eligible`, `ending_reason`, `can_finish_early`
- 錯誤:
    - 查無此對話、非本人，或已不是該課程的學生 (404)
    - 開場翻譯失敗 (502)；翻譯暫時無法使用：模型忙碌、等待共用譯文逾時或 Redis 無法使用 (503)。前端顯示「再試一次翻譯」與「載入原文」

### 發送回答並串流接收 AI 回覆 (SSE)
- 功能說明: 學生送出回答，以 `text/event-stream` 接收 AI 回覆。同一筆重試沿用相同 `request_id` 與 content。已提交的回覆會重播，不再呼叫模型或新增回合；失敗／跨 worker 的請求不保證 provider 只計費一次
- 呼叫方式: POST /sessions/{sessionId}/messages/stream
- 授權: 本人
- 輸入資料: `content`（最多 6000 字元，不可空白）, `request_id`
- 成功回應: 串流事件（回覆邊生成邊送出）
    - `progress` 事件（零到多個，在文字之前）: 等待期間的進度，data 為 `{"stage": "understanding" | "analyzing" | "planning"}`，依序是「理解回答」→「分析」→「想下一個問題」。只用來顯示等待狀態，不影響回覆內容；缺少某個階段（例如離題或要求補理由時沒有 analyzing）是正常的，前端忽略不認得的 stage
    - 未命名事件（標準事件類型 `message`）: 回覆的下一段文字。每個事件的多個 data 行以 LF 接合，再把所有事件依序接起來就是整段回覆；一個事件不等於一個網路 chunk，也不保證一個字一個事件。判斷有效性與進度分析的模型呼叫先完成，產生回覆文字的那次呼叫才邊生成邊送
    - `done` 事件（最後一個）: 回覆已驗證並存好。`message_id`, `completed_turns`, `is_completed`, `awaiting_end_consent`, `session_status`, `goal_reached`, `report_eligible`, `ending_reason`, `can_finish_early`
    - `error` 事件（最後一個）: 串流開始後才失敗（可能還沒送出任何文字），例如模型呼叫失敗、輸出驗證失敗、超過上下文預算、生成期間狀態已變更。data 為 `{"status": 409, "detail": "Dialogue changed while replying"}`，status/detail 與原本的 JSON 錯誤相同。這一回合沒有存：前端丟掉這則回覆，重新讀取歷史訊息，用同一個 `request_id` 重送
    - 回覆離題時是固定的說明文字，整段放在一個事件
    - 學生中途斷線時，後端仍會把這一回合產生完並存好；之後用同一個 `request_id` 重送會重播已存的回覆
- 錯誤:
    - 訊息內容為空或超過上限 (422)
    - 查無此對話、非本人，或已不是該課程的學生 (404)
    - 對話已完成、已達回合上限，或題目已進入 `summary` (400)
    - 同一 Session 有其他請求進行中，或生成期間狀態已變更 (409)
    - 超過上下文預算 (413)
    - AI 服務失敗 (502／503)
    - 不需要呼叫模型的檢查（404、400、409 忙碌中、422、課程建立者沒有設定 key 的 409、課程 key 無法讀取的 503）仍是 JSON HTTP 回應，先檢查 status/content-type；串流一開始（HTTP 200）之後，包含 413、502、503 模型錯誤與 409 狀態已變更，都改成 `error` 事件，status/detail 與 JSON 錯誤相同

### 結束或繼續對話
- 功能說明: 達成探究目標時學生同意結束或選擇繼續；或退出探究（outcome 標記 `abandoned`，不列完成、不產生報告）
- 呼叫方式: POST /sessions/{sessionId}/end
- 授權: 本人
- 輸入資料: `action`（`complete` / `continue` / `abandon` / `finish`）
- 成功回應: `session_id`, `session_status`, `message`, `goal_reached`, `report_eligible`, `ending_reason`, `can_finish_early`
- 錯誤:
    - 動作值無效 (422)
    - 查無此對話、非本人，或已不是該課程的學生 (404)
    - 重複相同結束動作為200；已結束後要求不相容動作為409
    - 尚未達成探究目標就要求 `complete`，或其他回覆仍在進行中 (409)

`continue` 清除 consent 但保留已達成的 goal，不增加回合上限。`complete` 與 `finish` 結束交易時自動建立 pending 報告。`complete` 與 `finish` 都必須四項探究有有效證據，且本輪 coreAssessment 確認核心問題與相關挑戰已被學生實質回應、必要 gaps 為空（至少三次回答，response 證據晚於 examination），否則409；`complete` 另要求 goal_reached，`finish` 不要求 goal_reached。can_finish_early 僅在 open、四項證據有效且通過本輪核心檢核時為 true；歷史 goal 不繞過此檢查。最後允許的回合由後端自動設 outcome=ended、ending_reason=turn_limit，並排程報告，不需前端再呼叫 end。finish 的 reason=student_requested_stop。goal 保留原值；證據不足不阻擋報告。此為 Chunk06 分支契約，需審核、migration、部署後採用。

### 取得查詢紀錄（#309）
前端串接細節（範例 JSON、錯誤處理、重送規則、型別）見 [查詢小幫手API.md](./查詢小幫手API.md)。

- 功能說明: 學生聊天頁旁邊「查詢」視窗的紀錄。查詢和正式對話分開存放（`lookup_messages`），不算回合、不影響進度判斷，也不進入個人報告與班級摘要
- 呼叫方式: GET /sessions/{sessionId}/lookups
- 授權: 本人
- 輸入資料: 無
- 成功回應: `messages`[`message_id`, `sender`（`ai` / `student`）, `content`, `quote`（學生選取的對話文字，只有學生的問題會有）, `created_at`], `remaining`（還能問幾次）, `can_ask`（對話已結束或次數用完為 `false`）
- 錯誤:
    - 查無此對話、非本人，或已不是該課程的學生 (404)

### 查詢對話中的名詞或內容（#309）
- 功能說明: 學生對對話內容不理解時，詢問名詞、概念、背景或導師的問題在問什麼。AI 只負責解釋、幫助學生看懂，不替學生回答探究問題、不提供可照抄的理由，也不評論學生的回答。送給模型的是題目背景、最近的對話（太長時只保留後段）與這次的問題；之前的查詢紀錄不會送給模型，不包含探究焦點（`inquiry_focus`）。使用課程擁有者的 key，計入 dialogue 用量。同一筆重試沿用相同 `request_id`，已存的回答會直接回傳、不再呼叫模型
- 呼叫方式: POST /sessions/{sessionId}/lookups
- 授權: 本人；對話 outcome 為 `open` 且題目在 `conversation` 階段
- 輸入資料: `content`（最多 1000 字元，不可空白）, `quote`（選填，最多 500 字元：學生在對話中選取的文字）, `request_id`
- 成功回應: `question`、`answer`（欄位同查詢紀錄的 `messages` 元素）, `remaining`
- 錯誤:
    - 內容為空或超過上限 (422)
    - 查無此對話、非本人，或已不是該課程的學生 (404)
    - 對話已結束、題目不在 `conversation` 階段，或本次對話已達查詢上限 30 次 (400)
    - 同一 Session 有其他查詢進行中 (409)
    - AI 服務失敗 (502／503)

### 啟動本人個人報告
- 呼叫方式: POST /sessions/{sessionId}/report
- 授權: 本人；outcome 必須為 `completed` 或 `ended`
- 輸入資料: 無
- 成功回應: HTTP 200，`report_status`, `report`
- 無 attempt、最新失敗或 pending/processing lease 過期：新增 attempt 並排程。仍有效的 pending/processing 或 ready：直接沿用，不強制重新生成
- 錯誤: 未授權 (401／403)、查無此對話、非本人，或已不是該課程的學生 (404)、outcome 非 completed/ended (409)、UUID 驗證錯誤 (422)
- 啟動後以 GET 同一路徑輪詢；GET 本身不啟動生成

### 取得本人個人報告
- 功能說明: 對話完成後取得本人結構化報告；報告準備中時回傳處理狀態供前端輪詢
- 呼叫方式: GET /sessions/{sessionId}/report
- 授權: 本人
- 輸入資料: 無
- 成功回應: `report_status`（`pending` / `processing` / `ready` / `failed`）, `report`（最新可用的 ready 內容，沒有則 null；最新 attempt 失敗／處理中仍可能帶較早的 ready 內容）, `teacher_key_missing`（只有 `failed` 時才有；true 表示課程建立者目前沒有 API key，重試也不會成功）。`report` 包含
    - 目前識別及完成資訊: `report_id`, `version`（目前固定 1）, `session_id`, `topic_id`, `completed_turns`, `completion_reason`（goal_reached / student_requested_stop / turn_limit；舊資料可能為 completed）
    - `ended_at` 記錄可產生報告的結束時間，`goal_reached` 保留實際目標達成狀態；`completed_at` 使用伺服器記錄的對話完成時間（舊資料可能省略）；`anonymous_id` 尚待定義匿名代碼範圍，前端不可假設存在
    - `viewpoint_summary`, `final_viewpoint`, `viewpoint_status`
    - `reasons`, `strongest_reason`, `challenges`[`challenge`, `responded`], `revision_or_defense`, `focus_connection`, `other_perspectives`, `open_questions`
    - `evidence_status`（`sufficient` / `partial` / `insufficient`）, `limitations`
    - `timeline`[`turn`, `question`, `evidence`, `viewpoint_before`, `viewpoint_after`, `change_type`, `attribution`（`explicit` / `sequence_only` / `none`）]
    - 新報告保留 timeline.evidence 字串，另提供 evidence_reference {message_id, turn, quote} 並查核學生訊息來源、回合、原文；舊報告維持可讀但未追溯驗證。此時間線是證據索引，不推定立場改變或因果關係。
    - 不包含學生姓名
- 錯誤:
    - 查無此對話、非本人，或已不是該課程的學生 (404)
    - outcome 非 completed/ended (409)
    - 可產生報告但尚未建立 report attempt (404)


---

### 教師重試個人報告
- 呼叫方式: POST /topics/{topicId}/reports/{sessionId}
- 授權: 目前為全域老師且具課程 instructor 身分
- 無 request body；回應與本人 report 相同
- 沿用有效 pending/processing 與相容的 ready 報告；失敗／過期可重試。教師端另可重建缺少或不符合原生證據、或探究設定已不匹配的 ready 報告，供 Stage3 使用。只有新增 attempt 才取新 progress snapshot
- 錯誤: 未授權／無權限 (401／403)、題目或屬於該題目的 Session 不存在 (404)、outcome 非 completed/ended (409)、UUID 不合法 (422)

## 全班報告與摘要

### 取得教學端學生報告
- 呼叫方式: GET /topics/{topicId}/reports
- 授權: 全域 teacher 且具課程 instructor 身分；目前未開放一般 TA
- 成功回應: `class_size`, `completed_count`, `ended_count`, `ready_count`, `processing_count`, `failed_count`, `reports`[{`report_status`, `report`, `student_display_name`}]
- `completed_count` 僅計成功完成，`ended_count` 另計提前結束／回合上限。個別 report 可為 null，或在最新 attempt 處理中／失敗時保留舊 ready 內容
- 此列表沒有 `summary_version`、`groups` 或每位學生的 `group_ids`；摘要分組在摘要讀取端點取得
- 錯誤: 無權限 (403)、查無題目 (404)

### 取得教學端摘要
- 功能說明: 讀取摘要。沒帶 `version` 時回最新一版；帶了就回那一版。`published_version` 仍是學生目前看到的版本；`preparation_status` 回報最新生成工作狀態（無工作時為 null）
- 呼叫方式: GET /topics/{topicId}/summary
- 授權: 全域 teacher 且具課程 instructor 身分；目前未開放一般 TA
- 輸入資料: query `version`（可省略；有帶時須為大於等於 1 的整數）
- 成功回應: `topic_status`, `published_version`（學生目前看到的版本號，沒有則 null）, `published_versions`（發布過的所有版本號，由新到舊，包含已撤回或被新版取代的）, `summary`（沒帶 `version` 時為最新一版，題目尚未進入 `summary` 時為 null；有帶時為該版），結構為
    - 發布才算一版：還沒發布的草稿只有一份，重新產生、重新分組或修改文字都直接取代它，`version` 是它發布後會成為的版本號；發布過的版本不會再被改，之後的修改會開始下一版的草稿
    - `summary_id`, `version`, `summary_status`（`draft` / `reviewed` / `published` / `withdrawn`）, `overview`, `viewpoint_summary`, `denominator`
    - `groups`[`group_id`, `name`, `conditions`, `count`, `percentage`, `report_ids`]
    - `ungrouped_report_ids`
    - `teacher_guidance`：這一版依照老師的哪段分類意見產生（見下方「與 AI 討論摘要分組」）；一般產生的版本為 null
- 錯誤:
    - 版本無效 (422)
    - 無權限 (403)
    - 查無此題目 (404)
    - 指定的版本不存在 (404)

### 產生摘要草稿
- 功能說明: 以 `ready` 報告動態分群產生新摘要草稿，成功時取代還沒發布的草稿（最新一版已發布過時，開始下一版的草稿），不自動發布，不影響學生已看到的版本。必須所有現有對話已結束，且每個可產生報告的對話最新報告均為 ready；成功儲存摘要後才把 topic_status 轉為 summary，不再關閉未結束的學生對話
- 呼叫方式: POST /topics/{topicId}/summary
- 授權: 全域 teacher 且具課程 instructor 身分；目前未開放一般 TA
- 輸入資料: body 可省略。可帶 `guidance`（老師的分類意見，1–2000 字，不可空白）：模型會收到這段意見和最新一版的分組（以暫時代號表示），用同一批報告重新分組。老師的意見優先：與報告內容有落差時仍照做，並在 limitations 註明分組依老師要求；這段規則（`class_summary_guidance` prompt）只在帶 `guidance` 時附加，不帶時使用原本的 `class_summary` prompt，行為與先前相同。產生的草稿帶 `teacher_guidance`
- 成功回應: HTTP 200，`topic_status` 保留目前階段、`published_version`、`summary=null`、`preparation_status=pending`。背景生成；以 GET 同一路徑輪詢 pending/processing/ready/failed。ready 才存入 draft 並切換 summary 階段；失敗不撤回既有發布版本
- 錯誤:
    - 無權限 (403)
    - 查無此題目 (404)
    - 題目仍在 `setup`，或沒有可用報告 (400)
    - 仍有 open 對話、最新報告未 ready，或原生證據不相容需重新生成 (409)
    - 超過50份報告、payload 或模型 token 預算 (413)
    - 排程後的模型／驗證失敗以 preparation_status=failed 表示，不會回溯改變已回傳的 HTTP 200

### 與 AI 討論摘要分組
- 功能說明: 老師對最新一版的分組不滿意時，跟模型討論（#307）。模型讀取同一批 ready 報告與目前的分組（皆以暫時代號表示，不含學生身分與內部 ID）回覆老師；老師提出任何修改要求（合併、拆分、改名、改寫描述、換分組依據等），或接受模型先前的建議時，回傳 `regroup_instruction`（模型有疑慮時寫在 `reply`，由老師決定）；只是提問時為 null。老師確認後把它當作「產生摘要草稿」的 `guidance` 送出。**不存檔**，不產生新版本，也不排程背景工作
- 呼叫方式: POST /topics/{topicId}/summary/discuss
- 授權: 全域 teacher 且具課程 instructor 身分；目前未開放一般 TA
- 輸入資料: `messages`[`role`（`teacher` / `assistant`）, `content`（1–2000 字，不可空白）]，1–20 則，最後一則必須是 `teacher`。每次送出整段對話；太長時後端從最舊的開始捨棄
- 成功回應: `version`（討論的摘要版本）, `reply`, `regroup_instruction`（還沒有具體分類方式時為 null）
- 錯誤:
    - 欄位不符規則、最後一則不是老師 (422)
    - 題目不在 `summary` 階段 (400)
    - 無權限 (403)
    - 查無此題目或摘要 (404)
    - 報告與摘要輸入不相容 (409)
    - 單則訊息超過模型 token 預算 (413)
    - 模型輸出無效 (502)、忙碌或無法使用 (503)、逾時 (504)

### 修訂摘要草稿
- 功能說明: 以畫面上的文字修訂最新一版。還沒發布的草稿直接取代，版本號不變；最新一版已發布過且文字有變時，存成下一版的草稿。狀態回到 `draft`，已發布給學生的快照不變。最新一版正在發布中而且內容沒有變時，維持 `published`
- 呼叫方式: PATCH /topics/{topicId}/summary
- 授權: 全域 teacher 且具課程 instructor 身分；目前未開放一般 TA
- 輸入資料: `overview`, `viewpoint_summary`（不可空白）
- 成功回應: `summary`（結構同上，`summary_status` 為 `draft`；發布中的版本內容沒變時為 `published`）
- 錯誤:
    - 欄位不符規則 (422)
    - 無權限 (403)
    - 查無此摘要 (404)

### 捨棄摘要草稿
- 功能說明: 刪除還沒發布的草稿，回到已發布的版本，無法復原。學生看到的內容不變；沒有草稿時不做任何事
- 呼叫方式: DELETE /topics/{topicId}/summary/draft
- 授權: 老師
- 輸入資料: 無
- 成功回應: 同「取得老師端摘要草稿與發布狀態」
- 錯誤:
    - 非該課程老師 (403)
    - 查無此題目 (404)
    - 目前沒有發布中的版本，或正在整理新的草稿 (409)

### 標記摘要審閱完成
- 功能說明: 以畫面上的文字標記審閱完成。文字有變時，先依「修訂摘要草稿」的規則儲存再標 `reviewed`；沒有變動就只改狀態。若已有別的 `reviewed` 版本，那個版本改為 `withdrawn`
- 呼叫方式: POST /topics/{topicId}/summary/review
- 授權: 老師
- 輸入資料: `overview`, `viewpoint_summary`（不可空白）
- 成功回應: `version`（寫入後的版本號）, `summary_status`（`reviewed`）, `message`
- 錯誤:
    - 欄位不符規則 (422)
    - 非該課程老師 (403)
    - 查無此摘要 (404)

### 發布摘要
- 功能說明: 老師發布最新一版，且該版必須是 `reviewed`。不帶版本號，也不接收畫面上的文字。已有較新的未審閱版本時拒絕發布。前一個 `published` 版本改為 `withdrawn`。撤回後內容沒變就再次發布，仍是同一版
- 呼叫方式: POST /topics/{topicId}/summary/publish
- 授權: 老師
- 輸入資料: 無
- 成功回應: `version`（實際發布的版本號）, `summary_status`（`published`）, `message`
- 錯誤:
    - 非該課程老師 (403)
    - 查無此摘要 (404)
    - 最新一版尚未審閱，或已有較新的未審閱版本 (400)。`detail` 為 `version`（最新版本號）, `summary_status`（該版狀態）, `message`

### 撤回摘要
- 功能說明: 老師撤回目前發布版本，學生端不再取得該摘要。最新一版只清掉 `published` 與 `published_version`，不改它的狀態；較舊的發布版改為 `withdrawn`
- 呼叫方式: POST /topics/{topicId}/summary/withdraw
- 授權: 老師
- 輸入資料: 無
- 成功回應: `summary_status`（`withdrawn`）, `message`
- 錯誤:
    - 非該課程老師 (403)
    - 查無已發布摘要 (404)

### 取得學生公開摘要
- 功能說明: 學生取得老師已發布的全班摘要；由後端產生安全公開資料
- 呼叫方式: GET /topics/{topicId}/summary/published
- 授權: 老師、助教、學生
- 輸入資料: 無
- 成功回應: `summary`（沒有發布版本時為 null）包含 `overview`, `viewpoint_summary`, `groups`[`name`, `conditions`, `count`, `percentage`], `ungrouped_count`, `ungrouped_percentage`, `denominator`
    - 不包含 `session_id`、`message_id`、`report_id`、分組的 `report_ids`、`ungrouped_report_ids`、原始引言或匿名代碼
    - 發布前不檢查文字是否含同學姓名或識別碼。`overview` 與 `viewpoint_summary` 是老師審閱後的文字，原樣發布；分組的 `name` 與 `conditions` 來自生成結果，同樣不再檢查，因此可能含有姓名
- 錯誤:
    - 非課程成員或查無此題目 (404)

---

## AI 金鑰與用量
皆在 /users/me/ai 路徑下，僅限 teacher 可用

### 取得 AI 用量

> 實作狀態：本 usage 修正分支提供真實 provider-request ledger 與聚合，需合併及執行 migration `b8e39a1547c2` 才可採用；main 與 PR239 scaffold 不具備此能力。只包含啟用計量後由本系統發出的請求，不回補歷史／外部帳號用量。

- 功能說明: 依 UTC 月份統計本人作為課程 owner 的 AI 請求（含 TA／學生觸發、背景報告、重試及失敗呼叫），來源為 provider 回傳值
- 呼叫方式: GET /users/me/ai/usage
- 輸入資料: 無
- 成功回應: `month`, `total_tokens`, `input_tokens`, `output_tokens`, `request_count`, `by_stage`（分階段統計，格式見下）, `cost_usd`（無資料，或有成功的請求缺少成本時為 null）, `cost_source`, `updated_at`
    - `by_stage`: 陣列，固定 4 筆，依 `setup`、`dialogue`、`report`、`summary` 的順序；本月沒有用量的階段也要回傳（數量為 0、`cost_usd` 為 null）
        - `stage`: `setup`（活動設定）、`dialogue`（學生對話）、`report`（個人報告）、`summary`（全班統整）
        - `request_count`: 整數，實際 provider request 嘗試次數；同一學生回合可能有多個呼叫
        - `total_tokens`, `input_tokens`, `output_tokens`: 整數或 null；有成功的請求缺該項 usage 時，該項總數為 null。失敗或尚未完成、沒有用量的請求以 0 計，與管理後台一致，因此逾時但已扣款的請求可能沒有算進去
        - `cost_usd`: 該階段本月花費（美元）；無資料時為 null，不代表 0
    - `by_stage` 範例:
        ```json
        [
          { "stage": "setup", "request_count": 18, "total_tokens": 31200, "input_tokens": 21400, "output_tokens": 9800, "cost_usd": 0.02 },
          { "stage": "dialogue", "request_count": 352, "total_tokens": 80150, "input_tokens": 61800, "output_tokens": 18350, "cost_usd": 0.05 },
          { "stage": "report", "request_count": 36, "total_tokens": 13100, "input_tokens": 9800, "output_tokens": 3300, "cost_usd": 0.01 },
          { "stage": "summary", "request_count": 0, "total_tokens": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": null }
        ]
        ```
- 錯誤:
    - 非老師身分 (403)

### 取得 API key 設定
- 功能說明: 查詢本人 API key 狀態
- 呼叫方式: GET /users/me/ai/settings
- 輸入資料: 無
- 成功回應: `configured`, `api_keys`[]{id, masked_key, created_at}（依使用順序，第一把是主要 key）, `default_model`{id, name}
- 老師尚未儲存模型選擇時，`default_model` 回傳系統的 `OPENROUTER_DEFAULT_MODEL`（目前為 GPT-6 Luna），讓畫面顯示實際生效的預設值；讀取不建立或修改老師設定。建議清單以外的模型沒有名稱，`name` 與 `id` 相同。
- 錯誤:
    - 非老師身分 (403)

### 新增 API key
- 功能說明: 新增一把本人的 API key，排在最後一把備用；回應與日誌不得包含完整 key
- 呼叫方式: POST /users/me/ai/api-keys
- 輸入資料: `api_key`
- 成功回應: HTTP 201；`configured`, `api_keys`[]{id, masked_key, created_at}
- 錯誤:
    - key 格式不符 (422)
    - 已經加過這把 key，或已有 10 把 (409)
    - 非老師身分 (403)

### 調整 API key 順序
- 功能說明: 設定使用順序。平常使用第一把；遇到 401、402、429，或 403 且註明是額度上限時，暫停該 key 並改用下一把，每次模型呼叫最多試 3 把。其他錯誤不換 key
- 呼叫方式: PUT /users/me/ai/api-keys/order
- 輸入資料: `key_ids`（所有已儲存的 key，依使用順序）
- 成功回應: `configured`, `api_keys`[]
- 錯誤:
    - 清單和已儲存的 key 不一致，例如另一個分頁剛改過 (409)
    - 非老師身分 (403)

### 移除 API key
- 功能說明: 移除本系統保存的一把 key（不等同於向供應商撤銷 key）；既有用量歷史保留。key 已不存在也回 204
- 呼叫方式: DELETE /users/me/ai/api-keys/{key_id}
- 輸入資料: 無
- 成功回應: HTTP 204
- 錯誤:
    - 非老師身分 (403)

### 測試模型
- 功能說明: 先免費查詢 OpenRouter 的公開模型資料（不帶 key、不計用量），模型不存在或不支援固定格式就直接回報；否則用老師自己的 key 送出一次小型真實請求，確認能依固定 JSON 格式回答。查詢失敗時照常送真實請求。真實請求會產生少量費用，計入「活動設定」用量。通過後才能儲存為預設模型；測試通過不保證長對話或報告的品質
- 呼叫方式: POST /users/me/ai/model/test
- 授權: 老師
- 輸入資料: `model_id`（`作者/模型`，可加 `:free` 等版本，最多 128 字元）
- 成功回應: HTTP 200，`ok`, `model_id`, `latency_ms`, `reason`, `input_price_usd`, `output_price_usd`（通過時附上每百萬 token 的公開價格，查不到時為 null）。模型不能用也是 200，`ok` 為 false，`reason` 為下列之一：`invalid_key`（key 無效）、`no_credit`（額度不足或達到 key 上限）、`model_not_found`、`unsupported_format`（沒有依要求回答：格式不符、`reply` 空白或 `ready` 不是 true）、`rate_limited`、`timeout`、`provider_error`（其他）
- 錯誤:
    - `model_id` 格式不正確 (422)
    - 沒有設定 API key (409)
    - 超過每分鐘或每日的 AI 次數 (429)
    - 儲存的 key 都無法讀取 (503)

### 取得預設模型的價格
- 功能說明: 免費查詢 OpenRouter 目前公開的價格（不帶 key、不計用量），對象是本人的新題目預設模型。價格僅供參考，實際費用依 OpenRouter 選用的供應商而定
- 呼叫方式: GET /users/me/ai/model/price
- 輸入資料: 無
- 成功回應: `model_id`, `input_price_usd`, `output_price_usd`（每百萬 token 的美元價格；沒有固定價格或查不到時兩者皆為 null）
- 錯誤:
    - 非老師身分 (403)

### 設定新題目預設模型
- 功能說明: 設定本人新題目的預設模型，不更改已建立的題目及既有 Session。只接受最近一次測試通過的模型，其他一律 422 `Model has not passed the test`
- 呼叫方式: PATCH /users/me/ai/model
- 輸入資料: `model_id`
- 成功回應: `default_model`{id, name}, `message`
- 錯誤:
    - 模型代號無效 (422)
    - 非老師身分 (403)

---

## 管理員

### 取得老師 AI 使用狀況
- 功能說明: 每位老師一列，含沒有設定 API key、沒有用量的老師。每次 AI 呼叫計入課程建立老師，系統 key 與老師自有 key 的成本分開計算（只有系統 key 由專案付費）。失敗但沒有用量的呼叫（例如 429）以 0 計；成功的呼叫缺少 token 或成本時，該項回 null（不會顯示成 0）
- 呼叫方式: GET /admin/ai/teachers?start=&end=
- 輸入資料: `start`、`end`（選填，`YYYY-MM-DD`，以 Asia/Taipei 解讀，當天包含在內；省略代表全部時間）
- 成功回應: 清單[`teacher`[`id`, `account_id`, `name`], `api_key_configured`, `request_count`, `total_tokens`, `server_cost_usd`, `teacher_cost_usd`, `failed_count`, `failure_rate`（失敗 ÷ 已結束的呼叫，沒有已結束的呼叫時為 null）, `last_used_at`]
- 錯誤:
    - 非管理員 (403)
    - 日期格式無效或 `start` 晚於 `end` (422)

### 取得 AI 事件列表
- 功能說明: 分頁列出 AI 呼叫，新的在前；`stats` 為符合篩選條件的全部呼叫的統計，不限於目前這一頁。重試或換 key 的每一次嘗試各算一筆
- 呼叫方式: GET /admin/ai/events?start=&end=&teacher_id=&course_id=&status=&stage=&page=&page_size=
- 輸入資料: `start`、`end`（同老師使用狀況）, `teacher_id`（選填）, `course_id`（選填，只看這門課的呼叫）, `status`（選填，`success`／`failed`；進行中的呼叫只在不篩選狀態時出現）, `stage`（選填，`setup`／`dialogue`／`report`／`summary`）, `page`（預設 1）, `page_size`（預設 20，最大 100）
- 成功回應: `items`[`id`, `started_at`, `teacher`[`id`, `account_id`, `name`], `course`[`id`, `name`]（課程已刪除時為 null）, `stage`, `task`, `model_id`, `credential_source`（`server`／`teacher`）, `status`（`pending`／`success`／`failed`）, `error_reason`（例如 `http_429`、`timeout`、`transport_error`、`output_truncated`、`model_refusal`、`schema_validation`）, `http_status`, `latency_ms`, `total_tokens`, `cost_usd`], `total`, `page`, `page_size`, `stats`[`request_count`, `total_tokens`, `server_cost_usd`, `teacher_cost_usd`, `failed_count`, `failure_rate`]
- 錯誤:
    - 非管理員 (403)
    - 篩選或分頁參數無效、`start` 晚於 `end` (422)

### 取得帳號列表
- 功能說明: 分頁列出某一類帳號，新建立的在前。設定檔超級管理員只出現在 `ADMIN`，不會出現在 `USER`／`TEACHER`
- 呼叫方式: GET /admin/users?role=&q=&page=&page_size=
- 輸入資料: `role`（`USER`（預設）／`TEACHER`／`ADMIN`）, `q`（選填，比對帳號或姓名，最長 128）, `page`（預設 1）, `page_size`（預設 20，最大 100）
- 成功回應: `items`[`id`, `account_id`, `name`, `role`, `is_super_admin`, `must_change_password`, `course_count`（目前加入中的課程數加授課數）, `created_at`], `total`, `page`, `page_size`, `counts`（`USER`／`TEACHER`／`ADMIN` 各自符合 `q` 的人數）
- 錯誤:
    - 非管理員 (403)
    - `role`、`q` 或分頁參數無效 (422)

### 建立帳號
- 功能說明: 管理員新增學生或老師帳號；系統產生一次性初始密碼，並將 `must_change_password` 設為 true
- 呼叫方式: POST /admin/users
- 輸入資料: `account_id`（1–64 字）, `name`（去除前後空白後 1–128 字）, `role`（`USER`（學生）／`TEACHER`）；不含密碼
- 成功回應: `account_id`, `name`, `role`, `password`（一次性初始密碼）, `message`
- 錯誤:
    - 帳號、姓名未填寫或格式無效，或 `role` 不是 `USER`／`TEACHER` (422)
    - 非管理員 (403)
    - 帳號已存在或為保留帳號名稱 (400)

### 取得帳號詳情
- 功能說明: 單一帳號資料與其課程（含已退出的課程）
- 呼叫方式: GET /admin/users/{userId}
- 輸入資料: 無
- 成功回應: 帳號列表欄位，加上 `courses`[`course_id`, `course_name`, `course_role`（`TEACHER`／`STUDENT`／`TA`）, `joined_at`, `left_at`]
- 錯誤:
    - 非管理員 (403)
    - 查無此帳號 (404)

### 修改帳號姓名
- 功能說明: 修改學生或老師的姓名
- 呼叫方式: PATCH /admin/users/{userId}
- 輸入資料: `name`（去除前後空白後 1–128 字）
- 成功回應: 帳號列表的單筆欄位
- 錯誤:
    - 姓名空白或過長 (422)
    - 非管理員 (403)
    - 查無此帳號 (404)
    - 目標帳號為設定檔超級管理員，不可修改 (403)

### 重設帳號密碼
- 功能說明: 重設學生或老師的密碼，要求下次登入修改，並登出該帳號所有裝置
- 呼叫方式: POST /admin/users/{userId}/reset-password
- 輸入資料: 無
- 成功回應: `password`（一次性初始密碼）, `message`
- 錯誤:
    - 非管理員 (403)
    - 查無此帳號 (404)
    - 目標帳號為設定檔超級管理員，不可重設 (403)

### 刪除帳號
- 功能說明: 刪除學生或老師帳號
    - 學生：連帶刪除他的對話、報告與課程成員資格（含助教權限）
    - 老師：連帶刪除他建立的課程（有其他授課老師的課程保留）
    - 他在別人課程中建立的探究活動（例如當助教時）不會刪除，改由該課程的建立者擁有
- 呼叫方式: DELETE /admin/users/{userId}
- 輸入資料: 無
- 成功回應: HTTP 204
- 錯誤:
    - 非管理員 (403)
    - 查無此帳號 (404)
    - 目標帳號為設定檔超級管理員，不可刪除 (403)

### 取得課程列表
- 功能說明: 分頁列出所有課程，新建立的在前
- 呼叫方式: GET /admin/courses?q=&page=&page_size=
- 輸入資料: `q`（選填，比對課程名稱，最長 128）, `page`, `page_size`（同帳號列表）
- 成功回應: `items`[`id`, `name`, `creator`, `instructors`, `student_count`（目前在課程中的學生）, `topic_count`, `created_at`], `total`, `page`, `page_size`；`creator`／`instructors` 為 [`id`, `account_id`, `name`]
- 錯誤:
    - 非管理員 (403)
    - `q` 或分頁參數無效 (422)

### 取得課程詳情
- 功能說明: 單一課程資料、成員與題目
- 呼叫方式: GET /admin/courses/{courseId}
- 輸入資料: 無
- 成功回應: 課程列表欄位，加上 `description`, `invitation_code`, `members`（目前在課程中的學生和助教，已退出的不列出）[`user`, `role`, `joined_at`], `topics`[`id`, `title`, `stage`, `session_count`, `created_at`]
- 錯誤:
    - 非管理員 (403)
    - 查無此課程 (404)

### 將成員退出課程
- 功能說明: 將目前在課程中的學生或助教退出，效果和老師移除成員相同
    - 學生：保留成員紀錄並記下退出時間，對話不刪除；之後不會出現在課程詳情的成員裡（帳號詳情的課程仍看得到退出日期）
    - 助教：移除助教權限，刪除他在這門課的對話，之後同樣記為已退出
    - 兩者都不能再用邀請碼加入，老師可以再把他加回來
- 呼叫方式: DELETE /admin/courses/{courseId}/members/{userId}
- 輸入資料: 無
- 成功回應: HTTP 204
- 錯誤:
    - 非管理員 (403)
    - 查無此課程 (404, `Course not found`)
    - 不是目前在課程中的成員（含已退出）(404, `Member not found`)

### 刪除課程
- 功能說明: 刪除任一課程，連帶刪除探究活動、對話、報告與成員
- 呼叫方式: DELETE /admin/courses/{courseId}
- 輸入資料: 無
- 成功回應: HTTP 204
- 錯誤:
    - 非管理員 (403)
    - 查無此課程 (404)

## 模型與語言設定補充（Chunk02）

建立題目可明確傳入 `model_id`、`content_language`。老師或助教建立時，未指定模型則使用課程建立老師的預設模型，再回退到伺服器設定。明確指定的模型須為建議清單內的模型、課程建立老師的預設模型，或該題目目前的模型，否則422；助教因此不能任意指定模型花老師的額度。此規則不改變金鑰擁有者。PUT setup 與 POST publish 可傳入上述兩個選填欄位；省略保留原值，null／空白無效。設定讀取、儲存、AI產生、修訂、開場白允許該課程老師或有 edit_topics 的助教；發布僅允許該課程老師。

### Chunk06 frontend ending contract

History/end/SSE done add `report_eligible`, `ending_reason`, `can_finish_early`; SSE done also adds `session_status` and `goal_reached`. `ended` is a new outcome. Do not rely only on `is_completed` to navigate to reports. Report adds `ended_at`, `goal_reached`; teaching list adds `ended_count`. `completed_count` remains successful completions.

Inconclusive reports retain the full report structure, with `evidence_status=insufficient`, observations and `limitations`. A useful partial summary is preferred; missing milestones alone are not inconclusive. `report_status=ready` means generation succeeded, not that learning goals were reached. GET polls automatically started reports; POST retries/reuses or starts legacy missing attempts. No report is created merely by closing the browser. Full sequence charts: [AI_BACKEND_CONTRACT.md](AI_BACKEND_CONTRACT.md).


## 課程 AI 模型與憑證路由（Chunk07/08）

各階段優先使用題目已儲存的模型；未設定時使用 `OPENROUTER_DEFAULT_MODEL`，包含 validity、status、planning、context/catch-up、個人報告與班級摘要。Stage1 generate 的明確模型選擇仍只影響該次產生，需 Save/Publish 才儲存。報告來源快照與摘要請求保留非機密模型資訊；重試已捕捉的請求不改用其他模型。

課程的 AI 一律使用課程擁有者自己的 key，伺服器的 `OPENROUTER_API_KEYS` 不會代付；助教／學生觸發不改變付費者。沒有 key 時，需要模型的 API 回 409 `Teacher API key is not configured`，背景的報告與摘要則標為 `failed`；已完成的內容仍可讀取。憑證不寫入報告、來源快照或摘要 JSON。伺服器憑證可設定 key 輪替池，老師 key 不會改用伺服器額度；沒有新增前端欄位或端點。完整順序圖見 [AI backend contract](AI_BACKEND_CONTRACT.md#model-and-credential-routing-combined-chunk0708)。

額度不足（供應商回 402）的文案只分對象：付費的是老師自己的 key 時，同步的題目 AI 設定（產生、修訂、開場白、建立）與摘要討論回 `502` 且 `detail` 為 `AI credits insufficient`，只有該老師本人會看到「額度不足」；學生、助教、伺服器 key 一律是一般的暫時無法使用文案。管理員在 `/admin/ai` 的事件列表看到「額度不足（HTTP 402）」。背景產生的摘要與報告失敗不另外區分原因。


## Stage3 原生整合與報告就緒條件

個人報告在各自對話完成／提前結束／回合上限後產生，學生不必等全班即可讀取。班級摘要 POST 必須等待所有現有對話結束，且所有 completed/ended 對話的最新報告為 ready；缺漏、pending/processing/failed 或不相容原生證據回409。舊報告可由教師既有重試端點重新產生。abandoned 與歷史 closed_by_summary 不屬於報告分母。

最多50份報告；超出報告數、payload或token預算回413，無報告回400。分類只使用具立場與理由證據的報告；無法分類的報告仍計入分母，使用既有 ungrouped 欄位表示。群組人數與比例由後端計算，不接受模型計數。

產生期間以有效 lease 阻擋新 session（409），既有個人報告仍可讀取。ready 提交前再次確認無開放對話且來源報告未變；失敗保留原已發布版本。保留原有審核、發布、撤回端點與 DTO，原生詳細結果及來源映射只存在私有 JSON。完整流程見 [AI_BACKEND_CONTRACT](AI_BACKEND_CONTRACT.md#native-stage3-class-synthesis)。


## 教師結束 Stage2（PR #272，尚未部署）

- GET `/topics/{topicId}/conversation-status`：教師查詢 `open_dialogue_count`、`stage2_closed`、`confirmation_required`、`preparation_status`。僅計已建立且 open 的對話，不計未進入學生；讀取不觸發工作。
- POST `/topics/{topicId}/end-conversation`：body `{"confirm_open_dialogues": true}`。若未確認且仍有 open 對話，409 detail 回傳 code 與最新數量，沒有結束副作用。
- 確認後原子結束 open 對話：outcome=ended、reason=teacher_ended_stage2，保留 goal。教師不受三次回答下限限制；topic 立即進入 summary，技術失敗也不重新開放。
- HTTP200 表示已關閉且工作已排程，不代表摘要就緒。後端先等待個人報告再自動統整；GET summary 輪詢工作狀態，原有審閱／發布流程不變。重複關閉沿用有效或 ready 工作，失敗／逾時可重試。
- 零回答：個人報告為 ready/insufficient，明示未提交回答；不呼叫模型、不計入全班分母。全班皆無回答時仍有 denominator0 的誠實證據不足草稿。
- 新端點沿用全域 teacher + course instructor 授權。完整 payload、錯誤、競態、恢復與前端流程見 [teacher closure contract](AI_BACKEND_CONTRACT.md#teacher-controlled-stage2-closure-pr-272-not-deployed)。本提案不修改前端；前端需輪詢／重讀現有狀態才能導頁。


## AI 診斷日誌（usage/diagnostics 修正分支）

HTTP 回應新增 `X-Request-ID`，CORS 已 expose，供前端回報502時定位。後端 `ai_event` 串接 HTTP request/call/job ID，記錄 task、model、prompt 版本/hash、輸出上限、provider status、finish_reason、token/reasoning 數、latency、generation/usage ID。可分辨截斷、JSON、schema、證據引用、provider、timeout；不變更現有 AI 回應/API error 行為。

SQL_ECHO 預設 false。AI_TRACE_ENABLED 預設 false；僅 development 啟用時，原始回應（去除憑證與 reasoning 文字）寫入被 Git 忽略的 `.local/ai-traces`，每 worker1MB/3備份輪替。可能含學生文字，僅供授權測試資料及本機除錯，production 不啟用。完整定位步驟見 [AI debugging](AI_BACKEND_CONTRACT.md#ai-call-debugging-usage-and-diagnostics-follow-up)。此修正不調整1000 token上限或修復502本身。

開發者操作步驟（含啟動指令、如何從 browser 取 X-Request-ID、PowerShell/Bash 搜尋、範例解析、trace 檔案與回報清單）見 [developer walkthrough](AI_BACKEND_CONTRACT.md#developer-walkthrough)。


## Stage2 status 截斷修正（PR274 之後的本地 hot fix）

已用 Luna 重現 legacy progress catch-up 的 provider HTTP200/finish_reason=length：1000 completion tokens 後 JSON 字串未結束，backend 映射502。僅將 cap 改3000 的對照呼叫以1017 tokens 完成，schema/證據均通過；測試用 key/account 有可用額度，非402/429。

status prompt 升版 stage2_status-1.0.1，輸出上限1000→3000，同時套用一般回合與舊對話進度補算；原有 context budget 會計入新 reserve。沒有新增 API 欄位、migration、model 替換、放寬驗證或重試。新增 progress_catch_up_started 診斷 marker。詳見 [truncation hot fix](AI_BACKEND_CONTRACT.md#stage2-status-truncation-hot-fix-local-follow-up-above-pr274)。原始 session/log 未提供，不能斷言每個歷史502皆同因。

Stage2 相關性修正（PR275）：validity 提示詞 stage2_validity-1.0.2 將相關但未提供理由、表達不確定或質疑問題前提的回答判為 YES；只有離題才為 NO。理由證據與達標條件仍由後續 status 及伺服器檢查。API 欄位不變，更新後須重啟後端。詳見 [AI backend contract](AI_BACKEND_CONTRACT.md#stage2-relevance-gate-correction-pr275)。

伺服器 key rotation：OPENROUTER_API_KEYS 可設定一把或多把伺服器 key；只供管理後台的「AI 事件分析」使用，不會替老師的課程付費。429/402 冷卻後改用其他健康 key，每次模型呼叫最多3次、保持模型與輸入不變。既有公開 API、欄位及錯誤轉換不變，無 migration。設定、完整順序圖與診斷見 [server key rotation](AI_BACKEND_CONTRACT.md#server-key-rotation)。

核心檢核使用 progress.coreAssessment，記錄 addressed、positionExchange、challengeExchange、responseExchange、summary、gaps 與後端標記的 assessedExchange、statusReady（本輪整體 status 是否 ready）。核心回應必須晚於核心挑戰，有效引用不得超出實際學生回合。本輪未檢核、舊檢核、必要缺口未清、引用不足時，complete/finish 回409；已達成的歷史 goal 不繞過限制。核心缺口優先交給下一輪；回合用完仍 ended/turn_limit 並產生如實記錄不足的報告。unresolvedQuestions 只放真正延伸議題。
