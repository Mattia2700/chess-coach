# Project verification

## Containers and image publishing

- This repository uses Git's SHA-256 object format (`git rev-parse --show-object-format`), with 64-character commit IDs. Use `actions/checkout@v6.0.3` or newer; v4 initializes the wrong object format and can fail fetching valid commits with `couldn't find remote ref`. Preserve exact-commit checkout rather than checking out the moving branch tip.

- `docker compose --profile app up -d --build` builds and starts PostgreSQL, the backend, and the frontend at `http://localhost:3000`. Without the `app` profile, Compose still starts only PostgreSQL for the devcontainer. Docker Compose v2 is required.
- `docker compose --profile app config --quiet` validates the Compose configuration. Both Dockerfiles run unit tests during image builds; the backend also runs Ruff. Database/model integration tests are not part of these image checks.
- Both application containers run as non-root users. The Linux amd64 backend image includes PyTorch 2.9.1 with CUDA 12.8 and the pinned Maia model cache. Builds need network access and substantial disk space; runtime engine use does not download weights. The CUDA runtime libraries come from the locked PyTorch/NVIDIA wheels, not a host CUDA toolkit. Review upstream AGPL/code and weight licensing before distributing this image.
- Compose reserves one NVIDIA GPU for the backend and devcontainer. The host must have compatible NVIDIA drivers and the NVIDIA container runtime/toolkit. CUDA 12.8 supports both RTX 3060 and RTX 4060; the NAS driver 580.173.02 is compatible. `nvidia-smi` reporting CUDA 13.0 describes driver capability, not a required container CUDA version. No silent CPU fallback is configured.
- On TrueNAS, make the NVIDIA GPU available to Apps, not isolated/passed through exclusively to a VM. For shell-managed Compose, enable the `app` profile as above. For the TrueNAS Install via YAML UI, use published image names, remove the two `profiles: [app]` and `build:` entries, and use a LAN bind address or an authenticating reverse proxy for frontend access; repository-relative build contexts and shell environment variables are not automatically available there. Preserve the backend NVIDIA device reservation. Use TrueNAS-supported driver/runtime configuration rather than installing host packages manually.
- After deployment, verify GPU compute with `docker compose --profile app exec backend python -c 'import torch; assert torch.cuda.is_available(); print(torch.__version__, torch.version.cuda, torch.cuda.get_device_name(0)); print(torch.ones(1, device="cuda").item())'`. Then play a sparring move in the UI and confirm Maia returns a legal reply to verify real model inference.
- The frontend proxies `/api/**` to `http://backend:8000/**`; Compose sets `NUXT_PUBLIC_API_BASE=/api`. Only the frontend is exposed for app traffic. PostgreSQL and the frontend bind to loopback by default. For remote deployment, use a TLS/authenticating reverse proxy; the application has no authentication. Do not expose it directly to the public internet.
- `APP_PORT` changes the frontend host port. `APP_BIND_ADDRESS` changes its bind address. `POSTGRES_PASSWORD` changes the database password and backend connection string; use a URL-safe value. It does not rotate credentials in an existing `pgdata` volume. Keep the default development password only for local development. Do not delete the volume to change credentials.
- `IMAGE_PREFIX=ghcr.io/mattia2700/chess-coach docker compose --profile app build` builds locally with GHCR image names. After authenticating with `docker login ghcr.io -u Mattia2700` using a classic PAT with `write:packages` at the password prompt, `IMAGE_PREFIX=ghcr.io/mattia2700/chess-coach docker compose --profile app push` publishes the two application images without Actions. Do not put tokens in shell arguments or repository files.
- On the deployment host, set/export `IMAGE_PREFIX=ghcr.io/mattia2700/chess-coach`, then run `docker compose --profile app pull` and `docker compose --profile app up -d --no-build`. Private images require GHCR login with `read:packages`; public images can be pulled anonymously after their package visibility is changed to public. `IMAGE_TAG` defaults to `latest` and can select a published commit SHA instead.
- `.github/workflows/publish-images.yml` automatically builds/publishes on pushes to the default branch and also supports manual runs (`workflow_dispatch`). Branch pushes trigger the workflow, but its publish job is skipped outside the repository's default branch. For manual runs, use Actions → Publish container images → Run workflow on the default branch. It builds/checks each image and publishes a full commit-SHA tag to `ghcr.io/<lowercase-owner>/<repository>-backend` and `-frontend` directly from BuildKit (avoiding a second local copy of the large CUDA image), then promotes both to `latest` only after both builds succeed. It uses the built-in `GITHUB_TOKEN` with package-write permission. It targets Linux amd64. Local builds target the builder's architecture. Tag pushes and pull requests do not trigger this workflow.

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

The default opponent is Maia-3 5M on CUDA with full-precision inference. From `backend/`:

1. `uv sync --extra maia` installs the pinned Maia-3 revision and CUDA 12.8 PyTorch on Linux x86_64. Other platforms retain CPU wheels for dependency resolution, but running Maia there requires explicitly overriding `MAIA_COMMAND` with `--device cpu`; the default command always requests CUDA.
2. `uv run --extra maia maia3-cache --model maia3-5m --revision b6559de2398d7140b985f28fd2c19fb5e47ddabe` downloads the pinned checkpoint into the Hugging Face cache. The model is public; no token is required. Runtime is local-files-only and uses safe tensor checkpoint loading.
3. `uv run --extra maia uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload` starts the backend.

The devcontainer post-create script installs/caches Maia automatically. Maia-3 code is AGPL-3.0; review upstream code/weight licensing before distribution. Do not treat its human-move predictions or rating inputs as calibrated playing Elo, especially for Chess.com beginners.

`OPPONENT_ENGINE=stockfish` enables the alternative adapter; `STOCKFISH_PATH` defaults to `/usr/games/stockfish`. Stockfish is not installed by the devcontainer and this adapter has only mocked-engine tests so far. Unsupported target ratings are rejected, never silently clamped. `MAIA_COMMAND` can override the Maia subprocess argv as a JSON list. `OPPONENT_DELAY_MIN` / `OPPONENT_DELAY_MAX` control response pacing.

Create games with optional `sparring` settings. Without them, existing manual two-player API behavior is preserved. `GET /rating/{chesscom|lichess}/{username}?category=rapid|blitz|bullet` imports a public rating (5-minute bounded cache). Rating lookup failures are explicit; manual input is an alternative, not an automatic substituted rating.

The frontend calls `POST /game/{id}/opponent` after a player move (and to open as White when the human chose Black). This endpoint validates the stored player color and holds a PostgreSQL row lock during engine work/pacing to prevent duplicate moves. It is request-driven, not a durable background job. Failed requests leave the position retryable. Sparring undo removes the human move and engine reply, or just the pending human move after engine failure. The new `sparring_sessions` table is created by existing startup `create_all`; existing `games` columns are unchanged.
