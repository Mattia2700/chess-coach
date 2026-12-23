# Roadmap — Self-Hosted Color-Aware Chess Coach & Sparring App

Milestones in dependency order. Each milestone ends in a runnable, testable state; later milestones layer coaching intelligence on top of a solid engine-first core (see `GUIDE.md` for architecture rationale).

---

## M0 — Project Skeleton & Tooling

Goal: reproducible dev environment matching the guide's stack.

- [ ] Monorepo layout: `backend/` (uv + FastAPI), `frontend/` (Nuxt or Next.js), `docker/` assets, `compose.yaml`
- [ ] Backend deps: `fastapi`, `uvicorn`, `python-chess`, `pydantic`, `sqlalchemy`/`sqlmodel` + `asyncpg`
- [ ] Download/install Stockfish binary; vendor it into the repo or fetch in Dockerfile
- [ ] `docker compose up` starts backend + frontend + PostgreSQL services with hot reload
- [ ] Migration tooling (`alembic`) with initial schema
- [ ] CI-lite: `ruff`/`mypy` for backend, lint for frontend, a "make test" entrypoint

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

**Done when:** two REST/WebSocket clients can play a full legal game; PGN is saved.

---

## M2 — Sparring Opponent (Engine Move Selection)

Goal: a beatable-but-stronger human-like opponent (+100 to +200 Elo).

- [x] Serialized UCI worker per backend process behind `asyncio.Lock`; bounded engine waits, shutdown, and retry after failure
- [x] Maia-3 5M CPU opponent behind an `OpponentEngine` interface (replaces original Maia/Lc0 plan for low-rated sparring); pinned code/model, sampled moves, full move history
- [ ] Stockfish fallback: configurable `UCI_Elo` / `UCI_LimitStrength` adapter implemented; binary installation, real-engine verification, and self-play calibration remain
- [x] Persisted session rating offset (+100..+200, default +150), with manual target override for easier games
- [x] Public Chess.com/Lichess username lookup (rapid default; blitz/bullet selectable), manual fallback, source/category and rating uncertainty shown in UI
- [x] Think-time shaping so replies feel human (0.8–1.8 seconds including engine work by default)
- [x] UI uses backend engine replies via `POST /game/{id}/opponent`; server validates turns and serializes game mutations; paired sparring undo and retry controls
- [ ] Calibrate beginner difficulty through playtesting; model targets are explicitly approximate, not equivalent to Chess.com/Lichess playing ratings

**Done when:** user plays a full game vs. configured-strength opponent through the API; Elo offset is configurable.

---

## M3 — Playable Frontend

Goal: real board UI wired to the backend.

- [ ] Chessground board with move input, promotion dialog, premoves off by default
- [ ] Color selection (play White / Black) + flip board
- [ ] Session screen: opponent strength slider, coach mode toggle
- [ ] Move list / PGN view, undo button, game-over states
- [ ] WebSocket sync for opponent replies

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
- [ ] Basic tests: engine pool, mode selection, Pydantic schema validation, API contract
- [ ] Optional stretch: multi-game sessions, rating estimate tracking over time

**Done when:** a fresh clone + `docker compose up` produces the full working app.

---

## Suggested Build Order (compressed)

1. **M0 + M1** — walking skeleton: board ↔ backend legal-move loop
2. **M2 + M3** — playable sparring game
3. **M4 → M5 → M6** — coach: verified facts → modes → narration
4. **M7 → M8** — review loop + ship it
