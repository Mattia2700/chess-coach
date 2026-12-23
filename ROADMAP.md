# Roadmap — Self-Hosted Color-Aware Chess Coach & Sparring App

Milestones in dependency order. Each milestone ends in a runnable, testable state; later milestones layer coaching intelligence on top of a solid engine-first core (see `GUIDE.md` for architecture rationale).

---

## M0 — Project Skeleton & Tooling

Goal: reproducible dev environment matching the guide's stack.

- [x] Monorepo layout: `backend/` (uv + FastAPI), `frontend/` (Nuxt + Vue), `compose.yaml`
- [x] Backend deps: `fastapi`, `uvicorn`, `python-chess`, `pydantic`, `sqlalchemy` + `asyncpg`
- [x] Devcontainer with Python/Node, dependency installation, and pinned Maia-3 CPU model setup
- [x] PostgreSQL Compose service with persistent volume
- [ ] Download/install Stockfish binary; vendor it into the repo or fetch in Dockerfile
- [ ] Backend/frontend container build assets and Compose services so `docker compose up` starts the full stack with hot reload (currently only PostgreSQL; app servers run separately in the devcontainer)
- [ ] Migration tooling (`alembic`) with initial schema (currently startup `create_all`)
- [x] Backend Ruff lint/import checks and formatting
- [x] Backend unittest suite and frontend `pnpm test` regression-test entrypoint
- [ ] Remaining CI-lite: backend type checking, frontend lint, shared "make test" entrypoint, and automated CI

**Done when:** `docker compose up` serves a health-check endpoint and an empty board page.

---

## M1 — Core Game Engine (Backend Authority)

Goal: backend owns all game state; no chess logic in the browser.

- [x] Game session model (create/join/resume) persisted in PostgreSQL
- [x] Endpoints: `POST /game`, `POST /game/{id}/move`, `POST /game/{id}/undo`, `GET /game/{id}/state` (FEN + legal moves)
- [x] `python-chess` validates every move; illegal moves rejected server-side
- [x] SSE channel for pushing game state (including opponent moves): `GET /game/{id}/events`; initial snapshot, change detection, reconnect snapshots, and heartbeats
- [ ] Publish coach updates on the SSE channel once the coach services exist (M4–M6)
- [x] Game phase detector (opening / middlegame / endgame) — included in REST/SSE state; Lichess-inspired position heuristic: endgame at <7 minor/major pieces; otherwise middlegame at ≤10 minor/major pieces or ≥6 minors off their home rank; otherwise opening. Pawns/kings are excluded; the ≤10-total-piece coaching trigger in M5 is separate.
- [ ] PGN serialization and persistence (FEN + UCI move history are persisted already)

**Done when:** two REST/SSE clients can play a full legal game; PGN is saved.

---

## M2 — Sparring Opponent (Engine Move Selection)

Goal: a beatable-but-stronger human-like opponent (+100 to +200 Elo).

- [x] Serialized UCI worker per backend process behind `asyncio.Lock`; bounded engine waits, shutdown, and retry after failure
- [x] Maia-3 5M CPU opponent behind an `OpponentEngine` interface (replaces original Maia/Lc0 plan for low-rated sparring); pinned code/model, sampled moves, full move history
- [x] Configurable Stockfish fallback adapter using `UCI_Elo` / `UCI_LimitStrength`, with mocked-engine tests and explicit rejection of unsupported targets
- [ ] Stockfish binary installation, real-engine verification, and self-play calibration
- [x] Persisted session rating offset (+100..+200, default +150), with manual target override for easier games
- [x] Public Chess.com/Lichess username lookup (rapid default; blitz/bullet selectable), manual fallback, source/category and rating uncertainty shown in UI
- [x] Think-time shaping so replies feel human (0.8–1.8 seconds including engine work by default)
- [x] UI uses backend engine replies via `POST /game/{id}/opponent`; server validates turns and serializes game mutations; paired sparring undo and retry controls
- [ ] Calibrate beginner difficulty through playtesting; model targets are explicitly approximate, not equivalent to Chess.com/Lichess playing ratings

**Done when:** user plays a full game vs. configured-strength opponent through the API; Elo offset is configurable.

---

## M3 — Playable Frontend

Goal: real board UI wired to the backend.

- [x] Chessground board with server-validated move input; premoves off by default
- [ ] Promotion choice dialog (currently auto-promotes to queen)
- [x] Color selection (White / Black / random) + flip board without changing player ownership
- [x] Session setup: rating source/username/category, manual rating, opponent offset slider, and manual target override
- [ ] Coach mode toggle
- [x] Move history list (UCI notation)
- [ ] PGN view/export
- [x] Undo button with paired sparring undo and engine-failure retry controls
- [x] Check/turn/game-over status display; move input disabled while busy or after game end
- [x] Game phase label sourced from backend state
- [x] Board synchronization without stale-position animation replay; last-move highlights for both sides, including undo/reset
- [ ] Live SSE/EventSource subscription for opponent replies (currently synchronized through REST responses, not WebSocket/SSE)

