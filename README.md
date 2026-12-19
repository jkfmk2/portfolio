# 資產管理 Portfolio Tracker

個人自用的多幣別資產管理 MVP。以**交易流水帳**為核心，自動推算持倉、成本、損益與現金，支援股票、ETF、債券、現金，涵蓋台股／美股與多幣別換算。

## 已實作功能

- 帳戶管理：證券戶、銀行戶、現金帳戶（各自帶幣別），可新增與編輯名稱、類型、幣別、券商、備註及啟用狀態
- 標的主檔：股票 / ETF / 債券 / 現金；債券可記錄票息、到期日、面額、信用評等，並可編輯基本資料與債券／現金欄位
- 交易流水帳：買入、賣出、到期兌付、股利、利息、存入、提出、手續費、稅費、轉入轉出、股票分割；利息直接填金額，不需選標的或資金帳戶，股利保留標的並填金額
- 轉帳：交易頁與帳戶詳情頁「轉帳」一次建立 `transfer_out` + `transfer_in` 兩筆，同幣別金額相同，跨幣別須指定換匯後的轉入金額；編輯任一筆會同時帶出兩筆並可一起修改，刪除任一筆會同時刪除兩筆
- 交易編輯：列表可直接修改任一筆交易，持倉與損益即時重算
- 資金帳戶：一筆交易可指定不同的證券帳戶與資金帳戶（交割戶），現金流記在資金帳戶
- 費用顯示：交易列表顯示成交金額、手續費、稅費與淨收付
- 帳戶詳情：點進任一帳戶查看該帳戶的持倉、現金、損益與相關交易；可直接新增、編輯、刪除交易及轉帳，新增預設目前帳戶（轉帳預設為轉出帳戶）。相關交易包含證券及資金帳戶角色，可依日期區間、交易類型及標的篩選，每頁 50 筆，篩選只影響交易列表。非基準幣別帳戶另顯示原幣金額
- 持倉計算：移動平均成本、已實現／未實現損益、投資報酬率
- 收益報表：已實現損益與股息／利息的月報表、年報表與自訂期間，可依帳戶篩選
- IRR 報表：以總資產計算年、月與自訂期間的年化內部報酬率（XIRR），並顯示自首次投入以來 IRR
- 淨值走勢：報表頁以日／週／月呈現總資產變化，預設近一年，並標示期間增減（含存提款，不等於損益）
- 多幣別：以 TWD 為基準幣別，自動用匯率換算
- 資產配置：依資產屬性（股票／債券／現金／其他）、股票地區、曝險幣別、帳戶統計；股票及 ETF 可個別指定資產屬性（預設為股票），股票型部位可指定全球型／美國／台灣等地區，跨境 ETF 可指定曝險幣別
- 市場資料：一鍵自動更新最近交易日價格與匯率（同日期自動覆蓋）
- 歷史回補：CLI 一次補齊每日收盤價與歷史匯率，讓 `?date=` 回溯估值生效（只補缺漏，手動值不覆蓋）
- 提醒：缺價格或匯率時會標示並以成本／1 換算
- 零息國庫券：CUSIP、百分比報價與總面額輸入、到期提醒及兌付；到期損益列入已實現損益，避免重複計息

### 零息美國國庫券（T-Bill）

1. 新增「債券」標的，種類選「零息國庫券」，設定 USD、到期日及每單位面額
   （例如 1,000）。報價方式選「面額百分比」，CUSIP 與 ISIN 分開填寫。
2. 買入／賣出輸入「交易總面額」和「成交報價（每 100 面額）」。
   面額 10,000、報價 98.595139，會記為 10 單位 × USD 985.95139，
   成交金額 USD 9,859.5139。費用、稅額另外填寫。
3. 設定頁的價格輸入同樣接受百分比報價。例如 98.774583 換算為每單位
   USD 987.74583。價格列表仍明確顯示每單位實際價格；債券行情手動維護。
4. 總覽與帳戶詳情顯示持有面額、百分比成本／報價、到期日及預計到期損益。
   30 天內到期會提示；到期後點「登錄兌付」，確認實際入帳日、收款帳戶和費稅。
   到期不會自動移除持倉或增加現金。
5. 「到期兌付」按面額收回，可登錄部分兌付；提前處分使用「賣出」。
   報表將其標示為「債券到期損益」（已實現損益的子分類），不要再新增相同的利息。
   兌付是投資內部現金流，不列入 XIRR 的外部投入／提領。

後端以 Decimal 換算，單價／數量最多六位小數、成交金額四位小數；
總面額若無法精確換算為六位小數數量會拒絕。儲存過交易或價格後，
每單位面額、資產類型與幣別不能變更。修改或刪除債券交易也會驗證後續流水帳，
避免已登錄的賣出／兌付超過持倉。原始發行報價僅供參考，不影響成本。

API 的買賣／兌付可傳 `nominal_amount` + `bond_quote`，後端換算為原有
`quantity`、`price`、`gross_amount`；價格 API 可傳 `bond_quote` 代替 `close`。
新增兌付傳入穩定的 `external_id` 可安全重試同一請求（前端自動產生）。
舊版 API 的每單位數量／實際單價仍適用。

