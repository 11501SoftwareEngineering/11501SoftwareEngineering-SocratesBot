# 查詢小幫手 API（#309）前端串接說明

> 給前端組審核用。後端在 `feat/student-chat-lookup` 分支（PR 待開）。
> 這個 PR 裡的前端畫面（`LookupPanel.vue`、`ChatView.vue` 的改動）是**測試用的參考實作**，前端組可以照設計稿重做，只要照下面的 API 串接就好。
> API 規格摘要也寫在 [API功能規格.md](./API功能規格.md)「取得查詢紀錄」「查詢對話中的名詞或內容」兩節；這份是給前端看的完整版。

## 功能是什麼

學生在聊天頁和導魷對話時，看不懂對話裡的名詞、概念、句子，可以在旁邊的查詢視窗問 AI。

| 規則 | 說明 |
| --- | --- |
| 不算回合 | 查詢跟正式對話分開存（`lookup_messages` 資料表），`completed_turns`、`session_status`、進度判斷都不受影響 |
| 不進報告 | 個人報告、班級摘要都不會讀查詢紀錄 |
| 只解釋、不給答案 | AI 只解釋名詞、背景或導魷的問題在問什麼，不替學生回答探究問題、不給可照抄的理由、不評論學生的回答 |
| 什麼時候能問 | 對話 `session_status` 是 `open`，而且題目在 `conversation` 階段。對話結束後只能看紀錄 |
| 次數上限 | 每段對話最多問 **30 次**（只算學生的問題） |
| 一次一個 | 同一段對話同時只能有一個查詢在跑；跟正式對話的回覆**互不影響**，學生可以邊等導魷回覆邊查 |
| 費用 | 用課程擁有者（老師）的 AI 額度，計入 AI 用量的 `dialogue` 類別 |

## 共通

- 路徑前面都要加 `/api/v1`。
- 登入方式和其他對話 API 一樣（`Authorization: Bearer <access token>`，現有的 `api/client.ts` 已經處理）。
- 只有**對話本人**可以用；別人的 session 或不存在的 session 一律回 **404**（不是 403）。
- `sessionId` 就是聊天頁現在用的那個（`POST /topics/{topicId}/sessions` 拿到的 `session_id`）。
- 錯誤格式：一般錯誤是 `{"detail": "英文訊息"}`；欄位驗證錯誤（422）的 `detail` 是陣列。

## 1. 取得查詢紀錄

```
GET /api/v1/sessions/{sessionId}/lookups
```

打開聊天頁、打開查詢視窗時呼叫。沒有參數。

**成功回應 200**

```json
{
  "messages": [
    {
      "message_id": "8f0a6c3e-1d2b-4c5a-9e7f-0a1b2c3d4e5f",
      "sender": "student",
      "content": "「效益主義」在這段對話裡是什麼意思？",
      "quote": "效益主義",
      "created_at": "2026-12-08T03:10:00.120000Z"
    },
    {
      "message_id": "1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e60",
      "sender": "ai",
      "content": "效益主義是用「結果好不好」來判斷一件事對不對的想法……",
      "quote": null,
      "created_at": "2026-12-08T03:10:00.120001Z"
    }
  ],
  "remaining": 29,
  "can_ask": true
}
```

| 欄位 | 型別 | 說明 |
| --- | --- | --- |
| `messages` | 陣列 | 由舊到新。一定是「學生問題 → AI 回答」成對出現 |
| `messages[].message_id` | UUID 字串 | 可以當 `v-for` 的 key |
| `messages[].sender` | `"student"` \| `"ai"` | |
| `messages[].content` | 字串 | 問題或回答。回答是純文字，可能有換行（建議 `white-space: pre-line`），**不是 Markdown**，用文字插值顯示，不要用 `v-html` |
| `messages[].quote` | 字串 \| `null` | 學生在對話中選取的原文，只有學生的問題可能有；可以顯示成引用區塊 |
| `messages[].created_at` | ISO 時間字串 | |
| `remaining` | 整數 | 還能問幾次（30 − 已問次數，最小 0） |
| `can_ask` | 布林 | `false` 時輸入框要關掉：對話已結束／題目進入摘要階段，或次數用完（用 `remaining === 0` 分辨是哪一種） |

**錯誤**：404 `Session not found`。

## 2. 送出一個查詢

```
POST /api/v1/sessions/{sessionId}/lookups
Content-Type: application/json
```

**一般 JSON 回應，不是 SSE 串流**：後端問完 AI、存好之後才回傳。AI 最多等 45 秒，前端請求的 timeout 請設 **60 秒以上**（`api/client.ts` 預設 15 秒不夠），等待時顯示「正在查詢」。

**Request body**

