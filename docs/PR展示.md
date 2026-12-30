# PR 展示

<!-- 由 backend/scripts/demo/prs.yaml 產生，請改那個檔案後執行 make -C backend demo-docs。 -->

每個已合併的 PR 要用哪個帳號、打開哪一頁、會看到什麼。資料只給本機開發用。

## 開始

以下指令都在 repo 根目錄執行。第一次使用時先建立設定檔。`.env.example` 是正式環境的值，第二行會換成 `# dev:` 註解裡的開發用值。已經有 `backend/.env` 就跳過：

```bash
cp backend/.env.example backend/.env
perl -0pi -e 's/^# dev: (\w+)=(.*)\n\1=.*$/$1=$2/mg' backend/.env
```

啟動：

```bash
make -C backend db-dev                 # 啟動資料庫和 Redis
make -C backend demo                   # 灌入展示資料，可以重複執行
make -C backend dev                    # 啟動後端
cd frontend && pnpm install && pnpm dev    # 另一個終端，啟動前端
```

其他指令：

```bash
make -C backend demo-show PR=337       # 看一個 PR 的展示步驟
make -C backend demo-replay PR=283     # 在終端重播對話優化的 PR，不需要 API key 和資料庫
make -C backend demo-check             # 對本機後端檢查所有 PR 的展示資料
make -C backend demo-check PR=337      # 只檢查一個 PR
make -C backend demo RESET=1           # 展示完把資料還原
```

對話重播裡，AI 的回答是預先寫好的，其他都是後端實際的程式。第一次執行要能連網，下載計算 token 用的檔案。

`RESET=1` 只會刪除並重建三門示範課程、示範的 AI 事件和假的 API key，也會還原示範帳號的密碼和語言，不會動到其他資料。你自己加入的 API key 會保留。

老師的 API key 都是假的，只用來展示畫面。步驟寫著需要有效的 API key 時，先用那門課的老師登入（主要示範課程是 `demo-teacher`），到「AI 用量與金鑰」加入一把 OpenRouter 的 key，再拖曳到最上面。

## 帳號

密碼都是 `password1`。管理員用原本的 `dev-admin`。

| 帳號 | 姓名 | 狀態 |
|---|---|---|
| `demo-teacher` | 王老師 | 主要示範課程的老師，有一把示範 API key |
| `demo-teacher-key` | 陳老師 | 有兩把示範 API key，預設模型是 GPT-6.1 Terra |
| `demo-teacher-nokey` | 黃老師 | 還沒有設定 API key |
| `demo-teacher-new` | 林老師 | 第一次登入，要先改密碼 |
| `demo-ta` | 許家豪 | 助教，有全部四項權限 |
| `demo-ta-limited` | 吳佩珊 | 助教，只有「檢視學生名單」權限 |
| `demo-s01` | 王小明 | 對話進行中（2 回合，有查詢紀錄）；另有一份完成的報告 |
| `demo-s02` | 李佳穎 | 對話已達成目標，等學生選擇結束或繼續 |
| `demo-s03` | 張博宇 | 對話只剩 1 回合；另有一份回合用完的報告 |
| `demo-s04` | 陳怡君 | 報告產生失敗，可以重試 |
| `demo-s05` | 林子晴 | 還沒開始對話；另有一份沒有作答的報告 |
| `demo-en` | Emma Clark | 偏好語言是英文，開場訊息和報告已有英文和西班牙文翻譯 |
| `demo-new` | 鄭心怡 | 還沒加入課程 |
| `demo-left` | 周柏翰 | 退出過課程，可以再用課程代碼加入 |
| `demo-blocked` | 謝宜蓁 | 在黑名單中，不能用課程代碼加入 |

示範課程「人工智慧與社會（Demo）」的課程代碼是 `DEMAAA22`。

## 可以展示的 PR（150 個）

### [PR 494](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/494) feat(backend): allow demo_backup script to import demo courses on production

- 步驟：在 backend/ 執行 APP_ENV=test uv run --locked python -m scripts.demo_backup，模擬開發以外的環境。因為沒有加 --allow-production 和 --teacher，會拒絕執行，不會寫入資料。

### [PR 492](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/492) feat(frontend): let teachers hide the AI discussion

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0013>
- 步驟：按「與 AI 討論分類」右上角的關閉按鈕，摘要會變寬。按「AI 討論」可以再打開。

### [PR 491](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/491) feat(frontend): let teachers view earlier published class summaries

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0014>
- 步驟：打開「已發布」旁邊的版本選單，可以在草稿、學生看到的 Ver. 02 和之前的 Ver. 01 之間切換。Ver. 01 只有兩個觀點群組。

### [PR 490](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/490) feat(frontend): make a published class summary read-only until Edit is pressed

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0014>
- 步驟：已發布的摘要只能看。按「編輯」後才會出現輸入框，學生在重新發布前看到的還是 Ver. 02。

### [PR 489](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/489) feat(frontend): show progress while the AI rewrites a class summary

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0013>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：在「與 AI 討論分類」說明想要的分組，再按「依此重新分類」。AI 重寫摘要時會顯示進度。

### [PR 488](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/488) feat(summary): count a class summary version only when it is published

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0013>
- 步驟：還沒發布的摘要只顯示「草稿」，沒有版本編號。按「發布摘要」，視窗會說明發布後成為 Ver. 01。

### [PR 486](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/486) fix(ai): expand class discussion overviews and separate summary sections

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/sessions/00000000-0000-4000-8000-0000000d0121/result/summary>
- 步驟：全班摘要的說明比較完整，並分成「觀點總結」、各組的「共同理由」、「尚待追問」和「不足與限制」。

### [PR 480](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/480) fix(frontend): drop the check mark from the unchecked checkbox icon

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：在「成員管理」按王小明的移除按鈕。視窗裡「同時加入黑名單」還沒勾選時是空的方框，勾選後才有勾。看完按「取消」。

### [PR 477](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/477) fix(frontend): render AI markdown in activity setup and summaries

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0011/setup>
- 步驟：「背景資訊」的粗體和清單直接顯示成格式，不會出現星號。按「純文字編輯」可以看到原本的 Markdown。全班摘要的草稿也一樣。

### [PR 476](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/476) feat(backend): add one-click restore for three demo courses and eight activities

