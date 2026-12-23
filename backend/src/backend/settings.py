import sys
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/chess"
    opponent_engine: Literal["maia3", "stockfish"] = "maia3"
    maia_command: list[str] = Field(
        default_factory=lambda: [
            sys.executable,
            "-m",
            "maia3.uci",
            "--model",
            "maia3-5m",
            "--device",
            "cuda",
            "--no-use-amp",
            "--use-uci-history",
            "--local-files-only",
            "--revision",
            "b6559de2398d7140b985f28fd2c19fb5e47ddabe",
        ]
    )
    stockfish_path: str = "/usr/games/stockfish"
    engine_timeout_seconds: float = Field(default=90, ge=1, le=300)
    engine_search_seconds: float = Field(default=0.3, gt=0, le=5)
    opponent_delay_min: float = Field(default=0.8, ge=0, le=10)
    opponent_delay_max: float = Field(default=1.8, ge=0, le=10)


settings = Settings()
