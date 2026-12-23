# Self-Hosted Color-Aware Chess Coach & Sparring App

A local-first, Dockerized web application for sparring against a rating-calibrated opponent (+100 to +200 Elo) with real-time, color-aware coaching. Built on an **engine-first, LLM-as-translator** architecture so the system never hallucinates illegal moves or fake tactics.

---

## 1. Existing Tools & Gap Analysis

No single turnkey self-hosted app covers every requirement out of the box, though a few open-source tools come close:

- **ChessRiddle Studio** *(local-first desktop, open source)*: Closest match. Supports Stockfish, Maia human-like sparring, repertoire gap analysis, endgame drills, and an AI Coach mode. Not a Dockerized web service.
- **PrestonYadegar/chess-coach** *(self-hostable web app)*: Stockfish + Ollama post-game review and drill loop. Lacks a live opening repertoire/sparring builder.
- **chessli2** *(local Gradio)*: Good side pipeline for turning recurring mistakes into spaced-repetition flashcards.
- **Classic GUIs (En Croissant, Nibbler, Lucas Chess, Scid vs. PC)**: Strong local engine/tablebase support, but no natural-language coaching.

**Core gap:** Combining *human-like sparring* + *color-asymmetric opening coaching* + *deterministic piece-safety alerts* + *endgame conversion plans* in one self-hosted web UI.

---

## 2. Core Coaching Modes

| Mode | Trigger | Engine Selection Logic | Coach Narrative Focus |
| :--- | :--- | :--- | :--- |
| **`defend_black`** | Playing Black (Opening) | Top 1–2 Stockfish moves with minimal eval loss (`cp loss < 30`) | What White threatens, which square/file is targeted, and how the move neutralizes it. |
| **`pressure_white`** | Playing White (Opening) | Top 3–4 viable moves (`eval >= -0.2`), biasing toward forcing lines or high human mistake rates | The practical imbalance created and the common blunder Black might make. |
| **`piece_safety`** | Any phase (pre-move / on-demand) | 1-ply opponent reply scan + Stockfish `MultiPV` | Direct tactical alert (hanging pieces, forks, pins, overloaded defenders). |
| **`endgame_convert`** | Simplified position (≤ 10 pieces, or ≤ 5 for Syzygy) | Syzygy `WDL`/`DTZ` or deep Stockfish PV | High-level closing rule (cut off the king, push the passed pawn, trade rooks). |

---

## 3. Recommended Tech Stack

- **Backend / Orchestrator:** **Python** (`FastAPI` + `python-chess`) — best fit because the backend is I/O-bound orchestration while C++/GPU engines do the heavy math.
- **Sparring Opponent:** **Maia** weights via **Lc0** for human-like play (fallback: Stockfish with `UCI_Elo` / `LimitStrength` for CPU-only simplicity).
- **Verification Engine:** **Stockfish** (`MultiPV = 3–5`) serialized behind an `asyncio.Lock` or dedicated worker pool.
- **Endgame Oracle:** **Syzygy 3-4-5-man tablebases** (~1 GB local disk) queried via `python-chess`.
- **Opening Data:** Local **Polyglot/ECO** book + optional Lichess Opening Explorer subset (for rating-band mistake rates).
- **Narrator (Coach Layer):** Local **Ollama** (7B–8B quantized model like `qwen2.5` or `llama3.1`) or OpenAI-compatible gateway, constrained to strict JSON (`Pydantic`).
- **Frontend:** `Nuxt` / `Vue` (or `Next.js` + `Tailwind`) with **`chessground`** for board UI and threat arrows.
- **Persistence:** `SQLite` (or `PostgreSQL`) for PGNs, session settings, mistake motifs, and cached evals.

---

## 4. Architecture & Data Flow

```text
[ Browser: chessground UI + Coach Mode Toggle ]
                    │  REST / WebSocket (move, hint, undo, mode)
                    ▼
[ FastAPI Backend + python-chess (State Authority) ]
   ├──► 1. Game Phase Detector (Opening / Middlegame / Endgame)
   ├──► 2. Opponent Turn: Lc0/Maia (Elo + 100–200) ──► Legal Move
   ├──► 3. Coach Verifier:
   │       ├── Stockfish (MultiPV=4, White-POV centipawns)
   │       ├── Tactical Motif Scanner (hanging pieces, forks, pins)
   │       └── Syzygy Tablebase (if pieces <= 5)
   └──► 4. LLM Narrator (Ollama / Local Model)
           Input:  FEN + Verified PVs + Pre-computed Threats + Coach Mode
           Output: Strict JSON { threat, recommended_move, plan, avoid }