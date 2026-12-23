import asyncio
import os
import random
from typing import Protocol

import chess
import chess.engine
from fastapi import HTTPException

from .settings import Settings, settings


class OpponentEngine(Protocol):
    async def choose_move(
        self, board: chess.Board, target_rating: int, user_rating: int, game_id: str
    ) -> chess.Move: ...

    async def close(self) -> None: ...


class UciOpponent:
    def __init__(self, config: Settings):
        self.config = config
        self._lock = asyncio.Lock()
        self._transport = None
        self._engine = None

    async def close(self):
        engine, transport = self._engine, self._transport
        self._transport = None
        self._engine = None
        try:
            if engine is not None:
                await asyncio.wait_for(engine.quit(), timeout=2)
        except (TimeoutError, OSError, chess.engine.EngineError):
            pass
        finally:
            if transport is not None:
                transport.close()

    async def _start(self):
        if self._engine is not None:
            return
        command = (
            self.config.maia_command
            if self.config.opponent_engine == "maia3"
            else [self.config.stockfish_path]
        )
        self._transport, self._engine = await chess.engine.popen_uci(
            command, env={**os.environ, "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
        )

    def _options(self, target_rating: int, user_rating: int) -> dict:
        if self.config.opponent_engine == "maia3":
            return {
                "SelfElo": target_rating,
                "OppoElo": user_rating,
                "Temperature": "1.0",
                "TopP": "1.0",
            }
        elo = self._engine.options["UCI_Elo"]
        if not elo.min <= target_rating <= elo.max:
            raise HTTPException(
                422,
                f"Stockfish supports targets {elo.min}–{elo.max}; "
                "choose Maia-3 or change the target",
            )
        return {"UCI_LimitStrength": True, "UCI_Elo": target_rating, "Threads": 1}

    async def choose_move(
        self, board: chess.Board, target_rating: int, user_rating: int, game_id: str
    ) -> chess.Move:
        if board.is_game_over(claim_draw=True):
            raise HTTPException(409, "game is already over")
        started = asyncio.get_running_loop().time()
        try:
            async with asyncio.timeout(self.config.engine_timeout_seconds):
                async with self._lock:
                    try:
                        await self._start()
                        options = self._options(target_rating, user_rating)
                        limit = (
                            chess.engine.Limit(nodes=1)
                            if self.config.opponent_engine == "maia3"
                            else chess.engine.Limit(
                                time=self.config.engine_search_seconds
                            )
                        )
                        result = await self._engine.play(
                            board, limit, game=game_id, options=options
                        )
                        move = result.move
                        if move is None or move not in board.legal_moves:
                            raise chess.engine.EngineError(
                                "engine returned no legal move"
                            )
                    except BaseException:
                        await self.close()
                        raise
        except (OSError, TimeoutError, chess.engine.EngineError, KeyError) as exc:
            raise HTTPException(
                503,
                "opponent engine unavailable; check installation and the pinned model "
                "cache (see AGENTS.md), then retry the opponent",
            ) from exc
        delay = random.uniform(
            self.config.opponent_delay_min,
            max(self.config.opponent_delay_min, self.config.opponent_delay_max),
        )
        await asyncio.sleep(
            max(0, delay - (asyncio.get_running_loop().time() - started))
        )
        return move


opponent: OpponentEngine = UciOpponent(settings)
