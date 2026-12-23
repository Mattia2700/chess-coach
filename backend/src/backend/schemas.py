from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from .models import GameStatus


class Color(StrEnum):
    WHITE = "white"
    BLACK = "black"


class CreateGameRequest(BaseModel):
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
    is_check: bool
    white_player: str | None
    black_player: str | None
    created_at: datetime
    updated_at: datetime
