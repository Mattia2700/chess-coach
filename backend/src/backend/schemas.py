from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from .models import GameStatus


class Color(StrEnum):
    WHITE = "white"
    BLACK = "black"


class RatingProvider(StrEnum):
    MANUAL = "manual"
    CHESSCOM = "chesscom"
    LICHESS = "lichess"


class RatingCategory(StrEnum):
    RAPID = "rapid"
    BLITZ = "blitz"
    BULLET = "bullet"


class ProfileRating(BaseModel):
    provider: RatingProvider
    username: str
    category: RatingCategory
    rating: int = Field(ge=0, le=5000)
    provisional: bool = False
    fetched_at: datetime


class SparringRequest(BaseModel):
    player_color: Color
    user_rating: int = Field(ge=0, le=4000)
    rating_offset: int = Field(default=150, ge=100, le=200)
    target_override: int | None = Field(default=None, ge=0, le=4000)
    provider: RatingProvider = RatingProvider.MANUAL
    username: str | None = Field(default=None, min_length=2, max_length=25)
    category: RatingCategory = RatingCategory.RAPID


class SparringState(BaseModel):
    player_color: Color
    user_rating: int
    rating_offset: int
    target_rating: int
    engine: str
    profile: ProfileRating | None = None
    warning: str


class CreateGameRequest(BaseModel):
    sparring: SparringRequest | None = None
    white_player: str | None = None
    black_player: str | None = None
    fen: str | None = None  # defaults to the standard starting position


class JoinGameRequest(BaseModel):
    player: str = Field(min_length=1)
    color: Color


class MoveRequest(BaseModel):
    move: str = Field(min_length=1)  # UCI ("e2e4") or SAN ("Nf3")


class GamePhase(StrEnum):
    OPENING = "opening"
    MIDDLEGAME = "middlegame"
    ENDGAME = "endgame"


class GameState(BaseModel):
    id: str
    fen: str
    moves: list[str]
    legal_moves: list[str]  # UCI
    turn: Color
    status: GameStatus
    phase: GamePhase
    sparring: SparringState | None = None
    is_check: bool
    white_player: str | None
    black_player: str | None
    created_at: datetime
    updated_at: datetime