**尚未升級至 `0002_bonds` 的既有資料庫需先備份，並依目前狀態執行 baseline／upgrade。**
遷移保留舊債券的數量、單價與面額，新欄位留空；請確認舊資料的每單位面額後，
再選擇百分比報價方式。付息債的應計利息、配息排程及殖利率計算尚未涵蓋。

## 技術棧

| 層 | 技術 |
|---|---|
| 後端 | Python 3.13 / Flask 3 / SQLAlchemy 2 / Pydantic |
| 資料庫 | SQLite / SQLCipher（選用加密）/ Alembic |
| 前端 | React 19 / TypeScript / Vite / Tailwind CSS v4 |
| 資料 | TanStack Query（快取與失效）、Recharts（圖表） |
| 測試 | pytest / Playwright |

## 專案結構

```
backend/
  app/
    __init__.py          app factory、本機 API 防護、SQLCipher 連線設定
    config.py            設定（DB 路徑、基準幣別）
    models.py            Account / Instrument / Transaction / Price / FxRate
    schemas.py           Pydantic 輸入驗證
    validation.py       共用日期驗證
    resource_limits.py  API 冷卻與併發限制
    services/portfolio.py 持倉、成本、現金、配置與淨值走勢計算核心
    services/positions.py 移動平均成本更新（總覽與報表共用）
    services/reports.py   期間已實現損益與股息／利息報表
    services/irr.py       總資產 XIRR（年／月／自訂期間）
    services/cashflow.py  現金流與淨額規則（API 與計算共用）
    services/bonds.py    債券報價換算與流水帳驗證
    services/market_data.py 市場資料更新與歷史回補
    api/                 REST endpoints
    cli.py               seed-demo / reset-db / update-market / backfill-market
    schema.py            schema 比對與交易式遷移
  tests/test_portfolio.py 回歸測試
  tests/test_reports.py   報表回歸測試
  tests/test_irr.py       IRR 回歸測試
  tests/test_portfolio_history.py 淨值走勢回歸測試
  tests/test_transfers.py 轉帳回歸測試
  tests/config.py       與正式設定隔離的測試配置
  schema_tool.py         init / status / baseline / upgrade / backup
  db_tool.py             加密、啟用、驗證、備份、還原
  migrations/           Alembic 基準與後續版本
  data/app.db            SQLite 資料庫（schema_tool.py init 建立）
frontend/
  src/
    pages/               總覽、交易、標的、帳戶、報表、設定
    components/          Layout、UI、交易表單與共用 TransactionLedger
    lib/                 API client、hooks、格式化、報表期間
  tests/                 API／邏輯測試及 Chromium E2E
dev.ps1                  啟動後端與前端
start-backend.ps1        互動輸入 SQLCipher 密碼並啟動後端
```

## 快速開始

建議使用目前鎖定檔已驗證的 Windows / Python 3.13 環境。Vite 8 需要 Node.js 20.19+（20.x）或 22.12+。

```powershell
# 1. 安裝後端依賴
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-lock.txt

# 2. 安裝前端依賴
cd frontend
npm ci
cd ..

# 3. 初始化全新資料庫（既有資料庫改走下方「資料庫版本與升級」流程）
cd backend
..\.venv\Scripts\python.exe schema_tool.py init

# 4. （選用）載入示範資料，讓畫面有內容
..\.venv\Scripts\python.exe -m flask --app run.py seed-demo
cd ..
```

啟動（兩個終端機）：

```powershell
# 終端機 A：後端 http://127.0.0.1:5001
cd backend
..\.venv\Scripts\python.exe -m flask --app run.py run --port 5001 --no-reload

# 終端機 B：前端 http://localhost:5173
cd frontend
npm run dev
```

未使用加密資料庫時，也可從根目錄執行 `.\dev.ps1` 一次開兩個視窗。若已啟用 SQLCipher，
可從根目錄執行 `.\start-backend.ps1` 互動輸入密碼啟動後端，再於另一終端機執行前端 `npm run dev`。

後端直接執行 `run.py` 時預設不啟用除錯模式；開發時若有需要，可明確使用
`flask --app run.py --debug run --port 5001`。不要在對外開放的服務啟用除錯模式。
`backend/requirements-lock.txt` 鎖定目前 Windows / Python 3.13 測試環境的直接與間接依賴；
更新依賴後應重新產生鎖定檔、執行測試並檢查已知漏洞。

### 資料庫版本與升級

資料庫由 **Alembic** 管理版本，基準為 `0001_baseline`，目前最新版本為 `0002_bonds`，記錄於資料庫內的
`alembic_version`。採用獨立 `schema_tool.py` 管理指令，而非 Flask-Migrate：
即使舊 schema 無法啟動 Flask，仍能離線檢查、備份和升級。

一般啟動只檢查版本及結構，**不再執行 `create_all()`、自動標記或自動升級**。
空白、未標記、落後、未知版本或結構不符的資料庫會拒絕啟動並提示下一步。
所有指令從 `backend/` 執行；操作既有資料前先停止後端、CLI 回補等寫入程序。

