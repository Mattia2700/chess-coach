import asyncio
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import chess
import chess.engine
import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from backend.main import (
    apply_move,
    create_game,
    game_board,
    play_move,
    play_opponent,
    to_state,
    undo_move,
)
from backend.models import Game, GameStatus, SparringSession
from backend.opponent import UciOpponent
from backend.ratings import RatingLookup
from backend.schemas import (
    Color,
    CreateGameRequest,
    MoveRequest,
    RatingCategory,
    RatingProvider,
    SparringRequest,
    SparringState,
)
from backend.settings import Settings


def make_game(moves=()):
    now = datetime.now(timezone.utc)
    game = Game(
        id="test-game",
        initial_fen=chess.STARTING_FEN,
        fen=chess.STARTING_FEN,
        moves=[],
        status=GameStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )
    board = game_board(game)
    for move in moves:
        apply_move(game, board, chess.Move.from_uci(move))
    return game


def make_sparring(color=Color.WHITE, target=650):
    config = SparringState(
        player_color=color,
        user_rating=500,
        rating_offset=150,
        target_rating=target,
        engine="maia3",
        warning="Approximate model target",
    )
    return SparringSession(game_id="test-game", settings=config.model_dump(mode="json"))


class SettingsTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_maia_defaults_to_cuda_with_pinned_local_model(self):
        command = Settings().maia_command
        self.assertEqual(command[command.index("--device") + 1], "cuda")
        self.assertIn("--local-files-only", command)
        self.assertIn("b6559de2398d7140b985f28fd2c19fb5e47ddabe", command)

    @patch.dict(
        os.environ, {"MAIA_COMMAND": '["python", "-m", "maia3.uci", "--device", "cpu"]'}
    )
    def test_maia_command_override_is_preserved(self):
        self.assertEqual(
            Settings().maia_command,
            ["python", "-m", "maia3.uci", "--device", "cpu"],
        )


class RatingTests(unittest.IsolatedAsyncioTestCase):
    def mock_api(self, handler):
        client = httpx.AsyncClient
        transport = httpx.MockTransport(handler)
        return patch(
            "backend.ratings.httpx.AsyncClient",
            side_effect=lambda **kwargs: client(transport=transport, **kwargs),
        )

    async def test_chesscom_categories_and_cache(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "chess_rapid": {"last": {"rating": 543, "rd": 73}},
                    "chess_blitz": {"last": {"rating": 498, "rd": 35}},
                },
            )

        lookup = RatingLookup()
        with self.mock_api(handler):
            rapid = await lookup.fetch(
                RatingProvider.CHESSCOM, "mfranz00", RatingCategory.RAPID
            )
            cached = await lookup.fetch(
                RatingProvider.CHESSCOM, "MFRANZ00", RatingCategory.RAPID
            )
            blitz = await lookup.fetch(
                RatingProvider.CHESSCOM, "mfranz00", RatingCategory.BLITZ
            )
        self.assertEqual(rapid.rating, 543)
        self.assertIs(rapid, cached)
        self.assertEqual(blitz.rating, 498)
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0].url.host, "api.chess.com")

    async def test_lichess_provisional(self):
        with self.mock_api(
            lambda _: httpx.Response(
                200,
                json={"perfs": {"rapid": {"rating": 650, "games": 3, "prov": True}}},
            )
        ):
            result = await RatingLookup().fetch(
                RatingProvider.LICHESS, "sample", RatingCategory.RAPID
            )
        self.assertTrue(result.provisional)
        self.assertEqual(result.rating, 650)

    async def test_missing_category_does_not_become_zero(self):
        with self.mock_api(lambda _: httpx.Response(200, json={})):
            with self.assertRaises(HTTPException) as error:
                await RatingLookup().fetch(
                    RatingProvider.CHESSCOM, "sample", RatingCategory.RAPID
                )
        self.assertEqual(error.exception.status_code, 422)

    async def test_errors_and_malformed_responses(self):
        for response, status in (
            (httpx.Response(404), 404),
            (httpx.Response(429), 503),
            (httpx.Response(403), 502),
            (httpx.Response(200, text="not json"), 502),
            (httpx.Response(200, json=[]), 502),
        ):
            with self.subTest(status=status), self.mock_api(lambda _: response):
                with self.assertRaises(HTTPException) as error:
                    await RatingLookup().fetch(
                        RatingProvider.CHESSCOM, "sample", RatingCategory.RAPID
                    )
                self.assertEqual(error.exception.status_code, status)

    async def test_invalid_username_never_makes_request(self):
        with self.mock_api(lambda _: self.fail("unexpected network request")):
            with self.assertRaises(HTTPException):
                await RatingLookup().fetch(
                    RatingProvider.CHESSCOM, "../secrets", RatingCategory.RAPID
                )


