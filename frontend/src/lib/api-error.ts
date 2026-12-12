const MESSAGES: Record<string, string> = {
  validation_error: "輸入資料不正確，請檢查欄位內容。",
  forbidden_origin: "請從允許的本機網址開啟此應用程式。",
  missing_request_header: "請求缺少必要標頭，請重新整理頁面。",
  invalid_date: "請填寫有效的 YYYY-MM-DD 日期，不可留空。",
  invalid_date_range: "開始日期不可晚於結束日期。",
  invalid_range: "開始日期不可晚於結束日期。",
  invalid_interval: "請選擇日、週或月。",
  date_range_too_large: "查詢期間過長，請縮短期間；淨值走勢也可改用週或月。",
  reports_busy: "報表服務忙碌中，請稍後重試。",
  market_update_cooldown: "市場資料更新仍在冷卻中，請等待倒數結束。",
  market_update_in_progress: "市場資料正在更新，請稍後重試。",
  account_not_found: "找不到帳戶，請重新載入。",
  cash_account_not_found: "找不到資金帳戶，請重新選擇。",
  instrument_not_found: "找不到標的，請重新載入。",
  transaction_not_found: "找不到交易，請重新載入。",
  transfer_group_not_found: "找不到配對轉帳，請重新載入。",
  price_not_found: "找不到價格紀錄，請重新載入。",
  fx_rate_not_found: "找不到匯率紀錄，請重新載入。",
  instrument_already_exists: "此標的已存在。",
  instrument_has_transactions: "此標的已有交易，無法刪除。",
  account_has_transactions: "此帳戶已有交易，無法刪除。",
  same_account: "轉出與轉入帳戶不可相同。",
  to_amount_required: "跨幣別轉帳須填寫轉入金額。",
  instrument_required_for_trade: "此交易類型必須選擇標的。",
  transfer_type_immutable: "配對轉帳不能變更交易類型。",
  transfer_fields_invalid: "配對轉帳不可指定標的或額外資金帳戶。",
};

const FIELD_LABELS: Record<string, string> = {
  quantity: "數量", price: "成交單價", gross_amount: "金額",
  fee: "手續費", tax: "稅額", fx_rate: "交易匯率",
  amount: "轉出金額", to_amount: "轉入金額",
};

function validationHint(details: unknown): string | undefined {
  if (!Array.isArray(details)) return undefined;
  for (const detail of details) {
    if (!detail || typeof detail !== "object") continue;
    // Business-rule validators provide Chinese explanations; retain the generic
    // message for unrelated schemas and never display the submitted input.
    if (typeof detail.msg === "string" && /[\u3400-\u9fff]/.test(detail.msg)) {
      return detail.msg.replace(/^Value error, /, "");
    }
    const field = Array.isArray(detail.loc) ? detail.loc.at(-1) : undefined;
    if (typeof field === "string" && FIELD_LABELS[field]) {
      return `${FIELD_LABELS[field]}無效或超出允許範圍，請檢查數值。`;
    }
  }
  return undefined;
}

export function parseRetryAfter(value: string | null, now = Date.now()): number | undefined {
  if (!value?.trim()) return undefined;
  if (/^\d+$/.test(value.trim())) {
    const seconds = Number(value);
    return Number.isFinite(seconds) ? seconds : undefined;
  }
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? Math.max(0, Math.ceil((timestamp - now) / 1000)) : undefined;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  readonly details: unknown;
  readonly retryAfter: number | undefined;

  constructor(status: number, code?: string, details?: unknown, retryAfter?: number) {
    const fallback = status === 413 ? "送出的資料過大，請減少內容。"
      : status === 429 ? "請求過於頻繁，請稍後再試。"
      : status >= 500 ? "伺服器暫時無法處理請求，請稍後重試。"
      : `請求失敗（HTTP ${status}），請檢查輸入或重新載入。`;
    super((code === "validation_error" && validationHint(details))
      || (code && MESSAGES[code]) || fallback);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.retryAfter = retryAfter;
  }
}

export function shouldRetryQuery(failureCount: number, error: Error): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false;
  return failureCount < 1;
}