- 帳號：`dev-teacher`
- 網址：<http://localhost:5173/teacher/courses>
- 步驟：在 backend/ 執行 uv run --locked python -m scripts.demo_backup，不需要 API key。重新整理後會多出「校園議題」「道德與標準」「AI 與社會」三門課，共八個已發布的活動。

### [PR 470](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/470) feat(ai): stop paying for teachers with the system key

- 帳號：`demo-teacher-nokey`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0003/topics/new>
- 步驟：黃老師沒有設定 API key，新增活動頁會提示要先設定，也不能送出。系統不再替老師付費。

### [PR 469](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/469) feat(ai): let teachers keep backup API keys

- 帳號：`demo-teacher-key`
- 網址：<http://localhost:5173/teacher/ai-settings>
- 步驟：陳老師有兩把 key，可以拖曳調整順序。第一把額度用完或被限流時，會自動換下一把。

### [PR 468](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/468) feat(ai): let teachers use any OpenRouter model that passes a test

- 帳號：`demo-teacher-key`
- 網址：<http://localhost:5173/teacher/ai-settings>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：按預設模型旁邊的修改按鈕，可以輸入任何 OpenRouter 模型 ID。測試通過才能儲存，測試需要有效的 API key。

### [PR 458](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/458) fix(backend): require course membership for student dialogues

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：先用 demo-s01 打開這段對話，再用 demo-teacher 在「學生名單」移除王小明。回到對話頁送出回答，會顯示「找不到這段對話」，也不會呼叫 AI。

### [PR 450](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/450) fix(frontend): print only the report when exporting PDF on Android

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/sessions/00000000-0000-4000-8000-0000000d0121/result/personal>
- 步驟：按「匯出 PDF」，預覽裡只有報告，沒有頁首和選單。這個修正主要針對 Android 的 Chrome。

### [PR 449](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/449) feat(frontend): make the site installable as an app

- 網址：<http://localhost:5173/>
- 步驟：用 Chrome 打開首頁，網址列右邊會出現安裝按鈕，安裝後可以像 App 一樣開啟。

### [PR 445](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/445) feat: give config-listed admins the admin role only

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/users>
- 步驟：管理員只能用管理後台。用管理員帳號呼叫老師或學生的 API 會被拒絕。

### [PR 441](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/441) fix(backend): use a joinable invite code in the dev seed

- 帳號：`demo-new`
- 網址：<http://localhost:5173/student/courses>
- 步驟：dev-teacher 的 Dev Seed Course 代碼是 DEVSEED2。用 demo-new 按「加入課程」輸入它就能加入。之前灌過資料的資料庫會保留舊代碼。

### [PR 440](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/440) fix(frontend): show assistants a notice instead of teacher-only summary views

- 帳號：`demo-ta`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0014>
- 步驟：助教打開「全班觀點」會看到「助教不能查看全班摘要與報告」，不會出現錯誤。

### [PR 439](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/439) fix(ai): explain empty credit only to the teacher paying with their own key

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/ai?tab=events&status=failed>
- 步驟：事件列表有一筆失敗原因是「額度不足」。老師自己的 key 額度用完時，產生活動也會提示儲值，要用一把沒有額度的 key 才看得到。

### [PR 438](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/438) fix(frontend): stop treating backend 502 responses as maintenance

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/new>
- 步驟：課程描述輸入「環保與便利的取捨」再按「產生設定」。示範的 API key 不能用，所以會在頁面顯示錯誤，但上方不會出現「系統更新中」。

### [PR 437](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/437) fix(frontend): show the right empty-summary copy for draft activities

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0011>
- 步驟：草稿活動的「全班觀點」顯示「還沒有全班摘要」和還沒開始的說明，不會說對話已經結束。

### [PR 436](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/436) fix(backend): count only student-visible topics on course cards

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses>
- 步驟：課程卡片的活動數是 3，和課程頁看到的一樣，不包含草稿。換成 demo-teacher 則是 4。

### [PR 425](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/425) fix(frontend): stop iOS from capitalizing account IDs

- 網址：<http://localhost:5173/login>
- 步驟：用 iPhone 或 iOS 模擬器打開登入頁，輸入帳號時第一個字母不會自動變成大寫。

### [PR 424](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/424) fix(frontend): read replies aloud in the interface language and on iOS

- 帳號：`demo-en`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：介面是英文，按訊息下面的喇叭會用英文語音唸出來，不再用中文語音。

### [PR 422](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/422) fix(frontend): keep other tabs signed in when one tab expires

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses>
- 步驟：在同一個瀏覽器開兩個分頁。第一個分頁登入 demo-s01，第二個分頁登出後改登入 demo-s02。回到第一個分頁操作會到登入頁，第二個分頁重新整理仍然是登入狀態。

### [PR 420](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/420) fix(backend): localize central synthesis messages for Spanish

- 步驟：執行 make -C backend demo-replay PR=420。全班都沒有可用的理由時，摘要說明會依語言顯示，西班牙文不再顯示中文。

### [PR 414](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/414) fix(backend): add input length limits

- 帳號：`demo-teacher`
- 步驟：課程描述超過 2000 字，或管理員列表的頁碼超過 10000，API 會回 422。

### [PR 412](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/412) feat(backend): revoke access tokens on logout and password change

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses>
- 步驟：用兩個不同的瀏覽器登入同一個帳號。在其中一個登出，另一個下一次操作就會回到登入頁。

### [PR 408](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/408) fix(frontend): resolve #400, partially address #396

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses>
- 步驟：登入後重新整理會維持登入，而且瀏覽器的 localStorage 沒有 token。編輯課程時，描述太長會先提示。

### [PR 407](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/407) feat(backend): limit teacher AI calls per user (#397)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/new>
- 步驟：一分鐘內按「產生設定」超過 10 次，會顯示「操作太頻繁，請稍後再試」。課程描述輸入「aaaaaaaa」就可以測試，不會呼叫 AI。

### [PR 391](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/391) feat(frontend): 連續語音對話、沉浸模式選單與紀錄、細捲軸

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：在 Chrome 按麥克風說話，停 1.5 秒會自動送出，導魷回答後會唸出來。沉浸模式右上角的選單可以打開「紀錄」。

### [PR 390](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/390) fix(frontend): 元件對齊 Foundations：輸入框聚焦改光環、選單往下展開、手機登入排版，加動效總覽頁

- 網址：<http://localhost:5173/login>
- 步驟：點進輸入框會出現一圈光環，不會浮起來。在 frontend/ 執行 pnpm story:dev 可以看動效總覽頁。

