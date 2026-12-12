# 路由懶載入驗證

日期：2026-12-12；使用 `npm run build` 的 production 產物。

## 建置比較

| 項目 | 修改前 | 修改後 |
|---|---:|---:|
| 主 JS | 834.84 kB | 314.94 kB |
| 主 JS gzip | 237.97 kB | 100.30 kB |
| 最大 JS chunk | 834.84 kB | 366.50 kB |
| 超過 500 kB 警告 | 有 | 無 |

七個頁面透過 `React.lazy` 分割，共用圖表依賴由 Vite 自動抽出為
`BarChart` chunk（366.50 kB，gzip 105.94 kB），不需額外手動分包。
頁面 chunk 約 6.60～65.02 kB；警告門檻維持預設。

主 JS 並非首頁全部下載量：總覽仍需要圖表。瀏覽器觀察到總覽所需 JS
合計約 713.49 kB（解壓後，較原本減少約 14.5%），帳戶列表約
325.52 kB（減少約 61.0%）。這些數字不含 CSS、API 回應及傳輸標頭，
也不代表實測載入時間；後續導覽可重用已快取的共用 chunk。

## 行為與驗證

- `Layout` 保留導覽列，頁面區域使用既有 `Loading` 作為 Suspense fallback。
- `PageBoundary` 捕捉頁面載入／渲染錯誤；切換路徑會重設 boundary。
- 「重新載入」完整刷新文件，清除 React.lazy 的失敗快取並取得最新資產 URL。
- production preview 中驗證六個主要導覽連結，以及七種頁面路徑
  （含 `/accounts/1`）直接開啟與重新整理。
- 暫時移走報表的建置 chunk，確認顯示錯誤提示且仍能切換至帳戶頁。
  還原 chunk 後，確認按「重新載入」可恢復報表。
- `npm run build` 通過。
