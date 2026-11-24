"""Configuration lue depuis les variables d'environnement (fichier .env)."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class WhisperConfig:
    model: str = os.getenv("WHISPER_MODEL", "large-v3-turbo")
    device: str = os.getenv("WHISPER_DEVICE", "cuda")
    compute_type: str = os.getenv("WHISPER_COMPUTE_TYPE", "float16")
    language: str = os.getenv("WHISPER_LANGUAGE", "fr")
    # Mots difficiles (lieux, noms propres) que Whisper doit privilégier
    hotwords: str | None = os.getenv("WHISPER_HOTWORDS") or None


def _parse_ids(raw: str) -> frozenset[int]:
    """Transforme "123, 456" en {123, 456} (ignore les espaces et les valeurs vides)."""
    return frozenset(int(x) for x in raw.replace(" ", "").split(",") if x)


@dataclass(frozen=True)
class TelegramConfig:
    token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    allowed_user_ids: frozenset[int] = _parse_ids(os.getenv("TELEGRAM_ALLOWED_USER_IDS", ""))
