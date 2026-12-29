# Demo 課程匯入

在已設定 backend/.env（APP_ENV=development）、已安裝套件且已完成 migration 的本機開發環境，從 backend 執行：

```powershell
uv run --locked python -m scripts.demo_backup
```

預設讀取 demo_topics.json。加上 --check 只檢查清單。也可指定其他 JSON 路徑。預設沿用開發 seed 的 auth 初始化，補建缺少的測試帳號，既有帳號沿用原密碼。新建的教師 dev-teacher、學生 dev-student 使用開發 seed 預設密碼 password1。若指定 --teacher 和 --student 為其他帳號，請先建立對應帳號。

匯入後啟動前後端，確認校園議題 2 題、道德與標準 3 題、AI 與社會 3 題。重跑會保留已發布的同 ID 活動。後兩門課名為暫名，部分內容依截圖補寫，正式展示前請確認題目規則。學生可讀取開場，實際 AI 回覆需要課程教師設定 OpenRouter 金鑰。
