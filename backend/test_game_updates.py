import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import chess
from fastapi import HTTPException

from backend.main import detect_phase, game_events, stream_game_states, to_state
from backend.models import Game, GameStatus
from backend.schemas import GamePhase


def make_state(fen=chess.STARTING_FEN):
    now = datetime.now(timezone.utc)
    return to_state(
        Game(
            id="test-game",
            initial_fen=fen,
            fen=fen,
            moves=[],
            status=GameStatus.ACTIVE,
            created_at=now,
            updated_at=now,
        )
    )


class PhaseTests(unittest.TestCase):
    def test_opening(self):
        self.assertEqual(detect_phase(chess.Board()), GamePhase.OPENING)

    def test_move_boundary(self):
        board = chess.Board()
        board.fullmove_number = 10
        self.assertEqual(detect_phase(board), GamePhase.OPENING)
        board.fullmove_number = 11
        self.assertEqual(detect_phase(board), GamePhase.MIDDLEGAME)

    def test_early_material_loss(self):
        board = chess.Board()
        board.remove_piece_at(chess.D1)
        board.remove_piece_at(chess.D8)
        self.assertEqual(detect_phase(board), GamePhase.MIDDLEGAME)

    def test_endgame_overrides_move_number(self):
        board = chess.Board("8/8/8/8/8/2k5/8/K7 w - - 0 1")
        self.assertEqual(detect_phase(board), GamePhase.ENDGAME)

    def test_piece_boundary(self):
        board = chess.Board()
        for square in list(board.piece_map())[:22]:
            board.remove_piece_at(square)
        self.assertEqual(detect_phase(board), GamePhase.ENDGAME)
        board.set_piece_at(chess.H8, chess.Piece(chess.QUEEN, chess.BLACK))
        self.assertEqual(detect_phase(board), GamePhase.MIDDLEGAME)

    def test_state_includes_phase(self):
        self.assertEqual(make_state().phase, GamePhase.OPENING)


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_initial_state_and_changes(self):
        initial = make_state()
        board = chess.Board()
        board.push_uci("e2e4")
        changed = make_state(board.fen())
        stream = stream_game_states(initial)
        first = await anext(stream)
        self.assertIn("event: state\n", first)
        self.assertIn(initial.model_dump_json(), first)
        with (
            patch("backend.main.load_state", AsyncMock(side_effect=[initial, changed])),
            patch("backend.main.asyncio.sleep", AsyncMock()),
        ):
            update = await anext(stream)
        self.assertIn(changed.model_dump_json(), update)
        await stream.aclose()

    async def test_heartbeat_for_unchanged_state(self):
        state = make_state()
        stream = stream_game_states(state)
        await anext(stream)
        with (
            patch("backend.main.load_state", AsyncMock(return_value=state)),
            patch("backend.main.asyncio.sleep", AsyncMock()),
        ):
            self.assertEqual(await anext(stream), ": keep-alive\n\n")
        await stream.aclose()

    async def test_missing_game_is_404_before_streaming(self):
        with patch(
            "backend.main.load_state", AsyncMock(side_effect=HTTPException(404))
        ):
            with self.assertRaises(HTTPException) as caught:
                await game_events("missing")
        self.assertEqual(caught.exception.status_code, 404)

    async def test_reconnection_starts_with_current_snapshot(self):
        board = chess.Board()
        board.push_uci("d2d4")
        state = make_state(board.fen())
        with patch("backend.main.load_state", AsyncMock(return_value=state)):
            response = await game_events(state.id)
        self.assertEqual(response.media_type, "text/event-stream")
        self.assertEqual(response.headers["x-accel-buffering"], "no")
        self.assertIn(state.model_dump_json(), await anext(response.body_iterator))
        await response.body_iterator.aclose()


if __name__ == "__main__":
    unittest.main()