#### 既有資料庫首次導入版本管理

```powershell
..\.venv\Scripts\python.exe schema_tool.py status
..\.venv\Scripts\python.exe schema_tool.py backup data\before-baseline-20261213.db
..\.venv\Scripts\python.exe schema_tool.py baseline
..\.venv\Scripts\python.exe schema_tool.py upgrade
..\.venv\Scripts\python.exe schema_tool.py status
```

`baseline` 僅接受與凍結基準 schema 完整相符的未標記資料庫：比對資料表、欄位型別、
可空性、預設值、主鍵、外鍵、唯一約束、索引及其他結構，也檢查資料完整性與外鍵。
符合時只增加 Alembic 版本標記，保留既有交易、帳戶、價格、匯率與設定。
若有缺欄、額外資料表／索引／觸發器或其他差異，指令會拒絕操作並列出不符物件；
需先調查並撰寫對應 migration，不能直接 `stamp head` 或使用 `reset-db` 解決。

#### 後續升級

更新程式和依賴後，停止寫入程序，先 `backup` 到新的檔案，再執行 `upgrade`、
`status`，成功後重新啟動。已是最新版本時重跑 `upgrade` 不會重建資料表。
`init` 只用於全新／空白資料庫；它會建立最新 schema 與基準幣別設定，
不會替既有未標記資料庫補欄位或加版本號。

遷移在明確的 SQLite `BEGIN IMMEDIATE` 交易內執行；DDL、資料修改與版本標記一起
提交，發生錯誤則一起回滾。每次升級前後均檢查 schema 和資料完整性。
仍應保留升級前備份，供資料損毀、磁碟故障或人工修復時還原；不提供破壞性的降版指令。

#### 明文與加密副本演練

不指定 `--database` 時，工具沿用應用程式的資料庫選擇及加密設定；
加密資料庫須先依下節設定 `PORTFOLIO_DB_KEY`。指定檔案則只操作該檔案，
不切換應用程式的資料庫設定。加密檔案另加 `--encrypted`，密碼互動輸入。

```powershell
# 使用實際來源的備份演練；目的檔必須不存在
..\.venv\Scripts\python.exe schema_tool.py backup data\upgrade-rehearsal.db

# 明文副本
..\.venv\Scripts\python.exe schema_tool.py --database data\upgrade-rehearsal.db status
..\.venv\Scripts\python.exe schema_tool.py --database data\upgrade-rehearsal.db baseline
..\.venv\Scripts\python.exe schema_tool.py --database data\upgrade-rehearsal.db upgrade

# 若來源已加密，副本也保持加密，改用以下形式（不要用明文指令）
..\.venv\Scripts\python.exe schema_tool.py --database data\upgrade-rehearsal.db --encrypted status
..\.venv\Scripts\python.exe schema_tool.py --database data\upgrade-rehearsal.db --encrypted baseline
..\.venv\Scripts\python.exe schema_tool.py --database data\upgrade-rehearsal.db --encrypted upgrade
```

只有 `status` 顯示 `legacy` 才需要執行 `baseline`。明文備份使用 SQLite backup API，
加密備份使用 SQLCipher export；兩者都包含已提交的 WAL 資料，拒絕覆寫目的檔。
加密備份與升級不產生明文資料副本。

還原時將升級前備份再次 `backup` 至新的還原檔，檢查 `status` 並核對資料，
不要覆寫仍在使用中的資料庫：

```powershell
# 明文還原；先使用與備份版本相容的程式
..\.venv\Scripts\python.exe schema_tool.py --database data\before-baseline-20261213.db backup data\restored.db
..\.venv\Scripts\python.exe schema_tool.py --database data\restored.db status

# 確認後才切換（未啟用持久加密設定時適用）
$env:DATABASE_URL = "sqlite:///" + (Resolve-Path data\restored.db).Path.Replace("\", "/")
```

未標記的舊備份須重新通過 `baseline` 檢查；落後的版本須 `upgrade` 後才能由新版程式啟動。
加密還原使用下節的 `db_tool.py restore`／`activate`，或以 `--encrypted` 備份成新檔後再
`activate`；原密碼仍適用，持久加密設定優先於 `DATABASE_URL`。

開發 migration 的規則與測試方式見 [`backend/migrations/README.md`](backend/migrations/README.md)。

### 加密現有 SQLite 資料庫

可選用 SQLCipher 加密資料庫。**加密前請先停止所有後端及資料庫寫入程序**，確保資料庫
及 WAL 等檔案已完整備份。以下步驟只建立新的加密副本，不修改或刪除原始資料：

```powershell
cd backend
..\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
..\.venv\Scripts\python.exe db_tool.py encrypt data\app.db data\app-encrypted.db
..\.venv\Scripts\python.exe db_tool.py activate data\app-encrypted.db
```

依提示輸入並確認密碼（不會顯示）。請使用強密碼並安全保存；**忘記密碼將無法復原加密資料**。
啟用後，可從專案根目錄執行 `.\start-backend.ps1`，每次啟動時互動輸入密碼；腳本結束時會還原執行前的密碼環境變數。
也可在 `backend/` 的 PowerShell 視窗手動設定環境變數，再啟動後端：

