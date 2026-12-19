# Schema migration maintenance

The application uses Alembic directly through `app/schema.py` and the offline
`schema_tool.py` CLI. Flask-Migrate is unnecessary here: application startup must
reject incompatible schemas, while the migration tool must still be able to open
them. Both use SQLAlchemy's SQLite / SQLCipher dialects.

## Rules

- `0001_baseline` is a frozen copy of the schema before migrations. Never import
  current ORM models into revision files or edit an already-shipped revision.
- Add a revision in `versions/` with a unique `revision`, the prior
  `down_revision`, and explicit Alembic `op` operations in `upgrade()`.
  Maintain a single linear head. A template is in `script.py.mako`.
- Use `op.batch_alter_table` when SQLite needs a table rebuild. Preserve rows,
  constraints, nullable values, numeric scales, and paired transfer identifiers.
- Do not commit, change journal mode, open another database, call external
  services, or perform file operations from a migration. Those operations cannot
  participate in the enclosing rollback.
- Revisions must run on an empty database as well as a populated database. The
  manager reconstructs the expected schema for each revision in an **empty
  in-memory database**; no user data is copied there.
- No generic stamp/downgrade command is exposed. `baseline` first compares all
  schema objects against the reconstructed frozen baseline. Unknown structures
  and revisions require investigation, not a forced version label.
- `upgrade` validates the recorded source schema, runs inside an explicit
  `BEGIN IMMEDIATE`, then validates the resulting schema and integrity before
  committing. SQLCipher uses the same transaction path.
- Keep `app.models` consistent with the latest migration. Test
  `test_fresh_initialization_matches_models_and_is_repeatable` detects drift.

## Verification

From `backend/`:

```powershell
..\.venv\Scripts\python.exe -m pytest tests/test_migrations.py -q
..\.venv\Scripts\python.exe -m pytest -q
```

Migration tests use independent temporary plaintext and SQLCipher files. They
exercise legacy baseline detection, initial schema creation, data preservation,
unknown schemas/revisions, WAL-aware backups, restoring to a new file, startup
checks, and failed DDL/data upgrades.

The shipped head is `0002_bonds`, adding nullable bond metadata without converting
existing quantities or prices. Tests also inject a temporary revision after this
head to exercise version-to-version upgrades and failure recovery.

For a release, stop writers, back up, rehearse against that backup using
`schema_tool.py --database ... [--encrypted]`, and only then run the same steps
against the configured database. The public README documents commands and
restore procedures. Backup destinations must be new files.
