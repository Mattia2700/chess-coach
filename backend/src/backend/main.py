import asyncio
from contextlib import asynccontextmanager

import chess
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import SessionLocal, init_db
from .models import Game, GameStatus, SparringSession
from .opponent import opponent
from .ratings import rating_lookup
from .schemas import (
    Color,
    CreateGameRequest,
    GamePhase,
    GameState,
    JoinGameRequest,
    MoveRequest,
    ProfileRating,
    RatingCategory,
    RatingProvider,
    SparringState,
)
from .settings import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    try:
        yield
    finally:
        await opponent.close()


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


def detect_phase(board: chess.Board) -> GamePhase:
    pieces = sum(
        len(board.pieces(piece, color))
        for piece in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
        for color in chess.COLORS
    )
    if pieces < 7:
        return GamePhase.ENDGAME
    developed_minors = sum(
        chess.square_rank(square) != (0 if color == chess.WHITE else 7)
        for color in chess.COLORS
        for piece in (chess.KNIGHT, chess.BISHOP)
        for square in board.pieces(piece, color)
    )
    if pieces <= 10 or developed_minors >= 6:
        return GamePhase.MIDDLEGAME
    return GamePhase.OPENING


def to_state(game: Game, sparring: SparringSession | None = None) -> GameState:
    board = chess.Board(game.fen)
    return GameState(
        id=game.id,
        fen=game.fen,
        moves=list(game.moves),
        legal_moves=[m.uci() for m in board.legal_moves],
        turn=Color.WHITE if board.turn == chess.WHITE else Color.BLACK,
        status=game.status,
        phase=detect_phase(board),
        sparring=SparringState(**sparring.settings) if sparring else None,
        is_check=board.is_check(),
        white_player=game.white_player,
        black_player=game.black_player,
        created_at=game.created_at,
        updated_at=game.updated_at,
    )


async def get_game(
    game_id: str, session: AsyncSession, *, for_update: bool = False
) -> Game:
    query = select(Game).where(Game.id == game_id)
    if for_update:
        query = query.with_for_update().execution_options(populate_existing=True)
    game = (await session.execute(query)).scalar_one_or_none()
    if game is None:
        raise HTTPException(404, "game not found")
    return game


async def session_state(game: Game, session: AsyncSession) -> GameState:
    return to_state(game, await session.get(SparringSession, game.id))


def game_board(game: Game) -> chess.Board:
    board = chess.Board(game.initial_fen)
    for move in game.moves:
        board.push_uci(move)
    return board


def apply_move(game: Game, board: chess.Board, move: chess.Move):
    board.push(move)
    game.moves = [*game.moves, move.uci()]
    game.fen = board.fen()
    game.status = game_status(board)


@app.get("/rating/{provider}/{username}", response_model=ProfileRating)
async def get_rating(
    provider: RatingProvider,
    username: str,
    category: RatingCategory = RatingCategory.RAPID,
):
    return await rating_lookup.fetch(provider, username, category)


@app.post("/game", response_model=GameState, status_code=201)
async def create_game(
    req: CreateGameRequest, session: AsyncSession = Depends(get_session)
):
    try:
        board = chess.Board(req.fen) if req.fen else chess.Board()
    except ValueError:
        raise HTTPException(422, "invalid FEN")
    if not board.is_valid():
        raise HTTPException(422, "invalid chess position")
    sparring_state = None
    if req.sparring:
        config = req.sparring
        profile = None
        if config.provider != RatingProvider.MANUAL:
            if not config.username:
                raise HTTPException(422, "username is required for profile ratings")
            profile = await rating_lookup.fetch(
                config.provider, config.username, config.category
            )
        rating = profile.rating if profile else config.user_rating
        target = (
            config.target_override
            if config.target_override is not None
            else rating + config.rating_offset
        )
        sparring_state = SparringState(
            player_color=config.player_color,
            user_rating=rating,
            rating_offset=config.rating_offset,
            target_rating=target,
            engine=settings.opponent_engine,
            profile=profile,
            warning=(
                "Approximate model target, not calibrated playing Elo. "
                "Chess.com, Lichess, and engine ratings are not interchangeable. "
                "Maia is trained on Lichess games; use a manual target if too strong."
                if settings.opponent_engine == "maia3"
                else "Approximate Stockfish target, not calibrated to online ratings."
            ),
        )
    game = Game(
        initial_fen=board.fen(),
        fen=board.fen(),
        moves=[],
        status=game_status(board),
        white_player=req.white_player,
        black_player=req.black_player,
    )
    session.add(game)
    await session.flush()
    if sparring_state:
        session.add(
            SparringSession(
                game_id=game.id, settings=sparring_state.model_dump(mode="json")
            )
        )
    await session.commit()
    return await session_state(game, session)