### [PR 389](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/389) fix(frontend): show the activity title above a smaller core question

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0014>
- 步驟：大標題是活動名稱，核心問題在下面用較小的字顯示。文字超過兩行時可以按「展開題目」。

### [PR 385](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/385) feat(admin): show each AI call's activity and raw request/response

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/ai?tab=events>
- 步驟：按任一筆的「詳細」，會看到活動名稱、送給 AI 的內容和原始回應。最後一頁有一筆 45 天前的紀錄，會顯示原始內容已刪除。

### [PR 384](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/384) feat(admin): show only system-key AI cost to admins

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/ai>
- 步驟：陳老師的「自有 API key」是已設定，但看不到他的花費。王老師以前用系統 key 的紀錄有花費。

### [PR 383](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/383) feat(backend): show online users in Grafana

- 還需要：Grafana（make -C devops monitoring-dev）
- 步驟：用不同帳號登入後打開「平台使用狀況」，最上面會顯示目前上線人數。

### [PR 382](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/382) fix(devops): stop stacking Grafana line panels

- 還需要：Grafana（make -C devops monitoring-dev）
- 步驟：先執行 make -C backend demo-check，再打開「API 健康度」。2xx 和 4xx 的線各自畫在實際的數值上。

### [PR 377](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/377) fix(ai): align dialogue evidence and personal report assessment

- 帳號：`demo-s03`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/sessions/00000000-0000-4000-8000-0000000d0123/result/personal>
- 步驟：沒有完成所有檢核，但已經說出論點，所以顯示「已整理論點」，限制另外列出。換成 demo-s05 的報告則是「證據不足」。

### [PR 376](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/376) fix(ai): keep generated activity titles concise

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/new>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：產生新活動後，活動標題是短標題，完整的問題放在「核心問題」。

### [PR 375](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/375) fix(ai): accept short activity descriptions and clarify setup guidance

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/new>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：課程描述只輸入「環保」再按「產生設定」，不會再因為少於 20 字被拒絕。

### [PR 374](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/374) fix(frontend): 分頁選單的細底線不再從粗線左邊凸出來

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/sessions/00000000-0000-4000-8000-0000000d0121/result/personal>
- 步驟：選到第一個分頁時，粗線和細線從同一個位置開始。

### [PR 373](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/373) fix(frontend): 手機版版面全面檢查與修正

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0014?tab=reports>
- 步驟：把瀏覽器調成 375px 寬，學生報告會從表格變成卡片，頁面不會左右滑動。

### [PR 372](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/372) fix(frontend): 網站 icon 換成導魷頭像

- 網址：<http://localhost:5173/>
- 步驟：瀏覽器分頁的圖示是導魷頭像。

### [PR 371](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/371) fix: 外語介面和 API 文件的名稱改成 Squicrates

- 帳號：`demo-en`
- 網址：<http://localhost:5173/student/courses>
- 步驟：英文和西班牙文介面的產品名稱是 Squicrates，中文介面是「問導魷」。

### [PR 367](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/367) feat(observability): analyze failed requests with AI and reproduce them locally

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/incidents>
- 還需要：系統的 OpenRouter API key（backend/.env 的 OPENROUTER_API_KEYS）
- 還需要：Grafana（make -C devops monitoring-dev）
- 步驟：貼上失敗請求的 Trace ID 並按「開始分析」，會產生根因和修正建議。

### [PR 366](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/366) feat(frontend): 沉浸模式組合版（導魷 Live2D＋字幕＋小魷查詢小幫手）

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：把視窗調成橫向，按「沉浸模式」，會看到導魷立繪、字幕和小魷查詢小幫手。

### [PR 364](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/364) feat(observability): link API latency exemplars to Tempo traces

- 還需要：Grafana（make -C devops monitoring-dev）
- 步驟：先執行 make -C backend demo-check 產生請求，再打開「API 健康度」。延遲圖上的點可以連到 trace。

### [PR 363](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/363) feat(observability): export backend traces and logs to Grafana Tempo and Loki

- 帳號：`demo-s01`
- 還需要：Grafana（make -C devops monitoring-dev）
- 步驟：任何 API 回應都有 X-Request-ID。在 Grafana 的「日誌與追蹤」貼上這個值，可以找到同一個請求的 trace 和 log。

### [PR 356](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/356) fix(ai): translate personal reports

- 帳號：`demo-en`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/sessions/00000000-0000-4000-8000-0000000d0122/result/personal>
- 步驟：報告內容顯示成英文，學生說過的話維持原文。把語言切換成 Español，會改成西班牙文。這兩種譯文已經存好，不需要 AI。

### [PR 355](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/355) feat: AI 回覆改成邊生成邊顯示，等待時顯示步驟、光掃動畫與秒數

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：送出回答後，會依序顯示「正在理解你的回答」、「正在分析」、「正在想下一個問題」和等待秒數，回覆會一段一段出現。沒有 API key 時，執行 make -C backend demo-replay PR=355 可以看對話重播。

### [PR 353](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/353) fix(ai): recover chat replies

- 步驟：執行 make -C backend demo-replay PR=353。進度分析第一次被截斷時，會用較高的上限重試一次，學生仍然收到回覆。畫面不再遺失訊息的部分，要剛好遇到舊紀錄晚到才看得到，由前端測試涵蓋。

### [PR 351](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/351) feat(backend): 學生聊天欄查詢小幫手 API (#309)

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：按「查詢」會看到之前問過的「抽查」和回答，剩餘 29 次。問新的問題需要 AI。

### [PR 344](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/344) feat(ai): regroup class summary through teacher-AI discussion (#307)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0013>
- 步驟：草稿上方顯示它依照老師的哪一句意見重新分類。旁邊的「與 AI 討論分類」要設定 AI 才能回覆。

### [PR 343](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/343) style(frontend): 手機版縮小標題字級、小圖示按鈕加大可點範圍

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：把瀏覽器調成 375px 寬，標題會變小，圖示按鈕的可點範圍會變大。

### [PR 342](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/342) feat(frontend): 後端暫停時顯示「系統更新中」、有新版本時提示重新整理

- 步驟：在 frontend/ 執行 pnpm dev:mock，在 Debug 面板勾選「模擬系統更新中」，頁首下方會出現提示。取消後會自動恢復。