```powershell
$env:PORTFOLIO_ENCRYPTED_DB = (Resolve-Path data\app-encrypted.db).Path
$password = Read-Host "資料庫密碼" -AsSecureString
$env:PORTFOLIO_DB_KEY = [System.Net.NetworkCredential]::new("", $password).Password
Remove-Variable password
..\.venv\Scripts\python.exe -m flask --app run.py run --port 5001 --no-reload
```

以上變數只對目前 PowerShell 視窗及其子程序有效，關閉視窗後下次須重新設定。
密碼存在程序環境中，不能防範同一使用者下可讀取該程序環境的程式。不要將密碼寫入版本控制。
`activate` 驗證密碼及資料庫完整性後，以原子替換將加密路徑保存至 gitignored 的 `backend/data/encrypted-db.path`，
之後啟動時優先使用此設定，缺少密碼便拒絕啟動，不會退回明文資料庫。
未建立此設定、也未設定 `PORTFOLIO_ENCRYPTED_DB` 時，程式仍使用原本的明文資料庫；設定後如未提供密碼、
檔案不存在或密碼錯誤則不會正常啟動。切換後請確認帳戶、交易與總覽正確，並備份加密檔案。
**原始 `app.db` 與既有 `.bak` 不會自動加密或刪除**；確認加密副本及其備份可用後，
請自行決定如何安全處理這些明文檔案。加密無法保護程式執行時已解鎖的資料。

Flask 使用 `sqlite+pysqlcipher` 時，應用程式明確採用 SQLAlchemy `NullPool`，避免預設的
`SingletonThreadPool` 在多個請求同時執行時關閉仍使用中的連線。加密資料庫的併發讀取已納入回歸測試。

#### 狀態、驗證、備份與還原

以下指令從 `backend/` 執行，密碼均互動輸入，不放在指令參數中：

```powershell
# 檢查持久設定及檔案是否存在（不檢查目前運行中的程序）
..\.venv\Scripts\python.exe db_tool.py status

# 檢查密碼、SQLite 完整性與 SQLCipher 頁面驗證
..\.venv\Scripts\python.exe db_tool.py verify data\app-encrypted.db

# 建立加密備份，沿用來源密碼，完成後自動驗證
..\.venv\Scripts\python.exe db_tool.py backup data\app-encrypted.db data\backup-20261212.db

# 還原成新檔案並驗證，保留備份與目前資料庫
..\.venv\Scripts\python.exe db_tool.py restore data\backup-20261212.db data\restored.db

# 確認還原資料後切換；先停止後端，切換後以相同密碼重新啟動
..\.venv\Scripts\python.exe db_tool.py activate data\restored.db
```

建議在停止寫入後備份。工具使用 SQLCipher 匯出，不是單純複製主檔，因此可包含
已提交於 WAL 的資料；備份／還原結果保持加密，不會產生明文中間副本。
目的檔案已存在時拒絕覆寫。`activate` 可獨立啟用已建立的加密副本，也可切換
至已驗證的還原副本；驗證失敗保留原本設定。操作不會自動刪除來源或舊備份。
請定期演練還原，重新啟動後核對帳戶、交易及總覽；將加密備份另存至獨立媒體。
舊的 `encrypt_db.py ... --activate` 仍支援首次啟用，但若已有持久設定，會在加密前拒絕操作；
已有設定時請使用上述獨立指令。

### 清空資料 / 重置

重置會刪除目前設定資料庫的所有本機資料，重新建立空白資料庫。此操作僅適用於明確需要清空資料的情境，既有資料庫升級使用 `schema_tool.py upgrade`。

```powershell
cd backend
..\.venv\Scripts\python.exe -m flask --app run.py reset-db   # 會要求確認
```

## 計算規則

