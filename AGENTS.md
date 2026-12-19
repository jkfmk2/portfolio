# AGENTS.md

Local-only, single-user portfolio tracker: Flask API + React SPA as two independent apps (no monorepo tooling). Feature and API docs live in `README.md`; this file only covers things an agent would otherwise get wrong.

## Run & verify

- Backend, from `backend/`:
  `..\.venv\Scripts\python.exe -m flask --app run.py run --port 5001 --no-reload`
- Frontend, from `frontend/`: `npm run dev` → http://localhost:5173 (proxies `/api` to `127.0.0.1:5001`).
- Both at once: `.\dev.ps1`.
- For an activated encrypted database, run `.\start-backend.ps1` from the root to enter the SQLCipher password interactively, and start the frontend separately.
- Tests, from `backend/`: `..\.venv\Scripts\python.exe -m pytest -q`
  Single test: `..\.venv\Scripts\python.exe -m pytest tests/test_portfolio.py::test_sell_realizes_pnl -q`
- Backend tests use `tests/config.py` (`TestConfigBase`) with explicit disposable database URLs. Do not import `app.config.Config` in ordinary test fixtures: it loads production `.env` and encryption settings during collection. Tests should run directly from `backend/` without a real DB password or changes to the real encryption marker.
- Frontend: `npm test` builds production assets, type-checks tests, and runs Playwright API/logic + Chromium E2E tests. First install Chromium with `npx playwright install chromium`. The suite uses temporary SQLite data and dedicated ports 4174/5012; never point it at personal data. See `frontend/tests/README.md`. `npm run build` remains the build-only check; there is no linter.
- Playwright respects `PLAYWRIGHT_BROWSERS_PATH`; on Windows, if redirected `LOCALAPPDATA` has no cache, `playwright.config.ts` falls back to an existing user-home cache. Use the installed matching Chromium revision.
- Use `--no-reload` for background Flask runs; the reloader starts a child process that otherwise keeps port 5001 busy.

## Critical gotchas

- **Explicit Alembic migrations.** Current head: `0002_bonds`. Normal `create_app()` only checks schema/version and never creates or upgrades tables. From `backend/`, use `schema_tool.py init` for new databases; existing unversioned databases need `backup`, checked `baseline`, then `upgrade`. Unknown schemas must not be stamped. Never use `reset-db` to upgrade user data. See `backend/migrations/README.md`; keep shipped revisions frozen and independent of current models. Tests opt into initialization with `create_app(TestConfig, initialize=True)` on temporary databases.
- **Positions are never stored.** `app/services/portfolio.py` recomputes quantity, moving-average cost, realized/unrealized P&L and per-account cash from the `transactions` ledger. Change that service, not a holdings table.
- **One cost-basis implementation.** `app/services/positions.py` (`new_state`, `apply_txn`) owns buy/sell/split/redeem math. `portfolio.py` (point-in-time valuation), `reports.py` (period realised P&L) and `bonds.py` (ledger validation) all call it; never re-implement the moving-average formula.
- **Two account roles per transaction.** `account_id` is the securities/holding account; `cash_account_id` (nullable) is the funding/settlement account. Cash flows use `cash_account_id or account_id`, positions use `account_id`. Cash-only transaction types store `cash_account_id = NULL`.
- **Asset type vs allocation class.** `instrument_asset_class()` in `app/models.py` uses `asset_class` for stocks and ETFs (NULL defaults to `stock`); bonds and cash use `asset_type`. Equity region allocation includes only effective stock-class holdings. Market price updates/backfills still select active stocks and ETFs by `asset_type`, regardless of allocation class.
- `app/services/cashflow.py` is the single definition of signed cash flow / net amount. Both `portfolio.py` and `Transaction.to_dict()` use it; do not re-implement the formulas.
- `app/services/reports.py` (`build_income_report`) replays the ledger through `positions.apply_txn`, then filters rows by `trade_date`. It converts every amount with the FX rate on the report's **end date** (matching `build_portfolio`'s `as_of`), so a report ending today reconciles with the dashboard. Periods are bucketed by month with empty months filled in.
- `build_portfolio(as_of, base_currency, account_id=None)` scopes the whole valuation when `account_id` is set; `/api/portfolio/summary?account_id=` and the account-detail page rely on this.
- `portfolio.ValuationIndex` reuses ledger, prices and FX inputs for historical valuations. Net-worth history and `irr.py` use the same valuation rules as the dashboard. XIRR treats deposits/withdrawals as external flows; trades, paired transfers and redemptions are internal flows. Net-worth changes include deposits/withdrawals.
- **Paired transfers.** `transfer_group_id` links both legs; create, edit and delete must remain atomic. Cross-currency transfers require the actual received amount, without automatic FX conversion.
- **Zero-coupon bonds.** `app/services/bonds.py` owns Decimal normalization from total face amount (`nominal_amount`) and percent quote (`bond_quote`) to per-unit quantity, price and gross amount. Keep legacy per-unit input compatible. Redemption (`redeem`) requires a zero-coupon bond at or after maturity, uses face value, and may be partial. It contributes to realized P&L; do not double-record interest. Maturity alone changes neither cash nor position. Preserve stable redemption `external_id` retry handling, restrictions on changing established instrument fields, full affected-ledger validation on edits/deletes and `serialized_write` transaction protection.
- `register_blueprints()` builds each URL as `/api` + the blueprint's own `url_prefix`. Passing `url_prefix` to `app.register_blueprint` *replaces* the blueprint prefix, so keep the pattern in `app/api/__init__.py`.
- Money is `Numeric`/`Decimal` in SQLAlchemy but `float` in Pydantic schemas and JSON at the API boundary.
- Shared date validation is in `app/validation.py`; for transaction and portfolio/report date queries, only omitted optional dates use defaults. `schemas.py` validates transaction-specific amounts and quantities, while permitting signed fee/tax refunds. PATCH validates the merged transaction. Preserve existing API error codes and frontend date-range checks in `src/lib/report-range.ts` and `TransactionLedger`.
- Missing price → valued at average cost; missing FX → rate 1. Both are reported in `summary.warnings`; keep that behavior.
- `app/models.py` owns the asset / account / transaction code→Chinese-label maps served by `/api/meta`.

