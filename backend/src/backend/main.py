from contextlib import asynccontextmanager

import chess
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import SessionLocal, init_db
from .models import Game, GameStatus
from .schemas import (
    Color,
    CreateGameRequest,
    GameState,
    JoinGameRequest,
    MoveRequest,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Chess Coach", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


async def get_session():
    async with SessionLocal() as session:
        yield session


def game_status(board: chess.Board) -> GameStatus:
    if board.is_checkmate():
        return GameStatus.CHECKMATE
    if board.is_stalemate():
        return GameStatus.STALEMATE
    if board.is_insufficient_material() or board.can_claim_draw():
        return GameStatus.DRAW
    return GameStatus.ACTIVE


def to_state(game: Game) -> GameState:
    board = chess.Board(game.fen)
    return GameState(
        id=game.id,
        fen=game.fen,
        moves=list(game.moves),
        legal_moves=[m.uci() for m in board.legal_moves],
        turn=Color.WHITE if board.turn == chess.WHITE else Color.BLACK,
        status=game.status,
        is_check=board.is_check(),
        white_player=game.white_player,
        black_player=game.black_player,
        created_at=game.created_at,
        updated_at=game.updated_at,
    )


async def get_game(game_id: str, session: AsyncSession) -> Game:
    game = await session.get(Game, game_id)
    if game is None:
        raise HTTPException(404, "game not found")
    return game


@app.post("/game", response_model=GameState, status_code=201)
async def create_game(
    req: CreateGameRequest, session: AsyncSession = Depends(get_session)
):
    try:
        board = chess.Board(req.fen) if req.fen else chess.Board()
    except ValueError:
        raise HTTPException(422, "invalid FEN")
    game = Game(
        initial_fen=board.fen(),
        fen=board.fen(),
        moves=[],
        status=game_status(board),
        white_player=req.white_player,
        black_player=req.black_player,
    )
    session.add(game)
    await session.commit()
    return to_state(game)


@app.post("/game/{game_id}/join", response_model=GameState)
async def join_game(
    game_id: str,
    req: JoinGameRequest,
    session: AsyncSession = Depends(get_session),
):
    game = await get_game(game_id, session)
    attr = f"{req.color}_player"
    if getattr(game, attr) is not None:
        raise HTTPException(409, f"{req.color} already taken")
    setattr(game, attr, req.player)
    await session.commit()
    return to_state(game)


@app.get("/game/{game_id}/state", response_model=GameState)
async def get_state(game_id: str, session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(Game).where(Game.id == game_id))
    game = result.scalar_one_or_none()
    if game is None:
        raise HTTPException(404, "game not found")
    return to_state(game)


@app.post("/game/{game_id}/move", response_model=GameState)
async def play_move(
    game_id: str, req: MoveRequest, session: AsyncSession = Depends(get_session)
):
    game = await get_game(game_id, session)
    board = chess.Board(game.fen)
    try:
        move = board.parse_uci(req.move)
    except (ValueError, chess.InvalidMoveError):
        try:
            move = board.parse_san(req.move)
        except (ValueError, chess.InvalidMoveError, chess.IllegalMoveError):
            raise HTTPException(422, f"illegal move: {req.move}")
    board.push(move)
    game.moves = [*game.moves, move.uci()]
    game.fen = board.fen()
    game.status = game_status(board)
    await session.commit()
    return to_state(game)


@app.post("/game/{game_id}/undo", response_model=GameState)
async def undo_move(game_id: str, session: AsyncSession = Depends(get_session)):
    game = await get_game(game_id, session)
    if not game.moves:
        raise HTTPException(409, "no move to undo")
    board = chess.Board(game.initial_fen)
    for uci in game.moves[:-1]:
        board.push_uci(uci)
    game.moves = game.moves[:-1]
    game.fen = board.fen()
    game.status = game_status(board)
    await session.commit()
    return to_state(game)