### [PR 341](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/341) fix(ai): translate opening messages and share cached translations

- 帳號：`demo-en`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：老師寫的中文開場訊息會顯示成英文。把語言切換成 Español，會改成西班牙文。這兩種譯文已經存好，不需要 AI。

### [PR 340](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/340) style(frontend): 登入、註冊頁的魷魚 logo 拿掉米白底

- 網址：<http://localhost:5173/login>
- 步驟：登入頁和註冊頁的魷魚 logo 沒有米白色底。

### [PR 338](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/338) style(frontend): 個人報告的「匯出 PDF」跟學生姓名同一行、報告對話框的關閉按鈕獨立一列

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/sessions/00000000-0000-4000-8000-0000000d0121/result/personal>
- 步驟：「匯出 PDF」和學生姓名在同一行。

### [PR 337](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/337) feat(frontend): 老師課程頁「成員管理」加上黑名單（#306）

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：在「成員管理」切到「黑名單」，會看到謝宜蓁，可以用右邊的按鈕解除黑名單。

### [PR 336](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/336) feat(frontend): 點 logo 回公告頁，公告頁加「前往我的課程」

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/>
- 步驟：點左上角的 logo 會回到公告頁。公告標題右邊有「前往我的課程」。

### [PR 335](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/335) fix(frontend): 逾時跟斷線分開提示，對話串流 150 秒沒動靜就停止

- 步驟：在 frontend/ 執行 pnpm dev:mock，把 Debug 面板的「學生：對話」設成「一直載入」再送出回答。150 秒後會提示「導魷想太久了」。

### [PR 334](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/334) feat(frontend): 全站加上手感回饋，對話結束加上導魷慶祝和轉場

- 帳號：`demo-s02`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：按「結束對話」，會看到導魷慶祝和換頁動畫。沒有設定 AI 時，之後的報告會顯示產生失敗。

### [PR 333](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/333) feat(frontend): 已發布活動的卡片加上眼睛按鈕檢視設定（唯讀），並照 Figma P12-2 調整

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：已發布活動的卡片有眼睛按鈕，打開後是唯讀的活動設定。

### [PR 332](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/332) feat(frontend): 學生課程頁顯示授課教師（#310）

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：課程名稱右邊顯示「授課教師：王老師」。

### [PR 331](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/331) feat(devops): Grafana monitoring

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin>
- 還需要：Grafana（make -C devops monitoring-dev）
- 步驟：左側選單的「監控儀表板」會打開 Grafana。「AI 呼叫監控」會有示範的用量資料。

### [PR 329](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/329) feat(admin): AI call outcomes, teacher usage and event list

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/ai?tab=events&status=failed>
- 步驟：事件列表有逾時、HTTP 429、輸出被截斷等失敗原因，可以依老師、課程和階段篩選。

### [PR 328](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/328) feat(admin): admin console for accounts, courses and AI usage

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/courses>
- 步驟：左側選單有帳號管理、課程管理和 AI 用量。點進示範課程可以看成員和活動。

### [PR 324](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/324) feat(ai): expand inquiry setting generation content

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/new>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：輸入課程描述並按「產生設定」，核心問題和探究重點會寫得比較具體。

### [PR 323](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/323) fix(ai): reply in the student's preferred language

- 帳號：`demo-en`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：活動是中文，但 Emma 的語言是英文。送出回答後，導魷會用英文回覆，切換成 Español 後改用西班牙文。沒有 API key 時，執行 make -C backend demo-replay PR=323 可以看對話重播。

### [PR 322](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/322) fix(backend): remove leaked identifier (#217)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0013>
- 步驟：在摘要裡寫上「王小明」再發布，不會再被擋下。

### [PR 320](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/320) feat(backend): add course blacklist and invite rejoin (#311)

- 帳號：`demo-blocked`
- 網址：<http://localhost:5173/student/courses>
- 步驟：用代碼 DEMAAA22 加入會被黑名單擋下。改用 demo-left（退出過課程）可以再加入。

### [PR 319](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/319) feat(backend): update list course member API with teacher (#316)

- 帳號：`demo-s01`
- 步驟：課程成員列表 API 包含老師，學生也能讀，但看不到助教的權限。目前沒有畫面使用老師那一筆。

### [PR 303](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/303) feat(ai): add missing-reason follow-up

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：送出「我就是覺得不行」這種沒有理由的回答，導魷會追問理由，不會說你離題。沒有 API key 時，執行 make -C backend demo-replay PR=303 可以看對話重播。

### [PR 302](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/302) fix(frontend): 摘要階段沒有達成目標的學生也能查看自己的報告

- 帳號：`demo-s03`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：「作文分數由誰決定」沒有達成目標，顯示「已結束」，但仍可以按「檢視個人報告」。

### [PR 301](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/301) chore(frontend): 頁尾只顯示「問導魷」

- 網址：<http://localhost:5173/>
- 步驟：頁尾只顯示「問導魷」。

### [PR 300](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/300) fix(frontend): 摘要發布後課程頁的活動卡片顯示「摘要已發布」

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：「作文分數由誰決定」顯示「摘要已發布」，「校園臉部辨識點名」顯示「整理摘要中」。

### [PR 298](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/298) fix: increase max_output_tokens from 700 to 2000

- 步驟：執行 make -C backend demo-replay PR=298。用同一個較長的回覆比較，舊的上限 700 會被截斷而失敗，現在可以顯示完整回覆。

### [PR 287](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/287) fix(frontend): 剩餘回合數照 Figma 改成深色文字、AI 用量卡片在用量不明時消失

- 帳號：`demo-s03`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：輸入框旁邊的「剩餘回合數：1」是深色文字。

### [PR 286](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/286) fix(frontend): 登出時帶 X-CSRF-Token header

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses>
- 步驟：從右上角的選單登出，會回到未登入的畫面。沒有帶 X-CSRF-Token 的登出會被拒絕。

### [PR 285](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/285) fix(backend): restrict topic session entry to students and cover TA setup access

- 帳號：`demo-ta`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：助教可以看活動，但不能進入學生的對話。

### [PR 283](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/283) fix(ai): 修復 milestone 證據回合順序導致的 502

- 步驟：執行 make -C backend demo-replay PR=283。AI 把「檢視挑戰」和「回應挑戰」標在同一回合時，以前會回傳 502。現在對話會繼續，只把「回應挑戰」留到之後完成。