## Frontend conventions

- All HTTP calls go through `src/lib/api.ts`; React Query hooks live in `src/lib/hooks.ts`.
- After a mutation, invalidate the affected query keys: `["summary"]` for anything touching money, plus the entity list (`["transactions"]`, `["accounts"]`, `["instruments"]`, `["prices"]`, `["fx-rates"]`). Changes affecting valuation or reporting must also invalidate `["report"]` (income, IRR and net-worth history).
- Pages are lazy-loaded in `App.tsx` using the loading/error boundaries in `Layout` and `PageBoundary`. Preserve recoverable query errors and distinguish errors from empty results, including transaction-form lookups. `src/lib/api-error.ts` owns error parsing, retry policy and `Retry-After` handling; market updates retain cooldown feedback.
- `useSummary(date?, base?, accountId?)` includes the account in its query key; the account-detail page (`/accounts/:id`) uses the third argument.
- `components/TransactionLedger.tsx` is shared by the global transaction page and account detail. The scoped list passes `account_id` (matches either account role) and server-side date/type/instrument filters with `limit=50` and `offset`; filtering never changes the account summary. Preserve `TransactionForm.defaultAccountId` for new transactions and transfers, and initialize edits from the original account roles or paired transfer legs before applying the user's changes. The global list still uses a 300-row limit without pagination.
- `tsconfig` is strict: `noUnusedLocals`, `noUnusedParameters`, `verbatimModuleSyntax` (use `import type`), `erasableSyntaxOnly` (no enums/namespaces). `npm run build` fails on unused imports.
- Tailwind v4: no `tailwind.config`; theme is in `src/index.css` (`@import "tailwindcss"` + `@theme`).
- Shared primitives (Card, Button, Input, Select, Modal, Badge) live in `src/components/ui.tsx`; reuse them instead of adding a UI library.

## Data & demo

- DB: `backend/data/app.db` by default (SQLite, gitignored); encrypted configuration may select another file. From `backend/`, `schema_tool.py backup <new-path>` backs up the configured database including committed WAL and preserves encryption.
- `flask seed-demo` loads demo accounts/instruments/transactions/prices/FX, but refuses if any account already exists.
- `flask reset-db` drops and recreates all tables.
- SQLCipher activation is persisted in gitignored `backend/data/encrypted-db.path`; configured encryption takes priority over the plaintext DB and startup fails without a valid key. Never log or commit passwords. `db_tool.py` supports verified encryption, activation, backup and restore to new files.
- For `sqlite+pysqlcipher`, `create_app()` explicitly uses SQLAlchemy `NullPool` to prevent the default `SingletonThreadPool` from closing an in-use connection during concurrent Flask requests. Preserve this override (including explicit app configs); `tests/test_encryption.py` exercises concurrent API reads against a disposable encrypted database.
- `app/__init__.py` restricts Host and Origin to local development hosts/origins and requires `X-Portfolio-Request: 1` on API requests except OPTIONS. The API client supplies this header. This is cross-site protection; public deployment requires authentication.
- Keep API resource limits in place: 1 MiB request bodies, bounded date ranges and pagination, per-process report/history concurrency, and per-process market-update mutual exclusion and 60-second cooldown. Preserve `Retry-After` responses.

## Environment

- Windows + PowerShell. The virtualenv is at the repo root (`.venv`); the commands above assume cwd is `backend/` or `frontend/`.
- Git repository on branch `main`; DB, `.venv`, `node_modules`, `dist` are ignored.
- `HANDOFF.md` records development progress, completed work, verification results and remaining candidates for future work.
- Check `git status` before edits and preserve existing user changes. The user verifies work before explicitly requesting a commit; do not automatically commit or push.
