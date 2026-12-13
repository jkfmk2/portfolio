# AGENTS.md

Local-only, single-user portfolio tracker: Flask API + React SPA as two independent apps (no monorepo tooling). Feature and API docs live in `README.md`; this file only covers things an agent would otherwise get wrong.

## Run & verify

- Backend, from `backend/`:
  `..\.venv\Scripts\python.exe -m flask --app run.py run --port 5001 --no-reload`
- Frontend, from `frontend/`: `npm run dev` → http://localhost:5173 (proxies `/api` to `127.0.0.1:5001`).
- Both at once: `.\dev.ps1`.
- Tests, from `backend/`: `..\.venv\Scripts\python.exe -m pytest -q`
  Single test: `..\.venv\Scripts\python.exe -m pytest tests/test_portfolio.py::test_sell_realizes_pnl -q`
- Frontend: `npm test` builds production assets, type-checks tests, and runs Playwright API/logic + Chromium E2E tests. First install Chromium with `npx playwright install chromium`. The suite uses temporary SQLite data and dedicated ports 4174/5012; never point it at personal data. See `frontend/tests/README.md`. `npm run build` remains the build-only check; there is no linter.
- Use `--no-reload` for background Flask runs; the reloader starts a child process that otherwise keeps port 5001 busy.

## Critical gotchas

- **Explicit Alembic migrations.** Normal `create_app()` only checks schema/version and never creates or upgrades tables. From `backend/`, use `schema_tool.py init` for new databases; existing unversioned databases need `backup`, checked `baseline`, then `upgrade`. Unknown schemas must not be stamped. Never use `reset-db` to upgrade user data. See `backend/migrations/README.md`; keep revisions independent of current models. Tests opt into initialization with `create_app(TestConfig, initialize=True)` on temporary databases.
- **Positions are never stored.** `app/services/portfolio.py` recomputes quantity, moving-average cost, realized/unrealized P&L and per-account cash from the `transactions` ledger. Change that service, not a holdings table.
- **One cost-basis implementation.** `app/services/positions.py` (`new_state`, `apply_txn`) owns buy/sell/split math. `portfolio.py` (point-in-time valuation) and `reports.py` (period realised P&L) both call it; never re-implement the moving-average formula.
- **Two account roles per transaction.** `account_id` is the securities/holding account; `cash_account_id` (nullable) is the funding/settlement account. Cash flows use `cash_account_id or account_id`, positions use `account_id`. Cash-only transaction types store `cash_account_id = NULL`.
- `app/services/cashflow.py` is the single definition of signed cash flow / net amount. Both `portfolio.py` and `Transaction.to_dict()` use it; do not re-implement the formulas.
- `app/services/reports.py` (`build_income_report`) replays the ledger through `positions.apply_txn`, then filters rows by `trade_date`. It converts every amount with the FX rate on the report's **end date** (matching `build_portfolio`'s `as_of`), so a report ending today reconciles with the dashboard. Periods are bucketed by month with empty months filled in.
- `build_portfolio(as_of, base_currency, account_id=None)` scopes the whole valuation when `account_id` is set; `/api/portfolio/summary?account_id=` and the account-detail page rely on this.
- `register_blueprints()` builds each URL as `/api` + the blueprint's own `url_prefix`. Passing `url_prefix` to `app.register_blueprint` *replaces* the blueprint prefix, so keep the pattern in `app/api/__init__.py`.
- Money is `Numeric`/`Decimal` in SQLAlchemy but `float` in Pydantic schemas and JSON at the API boundary.
- Missing price → valued at average cost; missing FX → rate 1. Both are reported in `summary.warnings`; keep that behavior.
- `app/models.py` owns the asset / account / transaction code→Chinese-label maps served by `/api/meta`.

## Frontend conventions

- All HTTP calls go through `src/lib/api.ts`; React Query hooks live in `src/lib/hooks.ts`.
- After a mutation, invalidate the affected query keys: `["summary"]` for anything touching money, plus the entity list (`["transactions"]`, `["accounts"]`, `["instruments"]`, `["prices"]`, `["fx-rates"]`). Transaction edits/deletes and FX changes must also invalidate `["report"]` (the income report).
- `useSummary(date?, base?, accountId?)` includes the account in its query key; the account-detail page (`/accounts/:id`) uses the third argument.
- `tsconfig` is strict: `noUnusedLocals`, `noUnusedParameters`, `verbatimModuleSyntax` (use `import type`), `erasableSyntaxOnly` (no enums/namespaces). `npm run build` fails on unused imports.
- Tailwind v4: no `tailwind.config`; theme is in `src/index.css` (`@import "tailwindcss"` + `@theme`).
- Shared primitives (Card, Button, Input, Select, Modal, Badge) live in `src/components/ui.tsx`; reuse them instead of adding a UI library.

## Data & demo

- DB: `backend/data/app.db` by default (SQLite, gitignored); encrypted configuration may select another file. From `backend/`, `schema_tool.py backup <new-path>` backs up the configured database including committed WAL and preserves encryption.
- `flask seed-demo` loads demo accounts/instruments/transactions/prices/FX, but refuses if any account already exists.
- `flask reset-db` drops and recreates all tables.
- CORS is open and there is no auth; this is intentionally local-only. Do not expose the API publicly without adding auth.

## Environment

- Windows + PowerShell. The virtualenv is at the repo root (`.venv`); the commands above assume cwd is `backend/` or `frontend/`.
- Git repository on branch `main`; DB, `.venv`, `node_modules`, `dist` are ignored.