### [PR 278](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/278) feat(ai): rotate server keys with bounded failover

- 步驟：執行 make -C backend demo-replay PR=278。三把系統 key 中，前兩把失敗後自動換下一把。冷卻中的 key，下一次呼叫會直接跳過。

### [PR 277](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/277) fix(ai): 預設模型設為 Luna 並顯示生效設定

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/ai-settings>
- 步驟：王老師沒有自己選模型，畫面仍會顯示目前生效的 GPT-6 Luna。

### [PR 275](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/275) fix(ai): 502 debugging

- 步驟：執行 make -C backend demo-replay PR=275。進度分析要寫 2400 tokens，舊的上限 1000 會被截斷，現在寫得完。不確定的回答也不會被當成離題。

### [PR 274](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/274) fix(backend): meter AI usage and add diagnostic logs

- 帳號：`demo-teacher-key`
- 網址：<http://localhost:5173/teacher/ai-settings>
- 步驟：顯示本月的 token、花費，以及四個階段各自的用量。換成 demo-teacher，有失敗的呼叫沒有回報 token，不會算進總計。

### [PR 273](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/273) feat(frontend): dialogue ending

- 帳號：`demo-s02`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：進入對話會跳出「導魷覺得心滿意足」。換成 demo-s01 則還不能提早結束。

### [PR 272](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/272) feat(ai): integrate native Stage3 class synthesis

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：按「結束對話並整理摘要」，會先提醒還有 4 位學生的對話沒有結束。確認後需要 AI 才能產生新的摘要。

### [PR 270](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/270) chore(frontend): 後端網址只由環境變數提供，不在程式裡寫死 localhost

- 步驟：這是建置時的檢查。在 frontend/ 執行 pnpm build 但不設定 VITE_API_BASE_URL，打開建置結果會直接報錯，不會連到 localhost。

### [PR 268](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/268) fix(ai): honor activity model and course credentials across stages

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/ai?tab=events>
- 步驟：用陳老師篩選，每個階段的呼叫都用他自己的 key。用王老師篩選是系統 key 的舊紀錄，現在的呼叫都用課程老師的 key。

### [PR 267](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/267) fix(backend): generate reports for early and capped endings

- 帳號：`demo-s03`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/sessions/00000000-0000-4000-8000-0000000d0123/result/personal>
- 步驟：這段對話用完 5 回合後自動結束，沒有達成目標，但一樣有報告。

### [PR 264](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/264) fix(ai): adapt native personal reports with verified source citations

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/sessions/00000000-0000-4000-8000-0000000d0121/result/personal>
- 步驟：報告的時間軸引用學生自己說過的話，每一句都對得到原本的訊息。

### [PR 263](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/263) fix(ai): align dialogue contracts and preserve goal eligibility

- 帳號：`demo-s02`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：按「繼續對話」後重新整理，達成目標的紀錄還在，所以之後仍然可以結束。

### [PR 262](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/262) fix(ai): align opening generation schema and language

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0011/setup>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：按開場訊息旁邊的「重新產生」，AI 會用活動的語言重寫開場訊息。

### [PR 261](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/261) fix(backend): honor setup permissions and model selections

- 帳號：`demo-ta`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0011/setup>
- 步驟：有「編輯活動」權限的助教可以改草稿，但不能發布。沒有這個權限的 demo-ta-limited 打不開設定。

### [PR 260](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/260) fix(backend): align AI API contracts and preserve SSE reply text

- 步驟：打開 http://localhost:8000/docs，對話串流 API 的回應格式標示為 text/event-stream。

### [PR 255](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/255) feat(backend): give personal reports the dialogue progress snapshot

- 步驟：執行 make -C backend demo-replay PR=255。要求報告時會保存當時的對話進度，之後對話再改變也不影響報告。

### [PR 254](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/254) feat(backend): catch up progress for dialogues started before tracking

- 步驟：執行 make -C backend demo-replay PR=254。一段沒有進度紀錄的舊對話，會補算出每個檢核在第幾回合完成。

### [PR 253](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/253) feat(backend): run stage 2 turns as validity, status, and planning

- 帳號：`demo-s02`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：這段對話的立場、理由、檢視挑戰和回應都有證據，所以後端判定可以結束。

### [PR 252](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/252) feat(backend): check course descriptions and flag unspecified setup

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/new>
- 步驟：課程描述輸入「aaaaaaaa」再按「產生設定」，會在呼叫 AI 之前就被拒絕。

### [PR 251](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/251) fix(backend): default to a valid model and set per-task model limits

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/ai-settings>
- 步驟：王老師沒有選過模型，畫面顯示的預設模型是有效的 openai/gpt-6-luna。

### [PR 250](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/250) feat(backend): add versioned AI prompts with dialogue context and token budget

- 步驟：執行 make -C backend demo-replay PR=250。會看到各個 AI 任務的 prompt 版本。同一段對話在預算夠時送出原文，預算調低時把較早的訊息整理成摘要。

### [PR 238](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/238) feat(backend): add teacher ai key and default model (#192, #193)

- 帳號：`demo-teacher-key`
- 網址：<http://localhost:5173/teacher/ai-settings>
- 步驟：陳老師已設定自己的 API key，畫面只顯示遮住的樣子。預設模型是 GPT-6.1 Terra。

### [PR 237](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/237) feat(backend): suggest inquiry setup without saving (#178)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/new>
- 還需要：有效的 OpenRouter API key（課程老師在「AI 用量與金鑰」頁加入）
- 步驟：先按「產生設定」，再在「給 AI 的回饋」寫一句意見並送出，AI 會改寫欄位。按儲存之前不會改到草稿。

### [PR 236](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/236) feat(backend): seed openai inquiry model catalog (#180)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/ai-settings#model-prices>
- 步驟：按預設模型旁邊的修改按鈕，會列出建議的模型和價格。

### [PR 233](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/233) refactor(backend): topic explanation access by role and stage

- 帳號：`demo-s01`
- 步驟：學生可以讀已發布活動的背景資訊，讀草稿會回 404。老師兩種都能讀。

### [PR 231](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/231) refactor(backend): course topic list fields by in-course role

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：學生的活動卡片有自己的狀態，老師的活動卡片有完成人數，只算達成目標的對話。不是課程成員會看到找不到課程。

### [PR 229](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/229) feat(backend): get and update a single course

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses>
- 步驟：按課程卡片的編輯按鈕，可以修改名稱和描述。