```json
{
  "content": "「效益主義」在這段對話裡是什麼意思？",
  "quote": "效益主義",
  "request_id": "5b1f7c2e-8a9d-4e3f-b6c7-d8e9f0a1b2c3"
}
```

| 欄位 | 必填 | 限制 | 說明 |
| --- | --- | --- | --- |
| `content` | 是 | 去掉前後空白後不可空白，最多 **1000** 字 | 學生的問題 |
| `quote` | 否 | 最多 **500** 字；空字串或 `null` 視為沒有 | 學生選取的對話原文。後端會把連續空白合併成一個空格。**請在前端先合併空白再截到 500 字**，因為長度是在合併前檢查的 |
| `request_id` | 是 | UUID | 每個問題產生一個（`crypto.randomUUID()`）。**重送同一個問題時要沿用同一個**，見下方「重送」 |

**成功回應 200**

```json
{
  "question": {
    "message_id": "8f0a6c3e-1d2b-4c5a-9e7f-0a1b2c3d4e5f",
    "sender": "student",
    "content": "「效益主義」在這段對話裡是什麼意思？",
    "quote": "效益主義",
    "created_at": "2026-12-08T03:10:00.120000Z"
  },
  "answer": {
    "message_id": "1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e60",
    "sender": "ai",
    "content": "效益主義是用「結果好不好」來判斷一件事對不對的想法……",
    "quote": null,
    "created_at": "2026-12-08T03:10:00.120001Z"
  },
  "remaining": 28
}
```

`question`、`answer` 的欄位跟查詢紀錄的 `messages[]` 一樣。回答長度大約 60～200 個中文字（英文、西文約 50～150 字），後端存檔上限 4000 字。

**錯誤**

| HTTP | `detail` | 什麼時候 | 前端建議 |
| --- | --- | --- | --- |
| 401／403 | （既有登入錯誤） | 沒登入、要改密碼 | 交給 `api/client.ts` 現有處理 |
| 404 | `Session not found` | 不是本人的對話或不存在 | 顯示錯誤 |
| 422 | 陣列 | `content` 空白或超過 1000 字、`quote` 超過 500 字、`request_id` 不是 UUID | 送出前先檢查長度 |
| 400 | `Dialogue is not accepting lookups` | 對話已結束，或題目進入摘要階段 | 關閉輸入框，重抓 GET 更新 `can_ask` |
| 400 | `Lookup limit reached` | 30 次用完 | 關閉輸入框 |
| 409 | `Another lookup is in progress` | 同一段對話已經有查詢在跑 | 送出中先停用送出按鈕；收到時請學生等前一個完成 |
| 502 | `Model call failed` | AI 回傳失敗、格式錯誤、輸出被截斷 | 把問題放回輸入框，讓學生重送（同一個 `request_id`） |
| 503 | `Model call failed`、`AI course is unavailable` 或 `Teacher API key cannot be read` | AI 服務忙碌（429／503）、課程不存在，或老師存的 API key 解不開 | 同上；後兩種重送也沒用，要請老師檢查 AI 設定 |

以上英文訊息在 `lib/utils.ts` 的 `API_ERROR_KEYS` 已經對應到多語系文字（`errors.api.lookupClosed`、`lookupLimit`、`lookupInProgress`、`modelFailed`、`sessionNotFound`、`apiKeyUnreadable`），用 `getApiErrorMessage(err)` 就會顯示翻譯後的訊息。

### 重送（request_id）

斷線、逾時、502／503 時，問題可能其實已經存好了。前端重送**同一個問題、同一個 `quote`** 時沿用同一個 `request_id`：

- 後端已經存過 → 直接回傳存好的那一組，不會再問 AI，也不會多扣一次次數（對話結束後重送也一樣會回傳）。
- 後端沒存過 → 正常問 AI。
- 學生改了問題內容 → 換新的 `request_id`。

## 流程

```mermaid
sequenceDiagram
    actor Student as 學生
    participant FE as 前端（聊天頁）
    participant API as 後端
    participant AI as OpenRouter
    participant DB as Postgres
    FE->>API: GET /sessions/{id}/lookups
    API->>DB: 讀查詢紀錄
    API-->>FE: messages, remaining, can_ask
    Student->>FE: 選取「效益主義」→ 按「查詢」（或直接輸入問題）
    FE->>API: POST /sessions/{id}/lookups {content, quote, request_id}
    API->>DB: 讀題目背景和對話紀錄
    API->>AI: 查詢 prompt（dialogue_lookup）
    AI-->>API: answer
    API->>DB: 存問題＋回答（同一筆交易）
    API-->>FE: question, answer, remaining
    Note over FE: 失敗時把問題放回輸入框，<br/>重送沿用同一個 request_id
```