- **成本基礎**：移動平均法。
- **買入成本** = 數量 × 價格 + 手續費 + 稅費。
- **賣出／兌付已實現損益** = 收取價金 − 手續費 − 稅費 − 平均成本 × 處分數量。
- **報表歸屬**：收益報表以交易日期（`trade_date`）歸屬到月份；無活動月份補 0。買入手續費資本化進成本，不重複列為期間費用。
- **報表匯率**：報表金額以「期間迄日」的匯率換算成基準幣別，與總覽以 `as_of` 換算一致；迄日為今天時可對帳。
- **股息／利息**：明細同時顯示稅前、費稅、稅後，KPI 以稅後為主。
- **報表範圍**：只含已實現損益與股息／利息，另彙總期間手續費與稅費；不含未實現損益變動與現金流摘要。現金類交易不列入收益。
- **IRR 口徑**：XIRR（365 天／年），以所有帳戶的總資產計算，不分帳戶；期初資產（期間開始日前一日估值）視為期初投入，期末資產為迄日估值。
- **IRR 外部現金流**：只含存入、提出；買進、賣出、兌付、股利、利息、手續費與稅費屬組合內部活動，不重複列入。轉入／轉出是帳戶間資金調度，兩腿需同時記錄，也不列入 IRR。
- **IRR 年／月／自訂**：每個年度與月份各自以「期初資產＋期間外部現金流＋期末資產」計算年化 IRR；被截斷的期間標記為「部分」。若現金流不足、期間為單日或無法收斂，IRR 顯示「—」。
- **IRR 資料完整性**：買進若沒有對應的存入紀錄，現金會呈現負值，IRR 可能無法反映真實報酬；建議完整記錄存入／提出。資金若來自外部未追蹤帳戶，請記為「存入」，不要用「轉入」。
- **淨值走勢**：以各取樣日的 `build_portfolio` 估值畫總資產，公式與總覽共用；週／月取該週／月最後一天。期間增減 = 期末 − 期初，包含存入／提出等現金流，**不代表投資損益**；要看報酬率請用 IRR 報表。
- **淨收付**：買入為 `−(成交金額 + 手續費 + 稅費)`；賣出、兌付、股利、利息、存入、轉入為 `成交金額 − 手續費 − 稅費`；提出、轉出、手續費、稅費為 `−(成交金額 + 手續費 + 稅費)`。股票分割無現金流。
- **帳戶歸屬**：`account_id` 是證券／持倉帳戶；`cash_account_id` 是資金帳戶（交割戶），留空代表與證券帳戶相同。持倉記在證券帳戶，現金流記在資金帳戶。
- **現金餘額**：各帳戶所有交易的現金流加總（買入扣款、賣出入帳、股息利息入帳、存提款），依帳戶與幣別分開累計。
- **計價幣別 vs 曝險幣別**：`currency` 是價格、交易與現金使用的計價／交割幣別；`exposure_currency` 是經濟上的貨幣曝險（留空代表相同）。例如 00662 以 TWD 交易與計價，但底層為 USD，因此 `currency=TWD`、`exposure_currency=USD`。估值仍以計價幣別換算，只有「幣別曝險」統計改用曝險幣別。
- **資產屬性**：股票和 ETF 可設定 `asset_class` 為股票、債券、現金或其他，未設定時視為股票；債券及現金類型固定使用其 `asset_type`。資產屬性用於配置統計，標的類型仍決定交易表單及行情更新等行為。
- **股票地區**：`region` 是股票型部位的地區標記（`global|us|tw|jp|eu|cn|em|other`，留空依 `market` 推導：TW→台灣、US→美國、JP→日本、HK→中國、其他→其他）。地區配置只統計有效資產屬性為股票的持倉，分母為這些部位的市值合計。市值型 ETF 依實際曝險設定，例如 00662 為美國、VWRD 為全球型。
- **總覽持倉合併**：總覽「持倉明細」以標的合併跨帳戶部位（數量、市值、成本與損益加總，均價按數量加權），一檔標的一列；帳戶頁與 `holdings` 欄位仍保留逐帳戶部位。
- **轉帳**：`POST /api/transactions/transfer` 在同一筆資料庫交易中建立轉出與轉入兩筆，失敗時兩筆都不會寫入。兩腿以 `transfer_group_id` 配對；前端編輯任一筆時會用 `?transfer_group_id=` 帶出兩腿，並呼叫 `PATCH /api/transactions/transfer/:group_id` 一次更新兩筆（兩邊帳戶、金額、日期與備註都可改）。舊的單筆 `PATCH /api/transactions/:id` 仍會同步日期與備註，同幣別時金額也一起同步，跨幣別則各自保留轉入金額；刪除任一筆會同時刪除兩筆。同幣別時兩腿金額相同；跨幣別時須提供 `to_amount`（換匯後計入轉入帳戶的金額），不會自動套用匯率。轉出／轉入帳戶的幣別決定兩腿的記帳幣別。
- **已實現損益**：即使持倉已全部賣出仍會保留在總覽與帳戶詳情。
- **市值** = 最新價格 × 數量；若該標的尚無價格，暫以平均成本估值並標記。
- **匯率**：`1 單位 base_currency = rate 單位 quote_currency`；若無直接匯率，會自動用反向匯率倒數。
- 資金帳戶幣別與交易幣別不同時，不會自動換匯；現金會以交易幣別記在該資金帳戶。
- **帳戶幣別**：僅做為顯示與交易表單預設；修改帳戶幣別不會改寫既有交易的記帳幣別。

## 主要 API

API 僅供本機使用，Host 限制為 localhost、127.0.0.1 或 [::1]；除 CORS 預檢（`OPTIONS`）外，所有 API 請求都必須帶
`X-Portfolio-Request: 1` 標頭。瀏覽器來源僅允許本機前端
`http://localhost:5173`、`http://127.0.0.1:5173` 與本機後端的 5001 埠；
其他來源會被拒絕。此標頭不是密碼，不能防止本機其他程式存取 API，
也不能取代對外部署所需的登入驗證。

