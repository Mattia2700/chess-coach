# Project verification

Run backend commands from `backend/`:

- `uv run python -m unittest discover` runs backend unit tests without PostgreSQL.
- `uv run ruff check .` checks lint and imports.
- `uv run ruff format --check .` checks formatting.

Run `pnpm build` from `frontend/` to verify the Nuxt production build. The frontend has no test or lint scripts configured.

The backend uses FastAPI, async SQLAlchemy, PostgreSQL, and python-chess. Live database integration requires PostgreSQL configured via `DATABASE_URL`.

The SSE endpoint checks persisted game state every 0.5 seconds with short-lived database sessions. It sends current snapshots rather than a replayable event log, so intermediate states may be coalesced. Coach event publishing is not implemented yet.