送給 AI 的資料：題目的主題、探究問題、必要背景、排除事項、年齡層、最近的對話（太長時只留後段，約 8000 字）、這次的問題和選取原文。**每個問題都單獨問**：之前的查詢紀錄會存著給學生看，但不會送給 AI，不會重複花 token。**不送**老師設定的探究焦點（`inquiry_focus`），避免小幫手把方向透露給學生。回答的語言跟著學生的語言偏好（`zh-TW`／`en`／`es`）。

## 前端型別（可直接沿用）

`frontend/src/api/lookups.ts` 已經寫好，前端組重做畫面時可以直接用：

```ts
export const LOOKUP_QUESTION_MAX = 1000
export const LOOKUP_QUOTE_MAX = 500

export interface LookupMessage {
  message_id: string
  sender: 'ai' | 'student'
  content: string
  quote?: string | null
  created_at: string
}

export interface LookupHistory {
  messages: LookupMessage[]
  remaining: number
  can_ask: boolean
}

export interface LookupAnswer {
  question: LookupMessage
  answer: LookupMessage
  remaining: number
}

export const lookupKeys = {
  list: (sessionId: string) => ['sessions', sessionId, 'lookups'] as const,
}

// lookupsApi.list(sessionId) → LookupHistory
// lookupsApi.ask(sessionId, { content, quote, request_id }) → LookupAnswer（timeout 60 秒）
```

## 目前的測試版前端做了什麼（參考用）

| 檔案 | 內容 |
| --- | --- |
| `src/api/lookups.ts` | 上面的型別和 API 呼叫 |
| `src/components/student/LookupPanel.vue` | 查詢視窗：紀錄、輸入框（Enter 送出、Shift+Enter 換行）、剩餘次數、送出失敗放回輸入框並沿用 `request_id`；對外提供 `ask(question, quote)` |
| `src/views/student/ChatView.vue` | 大螢幕放在對話右邊（360px、跟著畫面固定），小螢幕從下方滑出；標題列「查詢」按鈕開關；選取對話文字跳出「查詢」按鈕，自動送出 |
| `src/i18n/locales/*.ts` | `chat.lookup.*` 文字（8 種語言），以及三個錯誤訊息 |
| `src/lib/utils.ts` | 三個錯誤訊息的對應 |
| `src/mocks/handlers.ts` | `pnpm dev:mock` 用的假 API（規則跟真後端一樣） |

選取查詢自動送出的問句：選取 40 字以內用 `chat.lookup.termQuestion`（「「{label}」在這段對話裡是什麼意思？」），超過 40 字用 `chat.lookup.passageQuestion`（「這段話是什麼意思？」），選取的原文放在 `quote`。

## 請前端組確認

1. 查詢視窗的位置和樣式（目前沒有 Figma 稿，是我先做的版本）。
2. 選取後是「直接送出」還是「先填進輸入框讓學生改」。
3. 30 次上限要不要顯示給學生、怎麼顯示。
4. 回答目前是一次回傳；如果需要像正式對話一樣逐字出現（SSE），後端要另外改。
5. 老師端目前**看不到**學生的查詢紀錄；如果需要，後端要再開一支老師用的 API。

## 本機快速測試

```bash
# 終端機 1、2：make -C backend db-dev、make -C backend dev（需要 make -C backend seed 的測試資料）
# 登入，access token 在回應的 Authorization header
curl -si -X POST http://localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"account_id":"dev-student","password":"password1"}' | grep -i '^authorization'

TOKEN='貼上 Bearer 後面那一串'

# 找一個已發布（topic_status 是 conversation）的題目。
# 注意：make seed 的示範題目停在設定階段，學生進不去，要先用 dev-teacher 建立並發布一個題目
curl -s http://localhost:8000/api/v1/courses -H "Authorization: Bearer $TOKEN"            # 拿 course_id
curl -s http://localhost:8000/api/v1/courses/<course_id>/topics -H "Authorization: Bearer $TOKEN"  # 拿 topic_id

# 拿到（或建立）那個題目的 session
curl -s -X POST http://localhost:8000/api/v1/topics/<topic_id>/sessions \
  -H "Authorization: Bearer $TOKEN"

SESSION='貼上回傳的 session_id'

curl -s http://localhost:8000/api/v1/sessions/$SESSION/lookups -H "Authorization: Bearer $TOKEN"

curl -s -X POST http://localhost:8000/api/v1/sessions/$SESSION/lookups \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"content\":\"這題在問什麼？\",\"request_id\":\"$(uuidgen)\"}"
```

也可以開 http://localhost:8000/docs，在 `dialogue` 分類下找到這兩支 API 直接試。