| Method | Path | 說明 |
|---|---|---|
| GET/POST | `/api/accounts` | 帳戶列表 / 新增 |
| GET/PATCH/DELETE | `/api/accounts/:id` | 單一帳戶 / 更新 / 刪除（有交易則阻擋） |
| GET/POST | `/api/instruments` | 標的列表 / 新增 |
| GET/PATCH/DELETE | `/api/instruments/:id` | 單一標的 / 更新 / 刪除 |
| GET/POST | `/api/transactions` | 交易列表（可篩選）/ 新增 |
| POST | `/api/transactions/transfer` | 一次建立轉出＋轉入兩筆（原子操作） |
| PATCH | `/api/transactions/transfer/:group_id` | 一次更新整個轉帳群的兩筆 |
| GET/PATCH/DELETE | `/api/transactions/:id` | 單筆交易 / 更新 / 刪除（轉帳仍會連動） |
| GET | `/api/portfolio/summary` | 總資產、持倉、配置、現金、損益 |
| GET | `/api/portfolio/holdings` | 僅持倉與現金 |
| GET | `/api/portfolio/history` | 每日／週／月總資產走勢 |
| GET | `/api/reports/income` | 期間已實現損益與股息／利息報表 |
| GET | `/api/reports/irr` | 總資產年／月／自訂期間 IRR |
| POST | `/api/market/update` | 抓取最近交易日價格與最新匯率並寫入 |
| GET/POST | `/api/prices` | 價格列表 / 新增或覆蓋 |
| DELETE | `/api/prices/:id` | 刪除價格 |
| GET/POST | `/api/fx-rates` | 匯率列表 / 新增或覆蓋 |
| DELETE | `/api/fx-rates/:id` | 刪除匯率 |
| GET | `/api/meta` | 枚舉值、基準幣別 |
| GET | `/api/health` | 後端健康檢查 |

`/api/portfolio/summary` 支援 `?date=YYYY-MM-DD` 回溯指定日期、`?base=USD` 切換計價幣別、`?account_id=1` 只看單一帳戶。交易列表的 `?account_id=1` 會同時比對證券帳戶與資金帳戶；另有 `?cash_account_id=1` 只看資金帳戶。`allocation_by_class` 依資產屬性（股票／債券／現金／其他）統計：債券、現金標的由 `asset_type` 決定，股票及 ETF 則取標的的 `asset_class`（`stock|bond|cash|other`，未設定視為股票）。`allocation_by_exposure` 依曝險幣別（`exposure_currency`，未設定時同 `currency`）統計；`allocation_by_currency` 與 `totals_by_currency` 仍以計價／交易幣別計算。`allocation_by_region` 只統計資產屬性為股票的持倉（`region`，未設定時依 `market`），`pct` 以股票市值合計（`stock_value`）為分母。`holdings` 為逐帳戶部位，`holdings_aggregated` 為同一標的跨帳戶合併後的部位（供總覽持倉明細使用）。

`/api/portfolio/history` 支援 `?from=YYYY-MM-DD&to=YYYY-MM-DD`（`to` 預設今天）、`?base=USD` 與 `?interval=day|week|month`（預設 `day`）；一律以所有帳戶總資產計算，不支援 `account_id`。省略 `from` 代表從最早交易日開始，比最早交易日更早的 `from` 也會自動調到最早交易日。週／月以該週／月最後一天取樣；日期格式錯誤回 `invalid_date`，`interval` 錯誤回 `invalid_interval`，`from > to` 回 `invalid_date_range`。回傳 `from`、`to`、`base_currency`、`interval`、`points`（`date`、`total_value`、`securities_value`、`cash_value`）與 `warnings`。

交易列表可組合 `account_id`、`cash_account_id`、`instrument_id`、`type`、`transfer_group_id`、`start`、`end` 查詢；`start`／`end` 含起訖日。結果依交易日期及 ID 新到舊排序，回傳 `{ items, total }`，`total` 是篩選後的全部筆數。`limit` 預設 200、上限 1000，`offset` 預設 0。帳戶詳情頁使用每頁 50 筆進行分頁，全部交易頁仍以最多 300 筆顯示。

交易列表、總覽／持倉、歷史走勢及報表的日期查詢參數，以及 JSON 本文中經日期欄位驗證的值，接受有效的 `YYYY-MM-DD` 日曆日期。這些查詢僅在省略有預設值的日期參數時才套用預設，明確傳入空字串會回錯。交易列表的 `start > end`、歷史走勢及報表的 `from > to` 都回 `invalid_date_range`。價格列表另支援 `start` 篩選，現有實作直接以日期欄位比較，建議傳入標準日期格式。

為避免過度耗用資源，歷史走勢的指定期間與實際資料範圍都限制為最多 100 × 366 天，
日取樣最多 10 × 366 天；收益及 IRR 報表最多 100 × 366 天。報表與歷史走勢也拒絕可能造成日期計算溢位的邊界年份。超出限制回
`date_range_too_large`；API 請求本文上限為 1 MiB。同一後端程序不會同時執行兩個
市場更新，重疊請求回 `market_update_in_progress`（429）；此限制不跨程序。
市場更新每次接受請求後有 60 秒冷卻期（包含失敗的更新），期間回
`market_update_cooldown`（429）；歷史走勢與報表共用每個程序最多兩個併發名額，
超額回 `reports_busy`（429）。冷卻與併發回應包含 `Retry-After` 秒數。

