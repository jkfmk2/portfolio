# 前端回歸測試

使用單一 Playwright runner：

- `unit/`：直接測試真正的 API client、錯誤解析、重試策略與報表日期邏輯；
  以替代 `fetch` 控制 HTTP 回應，不啟動瀏覽器。
- `e2e/`：Chromium 操作 production build，交易及轉帳送到真正的 Flask API。
  查詢錯誤及市場更新以 Playwright route 控制回應。

## 執行

前置需求：專案根目錄的 `.venv` 已安裝 `backend/requirements-lock.txt`；
以下指令從 `frontend/` 執行。

```powershell
npm ci
npx playwright install chromium
npm test
```

Windows 沙箱若重新導向 LOCALAPPDATA，Playwright 設定會在預設快取目錄不存在時，
嘗試使用使用者家目錄下既有的 `AppData/Local/ms-playwright` 快取。也可明確設定
`PLAYWRIGHT_BROWSERS_PATH` 指向已安裝對應版本 Chromium 的快取；明確設定優先。

`npm test` 包含 `npm run build`、`npm run test:types` 和完整測試。
前端 TypeScript 及測試程式各自有型別檢查；不將測試程式打包進產品。

前端產物已是最新時，可只跑指定案例：

```powershell
npx playwright test tests/e2e/transactions.spec.ts
npx playwright test --project=api-client
npx playwright test --project=chromium --headed
npm run test:report
```

直接執行 Playwright 不會重建 `dist`，修改產品程式後請先 `npm run build`。
目前共 38 個案例（14 個 API／邏輯測試、24 個瀏覽器流程測試）。
不以自動重跑掩蓋失敗；冷卻測試使用 Playwright clock 推進時間，不實際等候 60 秒。

## 覆蓋

| 測試檔案 | 重點 |
|---|---|
| `unit/api-client.spec.ts` | HTTP 狀態、錯誤碼、驗證細節、中文提示、請求標頭、204、非 JSON 錯誤、網路中斷、取消、Retry-After 秒數／HTTP 日期、4xx 與 5xx 重試策略 |
| `unit/report-range.spec.ts` | 自訂空日期、閏日、反向期間、極端日期與每日／月期間上限 |
| `e2e/transactions.spec.ts` | 有資金帳戶的買入新增及編輯、負數手續費／稅額、驗證失敗保留表單、重新整理後的資料、同幣別／跨幣別轉帳雙腿新增編輯刪除 |
| `e2e/account-transactions.spec.ts` | 帳戶詳情交易預設、交易及資金帳戶相關性、新增編輯刪除、同幣別／跨幣別轉帳、組合篩選、日期驗證及分頁 |
| `e2e/bonds.spec.ts` | 零息債主檔、總面額與百分比報價輸入、編輯還原、價格換算、到期提醒及兌付 |
| `e2e/instruments.spec.ts` | 股票標的資產屬性預設、舊資料編輯、分類修改與地區欄位 |
| `e2e/query-errors.spec.ts` | 有限自動重試、手動重試及等待狀態、失敗與空資料的區別、帳戶／標的／價格／匯率及交易選單失敗、配對轉帳查詢失敗 |
| `e2e/market-update.spec.ts` | 更新成功後重新查詢、60 秒冷卻、429 Retry-After 秒數及日期、5xx 後冷卻、一般 4xx 後解除冷卻 |

## 隔離與維護

- `support/backend.py` 使用自己的 `TestConfig` 與 `TemporaryDirectory`，
  透過 Alembic 初始化測試 DB，不匯入正式 `app.config`，不讀 `.env` 或
  `encrypted-db.path`。測試資料是固定的三個帳戶、一個標的及價格／匯率。
- Playwright 管理服務生命週期，前端用 4174、後端用 5012；兩者都只綁定
  `127.0.0.1`，且 `reuseExistingServer` 關閉。正式開發的 5173／5001 不參與測試。
- 重設端點只註冊於測試後端，需本次測試執行的 token。每個 E2E 案例先確認
  專用 health 回應，再重設資料。使用一個 worker，以避免共用資料庫的重設競爭。
- 測試 Vite proxy 將 API 指向專用後端，並帶入既有允許的本機 Origin。
  本套件測試前端流程；Origin／Host 防護由後端 `test_security.py` 測試。
- 市場更新不呼叫外部行情服務：瀏覽器案例提供受控回應，測試後端也替換行情更新函式。
- 正常結束時暫存 DB 可由 Python 清理；強制終止程序時可能留下作業系統暫存檔，
  內容僅含合成的測試資料。
- `test-results/`、`playwright-report/` 已 gitignore。失敗截圖與 trace 只來自測試資料。
- 新增流程時優先用角色／欄位名稱選取元素，以畫面結果及實際 API 資料驗證；
  不使用固定等待秒數，也不要把測試指向個人資料庫。
