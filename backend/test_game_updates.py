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

    def test_move_number_alone_does_not_end_opening(self):
        board = chess.Board()
        board.fullmove_number = 50
        self.assertEqual(detect_phase(board), GamePhase.OPENING)

    def test_exchange_boundary(self):
        board = chess.Board()
        for square in (chess.B1, chess.B8, chess.C1):
            board.remove_piece_at(square)
        self.assertEqual(detect_phase(board), GamePhase.OPENING)
        board.remove_piece_at(chess.C8)
        self.assertEqual(detect_phase(board), GamePhase.MIDDLEGAME)

    def test_development_boundary_and_undo(self):
        board = chess.Board()
        for move in ("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "Nc3", "Nf6"):
            board.push_san(move)
        self.assertEqual(detect_phase(board), GamePhase.MIDDLEGAME)
        board.pop()
        self.assertEqual(detect_phase(board), GamePhase.OPENING)

    def test_queen_trade_alone_does_not_end_opening(self):
        board = chess.Board()
        board.remove_piece_at(chess.D1)
        board.remove_piece_at(chess.D8)
        self.assertEqual(detect_phase(board), GamePhase.OPENING)

    def test_endgame_with_many_pawns(self):
        board = chess.Board("4k3/pppppppp/8/8/8/8/PPPPPPPP/4K3 w - - 0 1")
        self.assertTrue(board.is_valid())
        self.assertGreater(len(board.piece_map()), 10)
        self.assertEqual(detect_phase(board), GamePhase.ENDGAME)

    def test_non_pawn_piece_boundary(self):
        board = chess.Board()
        for square in (
            chess.B1,
            chess.C1,
            chess.D1,
            chess.F1,
            chess.B8,
            chess.C8,
            chess.D8,
        ):
            board.remove_piece_at(square)
        self.assertEqual(detect_phase(board), GamePhase.MIDDLEGAME)
        board.remove_piece_at(chess.F8)
        self.assertEqual(detect_phase(board), GamePhase.ENDGAME)

    def test_kings_and_pawns_do_not_affect_piece_threshold(self):
        board = chess.Board("4k3/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w - - 0 1")
        self.assertEqual(detect_phase(board), GamePhase.MIDDLEGAME)

    def test_fen_roundtrip_preserves_phase(self):
        board = chess.Board()
        for move in ("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "Nc3", "Nf6"):
            board.push_san(move)
        self.assertEqual(make_state(board.fen()).phase, GamePhase.MIDDLEGAME)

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
