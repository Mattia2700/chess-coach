from datetime import datetime

from pydantic import BaseModel, Field


class CreateGameRequest(BaseModel):
    white_player: str | None = None
    black_player: str | None = None
    fen: str | None = None  # defaults to the standard starting position


class JoinGameRequest(BaseModel):
    player: str = Field(min_length=1)
    color: str = Field(pattern="^(white|black)$")


class MoveRequest(BaseModel):
    move: str = Field(min_length=1)  # UCI ("e2e4") or SAN ("Nf3")


class GameState(BaseModel):
    id: str
    fen: str
    moves: list[str]
    legal_moves: list[str]  # UCI
    turn: str  # "white" | "black"
    status: str
    is_check: bool
    white_player: str | None
    black_player: str | None
    created_at: datetime
    updated_at: datetime
