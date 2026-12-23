# Project verification

## Containers and image publishing

- `docker compose --profile app up -d --build` builds and starts PostgreSQL, the backend, and the frontend at `http://localhost:3000`. Without the `app` profile, Compose still starts only PostgreSQL for the devcontainer. Docker Compose v2 is required.
- `docker compose --profile app config --quiet` validates the Compose configuration. Both Dockerfiles run unit tests during image builds; the backend also runs Ruff. Database/model integration tests are not part of these image checks.
- Both application containers run as non-root users. The backend image includes CPU Maia dependencies and the pinned model cache, so builds need network access and substantial disk space; runtime engine use does not download weights. Review upstream AGPL/code and weight licensing before distributing this image.
- The frontend proxies `/api/**` to `http://backend:8000/**`; Compose sets `NUXT_PUBLIC_API_BASE=/api`. Only the frontend is exposed for app traffic. PostgreSQL and the frontend bind to loopback by default. For remote deployment, use a TLS/authenticating reverse proxy; the application has no authentication. Do not expose it directly to the public internet.
- `APP_PORT` changes the frontend host port. `APP_BIND_ADDRESS` changes its bind address. `POSTGRES_PASSWORD` changes the database password and backend connection string; use a URL-safe value. It does not rotate credentials in an existing `pgdata` volume. Keep the default development password only for local development. Do not delete the volume to change credentials.
- `IMAGE_PREFIX=ghcr.io/mattia2700/chess-coach docker compose --profile app build` builds locally with GHCR image names. After authenticating with `docker login ghcr.io -u Mattia2700` using a classic PAT with `write:packages` at the password prompt, `IMAGE_PREFIX=ghcr.io/mattia2700/chess-coach docker compose --profile app push` publishes the two application images without Actions. Do not put tokens in shell arguments or repository files.
- On the deployment host, set/export `IMAGE_PREFIX=ghcr.io/mattia2700/chess-coach`, then run `docker compose --profile app pull` and `docker compose --profile app up -d --no-build`. Private images require GHCR login with `read:packages`; public images can be pulled anonymously after their package visibility is changed to public. `IMAGE_TAG` defaults to `latest` and can select a published commit SHA instead.
- `.github/workflows/publish-images.yml` is manual-only (`workflow_dispatch`) and runs only on the default branch. Once committed/pushed, use Actions → Publish container images → Run workflow. It builds/checks both images before publishing `latest` and full commit-SHA tags to `ghcr.io/<lowercase-owner>/<repository>-backend` and `-frontend`, using the built-in `GITHUB_TOKEN` with package-write permission. It targets Linux amd64. Local builds target the builder's architecture. No workflow runs on push or pull request.

## Local verification

Run backend commands from `backend/`:

- `uv run python -m unittest discover` runs backend unit tests without PostgreSQL or model weights; optional integration tests are skipped.
- `RUN_DB_TESTS=1 RUN_ENGINE_TESTS=1 uv run --extra maia python -m unittest discover` also exercises PostgreSQL and real Maia-3. Database integration tests use an outer rolled-back transaction and savepoints, so game rows do not persist. PostgreSQL must be configured via `DATABASE_URL`.
- `uv run ruff check .` checks lint and imports.
- `uv run ruff format --check .` checks formatting.

From `frontend/`, run `pnpm test` for board-synchronization regression tests and `pnpm build` for the Nuxt production build. Tests use Node's built-in TypeScript support (the devcontainer uses Node 26); no additional test dependency is needed. There is no frontend lint script.

Chessground moves player pieces optimistically before REST confirmation. Busy/legal-move updates must not reapply the previous server FEN. Only send a FEN when the authoritative position needs reconciling with the displayed piece placement; reconcile failed moves when busy clears. Always supply the last confirmed UCI move's source/destination squares for opponent, undo, and resumed-position highlights. Input-control updates must preserve the optimistic move highlight while the server response is pending.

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