### [PR 228](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/228) feat(backend): give every TA all permissions and look up TA candidates

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：在「助教管理」輸入 demo-s05，會先顯示姓名讓老師確認。輸入老師帳號會被拒絕。

### [PR 220](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/220) feat(frontend): student pages

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses>
- 步驟：從「我的課程」進到課程、對話和報告。王小明在這門課有進行中和已完成的活動。

### [PR 219](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/219) feat(frontend): foundation

- 步驟：在 frontend/ 執行 pnpm dev:mock，可以看 v0.2 的假後端和共用畫面。

### [PR 216](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/216) feat(backend): add admin reset teacher password API

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/users?role=TEACHER>
- 步驟：在林老師那一列按「重設密碼」，會顯示一次新的初始密碼。之後可以用 RESET=1 還原。

### [PR 213](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/213) feat(backend): save the visible inquiry and each summary version (#212)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0014>
- 步驟：每次發布的摘要都會保留成一個版本。在版本選單選「Ver. 01」，可以看到第一次發布的內容。

### [PR 210](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/210) feat(backend): course member list with role filter

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：「學生名單」只列學生，「助教管理」只列助教。

### [PR 208](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/208) feat(backend): add in-course role fields to course list, create and join

- 帳號：`demo-ta`
- 網址：<http://localhost:5173/teacher/courses>
- 步驟：課程卡片會依身分顯示。按「進入課程」，助教會進到老師的課程頁。

### [PR 207](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/207) feat(backend): assign, update and revoke course TAs

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：在「助教管理」可以把學生帳號設為助教，也可以移除助教。

### [PR 204](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/204) feat(backend): add class summary review and publish (#186, #187, #188, #189, #190)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0013>
- 步驟：摘要是草稿。按「發布摘要」，在視窗裡確認後學生就看得到，之後可以按「撤回發布」收回。

### [PR 203](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/203) feat(backend): add personal and teaching reports (#184, #185)

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/sessions/00000000-0000-4000-8000-0000000d0121/result/personal>
- 步驟：學生看得到自己的個人報告。老師在「全班觀點」的「學生報告」分頁看得到每個人的報告。

### [PR 202](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/202) feat(backend): add one dialogue per student (#173, #181, #182, #183)

- 帳號：`demo-s02`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：對話已經達成目標。按「結束對話」會完成，按「繼續對話」可以再聊。

### [PR 201](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/201) feat(backend): add inquiry setup, refine, and publish (#177, #179)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0011/setup>
- 步驟：草稿的八個欄位都已經填好。可以修改、儲存草稿，或按「發布活動」。

### [PR 199](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/199) refactor(backend): drop /student and /teacher prefixes from course APIs

- 帳號：`demo-ta`
- 網址：<http://localhost:5173/teacher/courses>
- 步驟：助教用的是學生帳號，登入後會到老師端的「我的課程」，看得到自己當助教的課。課程 API 不再分 /student 和 /teacher。

### [PR 197](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/197) refactor(backend): remove session privacy and result APIs

- 帳號：`demo-s01`
- 步驟：這個 PR 移除匿名設定和對話結果 API。呼叫舊網址會回 404。

### [PR 196](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/196) refactor(backend): rename account to account_id

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/login>
- 步驟：API 的帳號欄位是 account_id。送舊的 account 欄位會被拒絕。

### [PR 153](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/153) feat(frontend): Demo 假後端（MSW）與 Debug 面板

- 步驟：在 frontend/ 執行 pnpm dev:mock，不用後端就能操作。左下角的 Debug 面板可以切換身分和錯誤情境。

### [PR 152](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/152) feat(frontend): 老師問題頁面 (#65)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0014>
- 步驟：原本的老師問題頁現在是「全班觀點」。上方有完成人數、可用報告和觀點群組。

### [PR 151](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/151) feat(frontend): 學生問題頁面與結果頁 (#64)

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：對話頁顯示之前的訊息和剩餘回合數。

### [PR 150](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/150) feat(frontend): 學生主頁面 (#63)

- 帳號：`demo-new`
- 網址：<http://localhost:5173/student/courses>
- 步驟：還沒有課程時會顯示空白狀態。按「加入課程」輸入不是 8 碼的代碼，會先提示長度不對。

### [PR 149](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/149) feat(frontend): 老師課程頁面 (#62)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：四個活動分別是草稿、已發布、整理摘要中和摘要已發布。

### [PR 148](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/148) feat(frontend): 老師主頁面 (#61)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses>
- 步驟：課程卡片顯示學生數、活動數和課程代碼。

### [PR 147](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/147) feat(frontend): 管理員頁面 (#60)

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/users?role=TEACHER>
- 步驟：原本的老師管理頁已經併入「帳號管理」。搜尋「林老師」，可以重設密碼或刪除。

### [PR 146](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/146) feat(frontend): 學生課程頁面 (#59)

- 帳號：`demo-s05`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：課程頁同時有「尚未開始」和「已結束」的活動卡片。

### [PR 145](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/145) feat(frontend): 公告頁面 (#58)

- 網址：<http://localhost:5173/>
- 步驟：首頁列出公告，日期新的在前面。

### [PR 144](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/144) feat(frontend): 登入、註冊頁面 (#57)

- 網址：<http://localhost:5173/register>
- 步驟：註冊時填帳號 demo-s01，會顯示「這個帳號已經有人使用」。

### [PR 143](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/143) feat(frontend): 依後端 OpenAPI 改寫 API 層、登入狀態、路由與版面

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/teacher/courses>
- 步驟：用學生帳號打開老師的網址，會看到「沒有權限」頁。登出後打開課程頁，會先導到登入頁。

### [PR 142](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/142) feat(frontend): Figma UI 元件庫與 Histoire 元件展示頁

- 步驟：在 frontend/ 執行 pnpm story:dev，可以看每個元件的樣子。

### [PR 139](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/139) feat(backend): add redis login rate limits per account

- 網址：<http://localhost:5173/login>
- 步驟：用帳號 demo-lock 連續輸入錯誤密碼 6 次，第 6 次會顯示「登入嘗試太多次」。這個帳號不存在，不會鎖到別人。

### [PR 124](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/124) feat(backend): add student course topics and topic explanation APIs (#11, #13)

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：學生看得到已發布的活動，看不到草稿「自駕車的責任」。