`/api/transactions/transfer` 接受 `{ "from_account_id": 1, "to_account_id": 2, "trade_date": "YYYY-MM-DD", "amount": 1000, "to_amount": 30000, "note": "選填" }`；`amount` 必須大於 0，兩帳戶不可相同。同幣別時可省略 `to_amount`；不同幣別時必填，否則回 `to_amount_required`。成功回傳 `{ "transactions": [轉出, 轉入] }`。`PATCH /api/transactions/transfer/:group_id` 接受相同欄位並一次更新兩筆；群組不存在回 `transfer_group_not_found`。交易列表可用 `?transfer_group_id=<group_id>` 取出整個轉帳群。

交易數值規則：

- 買賣數量與單價至少 `0.000001`，金額至少 `0.0001`。未指定買賣金額時仍由數量 × 單價計算，計算結果也會驗證。
- 股利、利息、存提及轉帳金額至少 `0.0001`；現金類交易的數量與單價須為零。
- 股票分割以正數增加股數、負數記錄反向分割，增減股數絕對值至少 `0.000001`；單價、金額、手續費與稅額須為零。
- 手續費與稅額可為負數，以記錄折讓、退稅或沖銷。獨立的手續費／稅費交易可用負金額記錄退費；金額、手續費、稅額至少有一項絕對值達 `0.0001`。
- 轉帳不帶手續費或稅額，需要時另記費用／退費交易。
- 數量與單價絕對值須小於 `10^14`；金額、手續費與稅額絕對值須小於 `10^16`；交易匯率至少 `0.00000001` 且小於 `10^10`。拒絕 NaN／Infinity。小數仍依既有資料庫欄位精度儲存，不要求輸入為整數。
- `PATCH` 會驗證合併後的完整交易，失敗時不寫入部分變更或修改轉帳另一腿。必填欄位不能設為 `null`；不變更時省略欄位，`note`、`external_id` 等選填欄位仍可清空。

數值錯誤回 HTTP 400、`validation_error` 及 `details`；日期錯誤回 HTTP 400、`invalid_date`。報表自訂期間缺少日期、倒置或超過上限時，前端直接顯示提示，不送出查詢。

`/api/reports/income` 支援 `?from=YYYY-MM-DD&to=YYYY-MM-DD`（預設今年 1/1～今天）、`?base=USD` 與 `?account_id=1`；`from > to` 或日期格式錯誤會回 400。回傳 `totals`、逐月 `buckets`、`realized`（已實現損益明細）與 `income`（股息／利息明細），以及缺匯率等 `warnings`。

`/api/reports/irr` 支援 `?from=YYYY-MM-DD&to=YYYY-MM-DD`（預設今年 1/1～今天）與 `?base=USD`；一律以所有帳戶總資產計算，不支援 `account_id`。回傳 `summary`（期間 IRR、期初／期末、投入／提出、損益）、`since_inception`（自首次投入以來 IRR）、`years`、`months`、`flows`（外部現金流明細）與 `warnings`。`irr_pct` 為年化百分點，無法計算時為 `null`。

報表頁「淨值走勢」分頁提供近 1／3／6 月、近 1／3 年、全部與自訂期間，可切換日／週／月粒度；近 3 年與全部預設用月，其餘預設用日。圖表只顯示總資產一條線，KPI 為期初、期末、期間增減與增減幅度。期間增減含存提款，不是投資損益。

### 市場資料自動更新

在設定頁按「立即更新」，或執行：

```powershell
cd backend
..\.venv\Scripts\python.exe -m flask --app run.py update-market
```

更新規則：

