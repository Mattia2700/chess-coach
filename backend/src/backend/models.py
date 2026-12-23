import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class GameStatus(StrEnum):
    ACTIVE = "active"
    CHECKMATE = "checkmate"
    STALEMATE = "stalemate"
    DRAW = "draw"
    RESIGNED = "resigned"


class Game(Base):
    __tablename__ = "games"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    initial_fen: Mapped[str] = mapped_column(String, nullable=False)
    fen: Mapped[str] = mapped_column(String, nullable=False)
    # List of moves in UCI notation, e.g. ["e2e4", "e7e5"]
    moves: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[GameStatus] = mapped_column(
        String(20), nullable=False, default=GameStatus.ACTIVE
    )
    white_player: Mapped[str | None] = mapped_column(String(100), nullable=True)
    black_player: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class SparringSession(Base):
    __tablename__ = "sparring_sessions"

    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"), primary_key=True)
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False)
