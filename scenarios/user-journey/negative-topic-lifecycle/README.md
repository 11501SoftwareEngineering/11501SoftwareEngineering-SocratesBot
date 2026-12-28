# Negative Topic Lifecycle

負面 journey，涵蓋題目存在之後的權限與階段。**會呼叫模型**：建題的那一步需要可用的 LLM 設定，也就是建課老師儲存的 key，或伺服器的 `OPENROUTER_API_KEYS`。

| Case | 檔案 | 驗證內容 |
| --- | --- | --- |
| Topic Access Negatives | `01-topic-access-negative.http` | 具 `edit_topics` 的助教建題後：助教發布（403）；學生讀取與儲存設定（403）；只具 `view_members` 的助教讀取設定（403）；局外人讀取設定（403）；學生與局外人刪除題目（403）；`setup` 階段學生的題目列表不含此題，背景說明與建立 Session 皆回 404；老師發布時 `core_question` 為空回 422，題目仍為 `setup`；補齊後發布成功，`topic_status` 為 `conversation`；再次發布（400）、發布後儲存設定（400）、發布後 AI 修訂與開場訊息（400）；學生讀取設定（403）；助教、老師、局外人建立 Session（403）；學生建立 Session 成功（`open`） |

設定的八欄在發布前以 PUT 固定成已知值，所以發布的內容不受模型輸出影響。

## 執行

在本資料夾把 `.env.example` 複製成 `.env`，填入老師帳密（見 [docs/測試資料.md](../../../docs/測試資料.md)）。

```sh
httpyac send scenarios/user-journey/negative-topic-lifecycle/01-topic-access-negative.http --name deleteCourseAfterTopicAccess
```

沒有可用的 LLM 時，建題那一步會回 502 `Inquiry generation failed`，這個 case 也就到此為止。它之後的斷言只有在有 LLM 的環境才會執行到。