class EngineTests(unittest.IsolatedAsyncioTestCase):
    def make_worker(self):
        worker = UciOpponent(Settings(opponent_delay_min=0, opponent_delay_max=0))
        worker._transport = MagicMock()
        worker._engine = AsyncMock()
        worker._engine.play.return_value = chess.engine.PlayResult(
            chess.Move.from_uci("e2e4"), None
        )
        return worker

    async def test_maia_uses_ratings_sampling_and_one_node(self):
        worker = self.make_worker()
        board = chess.Board()
        move = await worker.choose_move(board, 650, 500, "game-1")
        self.assertIn(move, board.legal_moves)
        args, kwargs = worker._engine.play.call_args
        self.assertEqual(args[1].nodes, 1)
        self.assertEqual(kwargs["options"]["SelfElo"], 650)
        self.assertEqual(kwargs["options"]["OppoElo"], 500)
        self.assertEqual(kwargs["options"]["Temperature"], "1.0")
        self.assertEqual(kwargs["game"], "game-1")

    async def test_worker_serializes_searches(self):
        worker = self.make_worker()
        active = 0
        peak = 0

        async def play(*args, **kwargs):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1
            return chess.engine.PlayResult(chess.Move.from_uci("e2e4"), None)

        worker._engine.play.side_effect = play
        await asyncio.gather(
            *(
                worker.choose_move(chess.Board(), rating, 500, str(rating))
                for rating in (600, 650, 700)
            )
        )
        self.assertEqual(peak, 1)

    async def test_illegal_result_closes_engine(self):
        worker = self.make_worker()
        transport = worker._transport
        worker._engine.play.return_value = chess.engine.PlayResult(
            chess.Move.from_uci("e7e5"), None
        )
        with self.assertRaises(HTTPException) as error:
            await worker.choose_move(chess.Board(), 650, 500, "game-1")
        self.assertEqual(error.exception.status_code, 503)
        transport.close.assert_called_once()
        self.assertIsNone(worker._engine)

    async def test_unavailable_engine_is_retryable(self):
        worker = UciOpponent(Settings())
        with patch(
            "backend.opponent.chess.engine.popen_uci",
            AsyncMock(side_effect=FileNotFoundError()),
        ):
            with self.assertRaises(HTTPException) as error:
                await worker.choose_move(chess.Board(), 650, 500, "game-1")
        self.assertEqual(error.exception.status_code, 503)

    async def test_engine_can_restart_after_startup_failure(self):
        worker = UciOpponent(Settings(opponent_delay_min=0, opponent_delay_max=0))
        fake = self.make_worker()
        with patch(
            "backend.opponent.chess.engine.popen_uci",
            AsyncMock(
                side_effect=[FileNotFoundError(), (fake._transport, fake._engine)]
            ),
        ):
            with self.assertRaises(HTTPException):
                await worker.choose_move(chess.Board(), 650, 500, "game-1")
            self.assertEqual(
                await worker.choose_move(chess.Board(), 650, 500, "game-1"),
                chess.Move.from_uci("e2e4"),
            )
        await worker.close()

    async def test_timeout_closes_engine(self):
        worker = self.make_worker()
        worker.config.engine_timeout_seconds = 0.01
        transport = worker._transport

        async def stalled(*args, **kwargs):
            await asyncio.sleep(10)

        worker._engine.play.side_effect = stalled
        with self.assertRaises(HTTPException) as error:
            await worker.choose_move(chess.Board(), 650, 500, "game-1")
        self.assertEqual(error.exception.status_code, 503)
        transport.close.assert_called_once()

    async def test_fast_search_waits_before_reply(self):
        worker = self.make_worker()
        worker.config.opponent_delay_min = 0.8
        worker.config.opponent_delay_max = 0.8
        with patch("backend.opponent.asyncio.sleep", AsyncMock()) as sleep:
            await worker.choose_move(chess.Board(), 650, 500, "game-1")
        delay = sleep.call_args.args[0]
        self.assertGreater(delay, 0)
        self.assertLessEqual(delay, 0.8)
        await worker.close()

    async def test_stockfish_does_not_silently_clamp_low_target(self):
        worker = self.make_worker()
        worker.config.opponent_engine = "stockfish"
        engine = worker._engine
        engine.options = {
            "UCI_Elo": chess.engine.Option("UCI_Elo", "spin", 1320, 1320, 3190, None)
        }
        with self.assertRaises(HTTPException) as error:
            await worker.choose_move(chess.Board(), 650, 500, "game-1")
        self.assertEqual(error.exception.status_code, 422)
        engine.play.assert_not_awaited()

    @unittest.skipUnless(os.getenv("RUN_ENGINE_TESTS"), "requires cached Maia-3 model")
    async def test_real_maia_low_rating_and_black_reply(self):
        worker = UciOpponent(Settings(opponent_delay_min=0, opponent_delay_max=0))
        board = chess.Board()
        try:
            for _ in range(4):
                move = await worker.choose_move(board, 650, 500, "smoke-test")
                self.assertIn(move, board.legal_moves)
                board.push(move)
        finally:
            await worker.close()