### [PR 123](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/123) feat(backend): add teacher topic APIs (#26, #27, #22)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：老師看得到各階段的活動，包括草稿「自駕車的責任」。按垃圾桶可以刪除活動。

### [PR 117](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/117) feat(backend): add teacher course roster and delete cascade tests (#23, #24, #25)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：右邊「學生名單」列出課程的學生，可以移除其中一位。

### [PR 116](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/116) feat(backend): add student course list join and leave APIs (#8, #9, #10)

- 帳號：`demo-new`
- 網址：<http://localhost:5173/student/courses>
- 步驟：按「加入課程」，輸入代碼 DEMAAA22 就會加入。之後可以再按退出。

### [PR 115](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/115) feat(backend): add course instructors and teacher course APIs (#19, #20, #21)

- 帳號：`demo-teacher`
- 網址：<http://localhost:5173/teacher/courses>
- 步驟：老師看得到自己的課程和 8 碼課程代碼。可以新增課程，再刪除它。

### [PR 108](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/108) feat(backend): add preference language update (#6)

- 帳號：`demo-en`
- 網址：<http://localhost:5173/student/courses>
- 步驟：這個帳號的語言偏好是英文，登入後介面是英文。用右上角的語言選單可以切換並儲存，例如改成西班牙文（Español）。

### [PR 106](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/106) fix: adjust the response of `/auth/login and /user/me` to include `SUPERADMIN` (#100)

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin>
- 步驟：管理員登入後會直接進到管理後台，因為身分裡有 SUPERADMIN。

### [PR 104](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/104) feat(backend): add development seed data (#101)

- 帳號：`dev-student`
- 網址：<http://localhost:5173/student/courses>
- 步驟：執行 make -C backend seed 後，用 dev-student 登入可以看到 Dev Seed Course。

### [PR 95](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/95) feat(backend): add student session entry API

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001/topics/00000000-0000-4000-8000-0000000d0012>
- 步驟：再次進入活動會接續同一段對話，不會重新開始。

### [PR 90](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/90) Feat/student course

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/student/courses/00000000-0000-4000-8000-0000000d0001>
- 步驟：課程頁列出探究活動，可以用搜尋框搜尋「作文」。

### [PR 87](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/87) feat(backend): add password change and validation safeguards (#5)

- 帳號：`demo-teacher-new`
- 網址：<http://localhost:5173/login>
- 步驟：第一次登入會要求設定新密碼。改完才能使用其他功能。

### [PR 86](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/86) feat(backend): add admin teacher APIs with generated password (#33, #34, #35)

- 帳號：`dev-admin`
- 網址：<http://localhost:5173/admin/users?role=TEACHER>
- 步驟：「老師」分頁列出三位示範老師。按「新增老師」會產生一次性的初始密碼。

### [PR 74](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/74) feat(backend): add register, login, and users/me (#2, #3, #4)

- 帳號：`demo-s01`
- 網址：<http://localhost:5173/login>
- 步驟：用這個帳號登入，會進到「我的課程」。右上角的帳號選單會顯示姓名。

### [PR 43](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/43) feat(backend): initialize backend infrastructure

- 步驟：打開 http://localhost:8000/api/v1/health，可以看到資料庫和 Redis 的連線狀態。

## 沒有可以展示的功能（67 個）

