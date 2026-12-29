# Android APK

APK 是一個很薄的殼（[Trusted Web Activity](https://developer.chrome.com/docs/android/trusted-web-activity)），用手機上的 Chrome 全螢幕開啟 `https://squicrates.ntnu.cc`。網站更新後 app 會跟著更新，只有改 `twa-manifest.json`（名稱、圖示、顏色、網址）才要重新打包。

iPhone 不需要安裝檔：用 Safari 開啟網站，選「分享 → 加入主畫面」。

## 簽章金鑰

由專案擁有者保管。金鑰檔和密碼放在 repo 根目錄（`.git/info/exclude` 已排除，不會被 git 追蹤），另外備份到安全的地方，**不要提交**。手機只接受同一把金鑰簽的更新，遺失後使用者必須移除舊的 app 才能裝新版。

```
keytool -genkeypair -keystore squicrates-android.keystore -alias android -keyalg RSA -keysize 4096 -validity 10000
keytool -list -v -keystore squicrates-android.keystore -alias android | grep SHA256:
```

第二行印出的 SHA-256 指紋是公開資訊，要和 `frontend/public/.well-known/assetlinks.json` 裡的一樣。Android 用它確認 app 和網站屬於同一方；不一致時 app 上方會出現網址列。

## 打包

需要 Node.js 和 pnpm 12.6.0（與 CI 相同）。Bubblewrap 第一次執行會詢問是否下載 JDK 17 和 Android SDK。手動打包時圖示從正式站下載，所以要等網站部署後才能打包；CI 打包不受影響，見下方。

1. 確認網站回傳正確的指紋，而且沒有轉址：`curl -i https://squicrates.ntnu.cc/.well-known/assetlinks.json`
2. 更新版本時，把 `twa-manifest.json` 的 `appVersionCode` 加 1，並修改 `appVersion`。
3. 在 `android/` 執行，過程中會詢問金鑰密碼：

	```
	pnpm install --frozen-lockfile --ignore-scripts
		./node_modules/.bin/bubblewrap update --skipVersionUpgrade
	./node_modules/.bin/bubblewrap build --signingKeyPath="../squicrates-android.keystore"
	```

4. 用實機安裝 `app-release-signed.apk`，確認開啟後沒有網址列，再提供給使用者。

切換主機期間網站會回維護中，`assetlinks.json` 也讀不到。不要在這段時間發布，否則第一次開啟的人會看到網址列。

## CI 打包

推送版本 tag（`v1.2.3`）時，release workflow 的 `apk` job 會：

- 版本號取自 tag（`appVersion` = `1.2.3`，`appVersionCode` = `10203`）。
- 圖示和 manifest 用該 tag 的 `frontend/public`，所以不必等網站部署。
- 用金鑰簽章後，檢查簽章指紋和 `assetlinks.json` 相符，不符就失敗。
- 以 artifact `squicrates-apk-<版本>` 上傳 APK（在 Actions 的執行頁面下載）。
- 把 APK 以 `squicrates-<版本>.apk` 和 `squicrates.apk`（同一個檔案，給固定下載連結用）附到該 tag 的 GitHub release，沒有 release 就建立一個。

給使用者的下載連結（固定指向最新版，不需要登入 GitHub）：<https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot/releases/latest/download/squicrates.apk>

第一次使用前，要先在 repo 設定兩個 secret（需要 admin 權限）：

```
base64 < squicrates-android.keystore | tr -d '\n' | gh secret set ANDROID_KEYSTORE_BASE64 -R 11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot
gh secret set ANDROID_KEYSTORE_PASSWORD -R 11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot < squicrates-android.password
```

沒有設定 secret 時，job 會直接失敗並提示。
