"""Configuration lue depuis les variables d'environnement (fichier .env)."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class WhisperConfig:
    model: str = os.getenv("WHISPER_MODEL", "large-v3-turbo")
    device: str = os.getenv("WHISPER_DEVICE", "cuda")
    compute_type: str = os.getenv("WHISPER_COMPUTE_TYPE", "float16")
    language: str = os.getenv("WHISPER_LANGUAGE", "fr")