| PR | 標題 | 原因 |
|---|---|---|
| [487](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/487) | fix(ci): make Bubblewrap accept the runner's Android SDK | 只修正打包 Android 安裝檔的 CI。 |
| [481](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/481) | feat(devops): store the monitoring data of both VMs on each of them | 正式環境兩台主機的監控資料儲存，本機沒有兩台主機可以展示。 |
| [479](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/479) | fix: stop ignoring icons folders on macOS | 只修正 .gitignore。 |
| [478](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/478) | ci(dependabot): update Docker images and the edge router packages | 只有 Dependabot 的設定。 |
| [475](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/475) | fix(devops): accept Cloudflare challenges when Deploy Workers checks a URL | 只修正部署 Cloudflare Workers 的檢查。 |
| [472](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/472) | feat(devops): make switching versions between the VMs reversible | 正式環境的版本切換流程，需要兩台 VM。 |
| [467](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/467) | chore(backend): name the OpenRouter settings after OpenRouter | 只把 .env 的設定改名為 OPENROUTER_ 開頭，功能不變。 |
| [466](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/466) | fix(backend-image): add a healthcheck and make /app/.local writable | 只有後端映像檔的健康檢查和資料夾權限。 |
| [464](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/464) | fix(frontend): hide the Daoyu Live2D canvas from assistive tech | 只調整 Live2D 畫布給輔助工具的標記，畫面不變。沉浸模式看 PR 366。 |
| [463](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/463) | fix(frontend-image): run as numeric uid and declare no healthcheck | 只有前端映像檔的執行權限。 |
| [462](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/462) | ci(workflows): drop checkout credentials and use self-repository refs | 只有 CI 權限設定。 |
| [460](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/460) | fix(frontend): override vulnerable transitive dev dependencies | 只更新有漏洞的開發套件。 |
| [459](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/459) | fix(backend): validate deployed settings and run the image as non-root | 正式環境的設定檢查和映像檔權限。用 APP_ENV=development 執行時不會觸發。 |
| [455](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/455) | fix(deps): override cross-spawn to 7.1.2 to clear dependency review | 只更新有漏洞的間接套件。 |
| [454](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/454) | feat(devops): put the site online from another computer when both VMs are down | 兩台 VM 都停機時的備援部署，需要正式環境。 |
| [451](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/451) | feat(android): package the site as an APK with release CI | 把網站包成 Android App 的發布流程，要發布版本才會產生 APK。 |
| [448](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/448) | ci(devops): add a manual workflow that deploys the edge Workers | 只有部署 Cloudflare Workers 的 CI。 |
| [447](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/447) | feat(devops): serve the site favicon on the switch page | 正式環境切換頁的網站圖示。 |
| [446](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/446) | feat(devops): deploy tagged versions from GHCR images | 正式環境的部署方式，不能在本機展示。 |
| [442](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/442) | ci: ignore major version updates in Dependabot | 只有 Dependabot 設定。 |
| [423](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/423) | build(deps): bump fastAPI-docs-pages from 1.4.2 to 1.4.5 | 只更新 API 文件網站的 CI 套件版本。 |
| [421](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/421) | chore(backend): inline AI status regression payloads | 只整理測試資料，沒有改變功能。 |
| [418](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/418) | feat(devops): add the VM agent that drains and takes over | VM 上的切換代理程式，需要正式環境。 |
| [417](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/417) | feat(devops): add a switch page with failover and email alerts | Cloudflare 上的切換頁，需要正式環境。 |
| [416](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/416) | feat(devops): add an edge proxy Worker that picks the active VM | Cloudflare 上的流量切換程式，不能在本機展示。 |
| [415](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/415) | feat(devops): back up the database to a standby VM every minute | 正式環境的資料庫備份，需要兩台 VM。 |
| [413](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/413) | ci: add report-only security scans | 只有 CI 的資安掃描。 |
| [410](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/410) | fix(nginx): 修正 SPA 錯誤狀態碼、強化安全標頭與快取策略 (#392, #393) | 正式環境的 nginx 設定，本機開發不會經過它。 |
| [388](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/388) | ci(release): publish images from version tags after quality checks | 只有發布映像檔的 CI。 |
| [369](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/369) | test: add httpyac journey scenarios for accounts, courses and topics | httpyac 的 API 測試場景。執行方式在 scenarios/user-journey/README.md。 |
| [358](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/358) | chore(devops): remove Cloudflare Tunnel from production deploy | 只移除正式環境的 Cloudflare Tunnel。 |
| [357](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/357) | fix(devops): mount backend config.yaml and guard missing config | 正式環境掛載 config.yaml 的設定，不能在本機展示。 |
| [339](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/339) | refactor(frontend): 對話頁的流程抽成 useDialogueSession | 只把對話流程抽成共用程式，畫面不變。 |
| [327](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/327) | fix(devops): run Redis as the redis user so RDB saves succeed | 修正 Redis 容器的權限，沒有畫面。 |
| [299](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/299) | chore(devops): add one-click production deploy | 正式環境的部署指令，不能在本機展示。 |
| [297](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/297) | fix: move Makefile to correct place | 只移動 Makefile 的位置。 |
| [289](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/289) | chore: add Cloudflare tunnel compose file | Cloudflare Tunnel 的部署設定，已經被 PR 358 移除。 |
| [284](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/284) | docs: Document the Cookie and CSRF Contract for Logout | 只有登出的規格文件。行為看 PR 286。 |
| [234](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/234) | docs: document start student report | 只有個人報告 API 的規格文件。 |
| [232](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/232) | refactor(backend): remove the leftover topic update code | 只刪除沒用到的程式碼。 |
| [226](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/226) | docs: define by_stage format for AI usage | 只有 AI 用量格式的規格。畫面看 PR 274。 |
| [200](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/200) | docs: change topic setup APIs | 只有 API 規格文件。 |
| [195](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/195) | docs: update API spec | 只有 API 規格文件。 |
| [161](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/161) | fix(workflow): grant actions: read for reusable publish.yml | 只有 CI 權限設定。 |
| [156](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/156) | docs: v0.2 API spec | 只有 v0.2 API 規格文件。 |
| [154](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/154) | ci(frontend): 前端 lint、型別檢查、測試、build (#52) | 只有前端 CI 檢查。 |
| [138](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/138) | fix(backend): align session privacy transactions with entry API | 修正的是匿名設定 API，已經被 PR 197 移除。 |
| [136](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/136) | refactor(backend): consolidate session modules and document errors | 只整理 Session 的程式和 API 文件，行為不變。進入對話看 PR 95。 |
| [132](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/132) | test(backend): clear refresh cookie before override in me test | 只修正一個測試。 |
| [121](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/121) | feat(backend): add student session result API | 對話結果 API 已經被 PR 197 移除，現在由個人報告取代（PR 203）。 |
| [113](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/113) | chore(backend): patch uv and certifi for eMudhra CA advisory | 只更新 uv 和憑證套件版本。 |
| [105](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/105) | ci: remove api-docs bootstrap (#92) | 只整理 API 文件的 CI。 |
| [96](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/96) | feat(backend): add session privacy update API | 匿名分享設定的 API 已經被 PR 197 移除。 |
| [93](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/93) | docs: clarify config.yaml example and super-admin setup | 只有管理員設定的說明文件。 |
| [91](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/91) | feat: publish static OpenAPI docs to GitHub Pages | 把 API 文件發布到 GitHub Pages 的流程。文件本身可以在 http://localhost:8000/docs 看。 |
| [85](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/85) | ci: align codeql-action versions and group dependabot updates | 只有 CI 和 Dependabot 設定。 |
| [84](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/84) | fix(backend): load alembic.ini as utf-8 on windows (#83) | 修正 Windows 讀取 alembic.ini 的編碼，沒有畫面。 |
| [75](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/75) | test(backend): add auth tests for login and related flows | 只有登入相關的測試。功能看 PR 74。 |
| [73](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/73) | ci(backend): add alembic migration alignment check against origin/main branch | 只有 migration 的 CI 檢查。 |
| [49](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/49) | feat: add dev db compose file | 開發用資料庫的 compose 檔。執行 make -C backend db-dev 就是在用它。 |
| [48](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/48) | ci(backend): add backend quality gates | 只有後端 CI 檢查。 |
| [46](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/46) | chore: add repository-wide quality gates and PR automation | 只有 CI、密鑰掃描和自動標籤。 |
| [45](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/45) | chore: split ignore rules and add PR template | 只整理 .gitignore 和 PR 範本。 |
| [44](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/44) | fix: add frontend missing things | 補上前端缺少的工具檔和 Tailwind 設定，沒有自己的畫面。 |
| [42](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/42) | feat(frontend): scaffold frontend | 前端專案骨架，範例登入頁已被 PR 144 取代。 |
| [41](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/41) | Devops init | DevOps 資料夾的初始設定，沒有可操作的功能。 |
| [40](https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/pull/40) | build: 後端 fastapi 改本地開發與新增開發須知 | 只調整本機開發方式和開發須知，沒有新的畫面或 API。 |

另外 67 個是 Dependabot 的套件更新，只有版本號改變：53、54、55、56、78、80、82、89、97、98、99、112、114、120、122、126、127、134、135、137、140、155、157、158、159、160、162、163、164、206、214、215、235、290、291、292、293、294、312、313、314、315、318、321、345、346、347、348、349、350、378、379、380、381、387、401、402、403、404、409、426、443、444、473、474、483、485。