@app.post("/game/{game_id}/join", response_model=GameState)
async def join_game(
    game_id: str,
    req: JoinGameRequest,
    session: AsyncSession = Depends(get_session),
):
    game = await get_game(game_id, session, for_update=True)
    if await session.get(SparringSession, game_id):
        raise HTTPException(409, "cannot join an engine sparring game")
    attr = f"{req.color}_player"
    if getattr(game, attr) is not None:
        raise HTTPException(409, f"{req.color} already taken")
    setattr(game, attr, req.player)
    await session.commit()
    return await session_state(game, session)


@app.get("/game/{game_id}/state", response_model=GameState)
async def get_state(game_id: str, session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(Game).where(Game.id == game_id))
    game = result.scalar_one_or_none()
    if game is None:
        raise HTTPException(404, "game not found")
    return await session_state(game, session)


async def load_state(game_id: str) -> GameState:
    async with SessionLocal() as session:
        return await session_state(await get_game(game_id, session), session)


async def stream_game_states(initial: GameState):
    previous = initial.model_dump_json()
    yield f"retry: 2000\nevent: state\ndata: {previous}\n\n"
    idle_ticks = 0
    while True:
        await asyncio.sleep(0.5)
        try:
            state = await load_state(initial.id)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            yield "event: deleted\ndata: {}\n\n"
            return
        current = state.model_dump_json()
        if current != previous:
            yield f"event: state\ndata: {current}\n\n"
            previous = current
            idle_ticks = 0
        else:
            idle_ticks += 1
            if idle_ticks >= 30:
                yield ": keep-alive\n\n"
                idle_ticks = 0


@app.get("/game/{game_id}/events")
async def game_events(game_id: str):
    initial = await load_state(game_id)
    return StreamingResponse(
        stream_game_states(initial),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/game/{game_id}/move", response_model=GameState)
async def play_move(
    game_id: str, req: MoveRequest, session: AsyncSession = Depends(get_session)
):
    game = await get_game(game_id, session, for_update=True)
    board = game_board(game)
    if game.status != GameStatus.ACTIVE:
        raise HTTPException(409, "game is already over")
    sparring = await session.get(SparringSession, game_id)
    if sparring and Color(sparring.settings["player_color"]) != (
        Color.WHITE if board.turn else Color.BLACK
    ):
        raise HTTPException(409, "wait for the opponent's move")
    try:
        move = board.parse_uci(req.move)
    except (ValueError, chess.InvalidMoveError):
        try:
            move = board.parse_san(req.move)
        except (ValueError, chess.InvalidMoveError, chess.IllegalMoveError):
            raise HTTPException(422, f"illegal move: {req.move}")
    if move not in board.legal_moves:
        raise HTTPException(422, f"illegal move: {req.move}")
    apply_move(game, board, move)
    await session.commit()
    return await session_state(game, session)


@app.post("/game/{game_id}/opponent", response_model=GameState)
async def play_opponent(game_id: str, session: AsyncSession = Depends(get_session)):
    game = await get_game(game_id, session, for_update=True)
    sparring = await session.get(SparringSession, game_id)
    if not sparring:
        raise HTTPException(409, "this game has no engine opponent")
    config = SparringState(**sparring.settings)
    board = game_board(game)
    if game.status != GameStatus.ACTIVE:
        raise HTTPException(409, "game is already over")
    if (board.turn == chess.WHITE) == (config.player_color == Color.WHITE):
        raise HTTPException(409, "it is the player's turn")
    if config.engine != settings.opponent_engine:
        raise HTTPException(409, "engine configuration changed; start a new game")
    move = await opponent.choose_move(
        board, config.target_rating, config.user_rating, game_id
    )
    if move not in board.legal_moves:
        raise HTTPException(503, "opponent returned an illegal move")
    apply_move(game, board, move)
    await session.commit()
    return await session_state(game, session)


@app.post("/game/{game_id}/undo", response_model=GameState)
async def undo_move(game_id: str, session: AsyncSession = Depends(get_session)):
    game = await get_game(game_id, session, for_update=True)
    sparring = await session.get(SparringSession, game_id)
    count = 1
    if sparring:
        player_white = sparring.settings["player_color"] == Color.WHITE
        if game_board(game).turn == player_white:
            count = 2
    if len(game.moves) < count:
        raise HTTPException(409, "no player move to undo")
    board = chess.Board(game.initial_fen)
    for uci in game.moves[:-count]:
        board.push_uci(uci)
    game.moves = game.moves[:-count]
    game.fen = board.fen()
    game.status = game_status(board)
    await session.commit()
    return await session_state(game, session)