**Done when:** a user can play a complete sparring game in the browser end-to-end.

---

## M4 — Coach Verifier (Deterministic Analysis Layer)

Goal: all coaching *facts* come from engines/tablebases — never the LLM.

- [ ] Stockfish analysis service: `MultiPV = 3–5`, White-POV centipawns, fixed depth/nodes budget
- [ ] Eval cache keyed by FEN (PostgreSQL)
- [ ] Tactical motif scanner (1-ply reply scan + `python-chess`): hanging pieces, forks, pins, skewers, overloaded defenders
- [ ] Syzygy 3-4-5-man tablebase lookup when `pieces <= 5` (WDL/DTZ)
- [ ] `GET /coach/analyze?fen=` returning structured JSON: `{ eval, top_moves, threats, tablebase }`

**Done when:** analyzer endpoint returns verified PVs + detected motifs for arbitrary positions, with tests on known tactical puzzles.

---

## M5 — Coach Modes (Mode Selection Logic)

Goal: pick the right analysis strategy per phase/color, per `GUIDE.md` §2.

- [ ] `defend_black`: top 1–2 moves with `cp loss < 30`; payload emphasizes White's threat
- [ ] `pressure_white`: top 3–4 moves with `eval >= -0.2`, biased to forcing/human-mistake-prone lines
- [ ] `piece_safety`: pre-move warning when user's pending move hangs material (hook into frontend move intent)
- [ ] `endgame_convert`: triggered on ≤10 pieces (or ≤5 for Syzygy); returns high-level rule + PV
- [ ] Opening phase: local Polyglot/ECO book lookup; optional Lichess explorer subset for rating-band mistake rates

**Done when:** for any position + side-to-move, the backend selects the correct mode and returns the mode-specific verified payload.

---

## M6 — LLM Narrator (Engine-First, LLM-as-Translator)

Goal: natural-language coaching that can only restate verified facts.

- [ ] Ollama service (7B–8B quantized) in compose; OpenAI-compatible gateway as alternative
- [ ] Strict `Pydantic` output schema: `{ threat, recommended_move, plan, avoid }`
- [ ] Prompt builder: FEN + verified PVs + pre-computed threats + active mode → narration
- [ ] Validation guardrail: reject/regenerate if LLM emits a move not in the legal/verified set
- [ ] Coach panel in frontend: threat arrow overlays, plan text, "avoid" warning
- [ ] Fallback: if Ollama is down, render raw verified facts (still useful)

**Done when:** every move produces a coherent, hallucination-free coaching note in the UI.

---

## M7 — Persistence, Review & Mistake Motifs

Goal: the app learns what the user gets wrong.

- [ ] Store PGNs + per-move evals + coach notes
- [ ] Post-game review screen: eval graph, blunder/mistake tagging, re-analysis on demand
- [ ] Mistake motif tracker: aggregate recurring tactical failures (e.g., "missed fork 4x")
- [ ] Optional: export mistakes to chessli2-style spaced-repetition flashcards
- [ ] Game history / resume list

**Done when:** finished games are reviewable and recurring weaknesses are summarized.

---

## M8 — Polish, Packaging & Docs

- [ ] Single `docker compose up` deployment (engines + tablebases + Ollama model pulled on first run or documented)
- [ ] Settings UI (engine paths, model choice, volumes)
- [ ] README: hardware requirements (GPU for Lc0 optional, RAM for tablebases), setup, screenshots
- [x] Basic tests: serialized UCI worker, engine errors/retry/pacing, rating lookup, phase detection, sparring Pydantic validation, REST/SSE contracts, and PostgreSQL persistence/undo; opt-in real Maia-3 integration
- [x] Frontend regression tests: optimistic move synchronization, opponent highlights, failed-move reconciliation, undo/reset, and promotion highlight coordinates
- [ ] Coach tests: mode selection, coaching Pydantic schemas, and analysis/narration API contracts
- [ ] Optional stretch: multi-game sessions, rating estimate tracking over time

**Done when:** a fresh clone + `docker compose up` produces the full working app.

---

## Suggested Build Order (compressed)

1. **M0 + M1** — walking skeleton: board ↔ backend legal-move loop
2. **M2 + M3** — playable sparring game
3. **M4 → M5 → M6** — coach: verified facts → modes → narration
4. **M7 → M8** — review loop + ship it