- 只處理 `is_active` 且 `asset_type` 為股票及 ETF 的標的；即使資產屬性設為債券、現金或其他，也仍依標的類型更新行情。債券及現金類型與停用標的會跳過。
- 台股上市用 [TWSE OpenAPI](https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL)，上櫃用 [TPEx OpenAPI](https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes)；查不到時會再用 Yahoo Finance 的 `.TW` / `.TWO` 代碼嘗試。
- 其他市場用 Yahoo Finance chart endpoint（非官方來源，可能失效）；倫敦交易所（`exchange = LSE` / `LSE1`）會自動改用 `.L` 代码。
- 匯率用 [Frankfurter](https://frankfurter.dev/) v2，以 `USD` 為基礎抓取使用中的幣別；`TWD → USD` 由反向匯率換算。
- 只抓最近交易日，不補歷史。同日期資料一律覆蓋，`source` 會改成實際來源；原本手動輸入的值也會被覆蓋。
- 單一來源失敗時，其他來源仍會更新，錯誤會顯示在更新結果中。

回傳摘要包含 `prices`（新增／更新／略過／總數）、`fx_rates`（新增／更新／略過／總數）、`errors` 與 `updated_at`。

### 歷史資料回補

回溯估值需要歷史每日價格與匯率。回補只寫入既有 `prices` / `fx_rates` 資料表，**不需 migration，也不改 API 或前端**；完成後 `/api/portfolio/summary?date=YYYY-MM-DD` 就會自動取用對應日期的資料。

```powershell
cd backend

# 預設：資料庫最早交易日期 ～ 今天
..\.venv\Scripts\python.exe -m flask --app run.py backfill-market

# 指定範圍
..\.venv\Scripts\python.exe -m flask --app run.py backfill-market --from 2020-01-01 --to 2026-11-29

# 覆蓋同日期既有資料（預設只補缺漏）
..\.venv\Scripts\python.exe -m flask --app run.py backfill-market --overwrite
```

回補規則：

- 只處理 `is_active` 的股票與 ETF，與「市場資料自動更新」相同。
- 價格統一用 Yahoo Finance chart endpoint 抓 `period1/period2&interval=1d`：台股自動補 `.TW`（上市）／`.TWO`（上櫃），倫敦交易所補 `.L`。
- **分割還原**：Yahoo 的 `close` 是分割調整後價格；回補會讀取 `events.splits`，把分割日**之前**的收盤價乘回分割比例，才能與流水帳的原始股數／成本對帳（例如 AAPL 2020-08-28 帳上買價 501.31，Yahoo 調整後 `close` 約 108，需乘回 4 倍）。分割日當天與之後不調整。
- 匯率用 Frankfurter v2 `/v2/rates?from=&to=&base=USD&quotes=...`，以年切塊逐段抓取；單一年份失敗不影響其他年份。
- 預設**只補缺漏**：同日期已有列（包含手動輸入）一律保留，`source` 不變；只有 `--overwrite` 才會以回補來源覆蓋。可安全重跑補缺口。
- 單一標的或單一年份失敗只記入 `errors` 並繼續，最後統一 commit；失敗時 rollback。
- 輸出摘要含 `from` / `to` / `overwrite`、`prices`、`fx_rates`（各含 `added` / `updated` / `existing` / `skipped` / `total` / `skipped_items`）與 `errors`。

> 注意：Yahoo 與 Frankfurter 都是第三方來源，所得價格／匯率僅供參考；回補時間視啟用標的數量、期間及來源回應而定，中斷後可重新執行補齊缺漏。

## 測試

後端（從專案根目錄開始）：

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
```

後端測試使用 `backend/tests/config.py` 中的隔離設定及暫存資料庫，不依賴正式 `.env`、加密啟用設定或正式密碼。涵蓋交易、資產配置、報表、市場資料、API 防護、加密及 migration。

前端使用 Playwright，包含 API client／日期邏輯測試與 Chromium 端對端流程測試。
先完成後端 `.venv` 及依賴安裝，再從專案根目錄執行：

```powershell
cd frontend
npm ci
npx playwright install chromium
npm test
```

`npm test` 會依序建置正式版、檢查測試程式型別，再執行測試。測試自動啟動
`127.0.0.1:4174` 的前端與 `127.0.0.1:5012` 的專用後端，每次使用新的暫存
SQLite 資料庫、每個瀏覽器案例重建測試資料；不讀取正式 `.env`、加密設定或個人投資資料。
測試連接埠若被占用會直接失敗，不會沿用既有服務。

涵蓋交易新增／編輯／刪除、帳戶詳情頁的交易預設與日期、類型、標的篩選及分頁、同幣別及跨幣別配對轉帳、
股票標的資產屬性、零息債兌付、查詢錯誤與重試、市場更新冷卻、`Retry-After`、API 錯誤資訊及重試策略。市場資料使用固定測試回應。
失敗時會保留截圖和 trace，可用 `npm run test:report` 查看 HTML 報告。
詳細覆蓋範圍與單獨執行方式見 [`frontend/tests/README.md`](frontend/tests/README.md)。

## 建議的下一步

1. **每日排程**：用 Windows 工作排程定時執行 `flask update-market`。
2. **報酬率**：TWR、與基準指數比較（XIRR 已完成）。
3. **債券分析**：YTM、存續期間、到期現金流表。
4. **CSV 匯入匯出**：從券商對帳單批次匯入、備份。
5. **交易複製 / 批次編輯**：快速輸入相似交易。
6. **目標配置**：設定目標比例，計算再平衡建議。
7. **登入與遠端存取**：若要放到雲端或手機存取，需另行設計認證及部署；本機 SQLCipher 資料庫加密已實作。

## 注意事項

- 目前沒有登入機制，設計為本機單人使用。
- Flask 未設定預設 `SECRET_KEY`，目前功能不依賴 session。未來若使用 session 等簽章功能，須先透過環境變數或 `backend/.env` 設定穩定、隨機且保密的 `SECRET_KEY`；不可使用開發預設值。
- 預設資料位於 `backend/data/app.db`，也可能透過環境變數或持久設定使用加密檔案。請用 `schema_tool.py backup` 對目前設定的資料庫備份，涵蓋已提交的 WAL 資料並維持原本的加密狀態。
- 「市場資料自動更新」只抓最近交易日；過去日期若沒有歷史價格，仍會以平均成本估值。需要補歷史時請執行 `flask backfill-market`。
- 資料庫初始化與升級必須明確執行，請依「資料庫版本與升級」章節操作。過舊或未知結構（例如缺少 `cash_account_id`）不會被自動標記；應先備份並建立對應 migration，不能用重置代替升級。
