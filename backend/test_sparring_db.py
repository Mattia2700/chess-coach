import os
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import chess
import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.main import app, get_session
from backend.models import Base
from backend.opponent import UciOpponent
from backend.schemas import ProfileRating, RatingCategory, RatingProvider
from backend.settings import Settings, settings


@unittest.skipUnless(os.getenv("RUN_DB_TESTS"), "requires PostgreSQL")
class SparringDatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine(settings.database_url)
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.connection = await self.engine.connect()
        self.transaction = await self.connection.begin()
        sessions = async_sessionmaker(
            self.connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

        async def test_session():
            async with sessions() as session:
                yield session

        app.dependency_overrides[get_session] = test_session
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        app.dependency_overrides.pop(get_session, None)
        await self.transaction.rollback()
        await self.connection.close()
        await self.engine.dispose()

    async def create(self, color="white"):
        result = await self.client.post(
            "/game",
            json={
                "sparring": {
                    "player_color": color,
                    "user_rating": 500,
                }
            },
        )
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()

    async def test_full_short_game_persistence_terminal_state_and_undo(self):
        state = await self.create()
        game_id = state["id"]
        self.assertEqual(state["sparring"]["target_rating"], 650)
        for player_move, engine_move in (("f2f3", "e7e5"), ("g2g4", "d8h4")):
            move = await self.client.post(
                f"/game/{game_id}/move", json={"move": player_move}
            )
            self.assertEqual(move.status_code, 200, move.text)
            with patch(
                "backend.main.opponent.choose_move",
                AsyncMock(return_value=chess.Move.from_uci(engine_move)),
            ):
                reply = await self.client.post(f"/game/{game_id}/opponent")
            self.assertEqual(reply.status_code, 200, reply.text)
        state = (await self.client.get(f"/game/{game_id}/state")).json()
        self.assertEqual(state["status"], "checkmate")
        self.assertEqual(state["moves"], ["f2f3", "e7e5", "g2g4", "d8h4"])
        terminal = await self.client.post(f"/game/{game_id}/opponent")
        self.assertEqual(terminal.status_code, 409)
        undone = await self.client.post(f"/game/{game_id}/undo")
        self.assertEqual(undone.status_code, 200, undone.text)
        self.assertEqual(undone.json()["moves"], ["f2f3", "e7e5"])
        self.assertEqual(undone.json()["status"], "active")

    async def test_black_opening_turn_guards_and_retry(self):
        state = await self.create("black")
        game_id = state["id"]
        forbidden = await self.client.post(
            f"/game/{game_id}/move", json={"move": "e2e4"}
        )
        self.assertEqual(forbidden.status_code, 409)
        with patch(
            "backend.main.opponent.choose_move",
            AsyncMock(return_value=chess.Move.from_uci("e2e4")),
        ) as choose:
            reply = await self.client.post(f"/game/{game_id}/opponent")
            duplicate = await self.client.post(f"/game/{game_id}/opponent")
            choose.assert_awaited_once()
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(duplicate.status_code, 409)
        undone = await self.client.post(f"/game/{game_id}/undo")
        self.assertEqual(undone.status_code, 409)

    async def test_imported_rating_is_authoritative_and_persisted(self):
        profile = ProfileRating(
            provider=RatingProvider.CHESSCOM,
            username="mfranz00",
            category=RatingCategory.RAPID,
            rating=543,
            fetched_at=datetime.now(timezone.utc),
        )
        with patch("backend.main.rating_lookup.fetch", AsyncMock(return_value=profile)):
            result = await self.client.post(
                "/game",
                json={
                    "sparring": {
                        "player_color": "white",
                        "user_rating": 999,
                        "provider": "chesscom",
                        "username": "mfranz00",
                    }
                },
            )
        self.assertEqual(result.status_code, 201, result.text)
        game_id = result.json()["id"]
        saved = (await self.client.get(f"/game/{game_id}/state")).json()["sparring"]
        self.assertEqual(saved["user_rating"], 543)
        self.assertEqual(saved["target_rating"], 693)
        self.assertEqual(saved["profile"]["username"], "mfranz00")

    @unittest.skipUnless(os.getenv("RUN_ENGINE_TESTS"), "requires cached Maia-3 model")
    async def test_real_engine_through_api_and_database(self):
        worker = UciOpponent(Settings(opponent_delay_min=0, opponent_delay_max=0))
        state = await self.create("black")
        game_id = state["id"]
        try:
            with patch("backend.main.opponent", worker):
                reply = await self.client.post(f"/game/{game_id}/opponent")
            self.assertEqual(reply.status_code, 200, reply.text)
            saved = (await self.client.get(f"/game/{game_id}/state")).json()
            self.assertEqual(len(saved["moves"]), 1)
            self.assertEqual(saved["turn"], "black")
            board = chess.Board()
            self.assertIn(chess.Move.from_uci(saved["moves"][0]), board.legal_moves)
        finally:
            await worker.close()

    async def test_legacy_game_and_invalid_position(self):
        result = await self.client.post("/game", json={})
        self.assertEqual(result.status_code, 201, result.text)
        self.assertIsNone(result.json()["sparring"])
        game_id = result.json()["id"]
        move = await self.client.post(f"/game/{game_id}/move", json={"move": "e2e4"})
        self.assertEqual(move.status_code, 200, move.text)
        undo = await self.client.post(f"/game/{game_id}/undo")
        self.assertEqual(undo.json()["moves"], [])
        invalid = await self.client.post(
            "/game", json={"fen": "8/8/8/8/8/8/8/8 w - - 0 1"}
        )
        self.assertEqual(invalid.status_code, 422)


if __name__ == "__main__":
    unittest.main()
