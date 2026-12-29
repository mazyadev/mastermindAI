from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


@dataclass(frozen=True)
class Settings:
    token: str = field(default="", repr=False)
    key: str = field(default="", repr=False)
    model: str = "gpt-6-luna"
    allowed: frozenset[int] = frozenset()

    def can_use_gpt(self, user_id: int) -> bool:
        return bool(self.key and user_id in self.allowed)

    @classmethod
    def load(cls, path: Path = ROOT / ".env") -> "Settings":
        env = dotenv_values(path, encoding="utf-8-sig", interpolate=False)

        def get(name: str) -> str:
            return (env.get(name) or "").strip()

        ids = [part.strip() for part in get("AI_ALLOWED_USER_IDS").split(",") if part.strip()]
        valid = all(i.isascii() and i.isdigit() and len(i) <= 19 for i in ids)
        return cls(get("BOT_TOKEN"), get("OPENAI_API_KEY"), get("OPENAI_MODEL") or cls.model,
                   frozenset(map(int, ids)) if valid else frozenset())