class GameSparringTests(unittest.IsolatedAsyncioTestCase):
    def session(self, config):
        session = AsyncMock()
        session.get.return_value = config
        session.add = MagicMock()
        return session

    async def test_server_rejects_human_move_on_engine_turn(self):
        game = make_game(["e2e4"])
        with patch("backend.main.get_game", AsyncMock(return_value=game)):
            with self.assertRaises(HTTPException) as error:
                await play_move(
                    game.id, MoveRequest(move="e7e5"), self.session(make_sparring())
                )
        self.assertEqual(error.exception.status_code, 409)

    async def test_null_move_is_rejected(self):
        game = make_game()
        with patch("backend.main.get_game", AsyncMock(return_value=game)):
            with self.assertRaises(HTTPException) as error:
                await play_move(game.id, MoveRequest(move="0000"), self.session(None))
        self.assertEqual(error.exception.status_code, 422)

    async def test_opponent_move_persisted_and_duplicate_rejected(self):
        game = make_game(["e2e4"])
        session = self.session(make_sparring())
        with (
            patch("backend.main.get_game", AsyncMock(return_value=game)),
            patch(
                "backend.main.opponent.choose_move",
                AsyncMock(return_value=chess.Move.from_uci("e7e5")),
            ) as choose,
        ):
            state = await play_opponent(game.id, session)
            self.assertEqual(state.moves, ["e2e4", "e7e5"])
            self.assertEqual(state.turn, Color.WHITE)
            self.assertEqual(state.sparring.target_rating, 650)
            with self.assertRaises(HTTPException):
                await play_opponent(game.id, session)
            choose.assert_awaited_once()
        session.commit.assert_awaited_once()

    async def test_engine_can_open_when_player_black(self):
        game = make_game()
        session = self.session(make_sparring(Color.BLACK))
        with (
            patch("backend.main.get_game", AsyncMock(return_value=game)),
            patch(
                "backend.main.opponent.choose_move",
                AsyncMock(return_value=chess.Move.from_uci("e2e4")),
            ),
        ):
            state = await play_opponent(game.id, session)
        self.assertEqual(state.turn, Color.BLACK)

    async def test_engine_failure_keeps_position_for_retry(self):
        game = make_game(["e2e4"])
        session = self.session(make_sparring())
        with (
            patch("backend.main.get_game", AsyncMock(return_value=game)),
            patch(
                "backend.main.opponent.choose_move",
                AsyncMock(side_effect=HTTPException(503, "offline")),
            ),
        ):
            with self.assertRaises(HTTPException):
                await play_opponent(game.id, session)
        self.assertEqual(game.moves, ["e2e4"])
        session.commit.assert_not_awaited()

    async def test_undo_pair_or_pending_player_move(self):
        for moves in (["e2e4", "e7e5"], ["e2e4"]):
            game = make_game(moves)
            with patch("backend.main.get_game", AsyncMock(return_value=game)):
                state = await undo_move(game.id, self.session(make_sparring()))
            self.assertEqual(state.moves, [])
            self.assertEqual(state.fen, chess.STARTING_FEN)

    async def test_cannot_undo_only_engine_opening(self):
        game = make_game(["e2e4"])
        with patch("backend.main.get_game", AsyncMock(return_value=game)):
            with self.assertRaises(HTTPException):
                await undo_move(game.id, self.session(make_sparring(Color.BLACK)))

    async def test_manual_target_can_be_lower_than_rating(self):
        game = make_game()
        session = self.session(None)

        async def flush():
            created = session.add.call_args_list[0].args[0]
            for attr in ("id", "created_at", "updated_at"):
                setattr(created, attr, getattr(game, attr))

        session.flush.side_effect = flush
        request = CreateGameRequest(
            sparring=SparringRequest(
                player_color=Color.WHITE, user_rating=500, target_override=300
            )
        )
        await create_game(request, session)
        config = session.add.call_args_list[1].args[0]
        self.assertEqual(config.settings["target_rating"], 300)
        self.assertEqual(config.settings["user_rating"], 500)

    def test_config_validation_and_legacy_state(self):
        with self.assertRaises(ValidationError):
            SparringRequest(
                player_color=Color.WHITE, user_rating=500, rating_offset=999
            )
        self.assertIsNone(to_state(make_game()).sparring)


if __name__ == "__main__":
    unittest.main()
