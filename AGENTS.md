# Project verification

Run backend commands from `backend/`:

- `uv run python -m unittest discover` runs backend unit tests without PostgreSQL or model weights; optional integration tests are skipped.
- `RUN_DB_TESTS=1 RUN_ENGINE_TESTS=1 uv run --extra maia python -m unittest discover` also exercises PostgreSQL and real Maia-3. Database integration tests use an outer rolled-back transaction and savepoints, so game rows do not persist. PostgreSQL must be configured via `DATABASE_URL`.
- `uv run ruff check .` checks lint and imports.
- `uv run ruff format --check .` checks formatting.

Run `pnpm build` from `frontend/` to verify the Nuxt production build. The frontend has no test or lint scripts configured.

The backend uses FastAPI, async SQLAlchemy, PostgreSQL, and python-chess. Live database integration requires PostgreSQL configured via `DATABASE_URL`.

Game phase is a position-only, Lichess-inspired heuristic, not an exact reproduction of Lichess: count knights/bishops/rooks/queens across both sides; <7 means endgame, otherwise ≤10 or ≥6 minor pieces off their own home rank means middlegame, otherwise opening. It intentionally ignores move number and recomputes on undo/FEN loading; it is not a monotonic historical phase tracker. The ≤10-total-piece endgame coaching trigger is independent.

The SSE endpoint checks persisted game state every 0.5 seconds with short-lived database sessions. It sends current snapshots rather than a replayable event log, so intermediate states may be coalesced. Coach event publishing is not implemented yet. The frontend currently gets engine replies from the opponent POST response; EventSource integration is still an M3 task.

## Sparring engine setup

The default opponent is Maia-3 5M on CPU. From `backend/`:

1. `uv sync --extra maia` installs the pinned Maia-3 revision and CPU PyTorch, without CUDA packages.
2. `uv run --extra maia maia3-cache --model maia3-5m --revision b6559de2398d7140b985f28fd2c19fb5e47ddabe` downloads the pinned checkpoint into the Hugging Face cache. The model is public; no token is required. Runtime is local-files-only and uses safe tensor checkpoint loading.
3. `uv run --extra maia uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload` starts the backend.

The devcontainer post-create script installs/caches Maia automatically. Maia-3 code is AGPL-3.0; review upstream code/weight licensing before distribution. Do not treat its human-move predictions or rating inputs as calibrated playing Elo, especially for Chess.com beginners.

`OPPONENT_ENGINE=stockfish` enables the alternative adapter; `STOCKFISH_PATH` defaults to `/usr/games/stockfish`. Stockfish is not installed by the devcontainer and this adapter has only mocked-engine tests so far. Unsupported target ratings are rejected, never silently clamped. `MAIA_COMMAND` can override the Maia subprocess argv as a JSON list. `OPPONENT_DELAY_MIN` / `OPPONENT_DELAY_MAX` control response pacing.

Create games with optional `sparring` settings. Without them, existing manual two-player API behavior is preserved. `GET /rating/{chesscom|lichess}/{username}?category=rapid|blitz|bullet` imports a public rating (5-minute bounded cache). Rating lookup failures are explicit; manual input is an alternative, not an automatic substituted rating.

The frontend calls `POST /game/{id}/opponent` after a player move (and to open as White when the human chose Black). This endpoint validates the stored player color and holds a PostgreSQL row lock during engine work/pacing to prevent duplicate moves. It is request-driven, not a durable background job. Failed requests leave the position retryable. Sparring undo removes the human move and engine reply, or just the pending human move after engine failure. The new `sparring_sessions` table is created by existing startup `create_all`; existing `games` columns are unchanged.
