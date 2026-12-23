# Project verification

Run backend commands from `backend/`:

- `uv run python -m unittest discover` runs backend unit tests without PostgreSQL.
- `uv run ruff check .` checks lint and imports.
- `uv run ruff format --check .` checks formatting.

Run `pnpm build` from `frontend/` to verify the Nuxt production build. The frontend has no test or lint scripts configured.

The backend uses FastAPI, async SQLAlchemy, PostgreSQL, and python-chess. Live database integration requires PostgreSQL configured via `DATABASE_URL`.

Game phase is a position-only, Lichess-inspired heuristic, not an exact reproduction of Lichess: count knights/bishops/rooks/queens across both sides; <7 means endgame, otherwise ≤10 or ≥6 minor pieces off their own home rank means middlegame, otherwise opening. It intentionally ignores move number and recomputes on undo/FEN loading; it is not a monotonic historical phase tracker. The ≤10-total-piece endgame coaching trigger is independent.

The SSE endpoint checks persisted game state every 0.5 seconds with short-lived database sessions. It sends current snapshots rather than a replayable event log, so intermediate states may be coalesced. Coach event publishing is not implemented yet.
