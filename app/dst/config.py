"""Configuration lue depuis les variables d'environnement (fichier .env)."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class WhisperConfig:
    model: str = os.getenv("WHISPER_MODEL", "large-v3-turbo")
    device: str = os.getenv("WHISPER_DEVICE", "cuda")
    compute_type: str = os.getenv("WHISPER_COMPUTE_TYPE", "float16")
    # Vide = détection automatique de la langue ; "fr", "en"… pour la forcer
    language: str | None = os.getenv("WHISPER_LANGUAGE") or None
    # Mots difficiles (lieux, noms propres) que Whisper doit privilégier
    hotwords: str | None = os.getenv("WHISPER_HOTWORDS") or None


def _parse_ids(raw: str) -> frozenset[int]:
    """Transforme "123, 456" en {123, 456} (ignore les espaces et les valeurs vides)."""
    return frozenset(int(x) for x in raw.replace(" ", "").split(",") if x)


@dataclass(frozen=True)
class TelegramConfig:
    token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    allowed_user_ids: frozenset[int] = _parse_ids(os.getenv("TELEGRAM_ALLOWED_USER_IDS", ""))


@dataclass(frozen=True)
class LLMConfig:
    # Relecture du texte par un modèle de langage local (Ollama)
    enabled: bool = os.getenv("LLM_ENABLED", "true").lower() in ("1", "true", "yes", "oui")
    url: str = os.getenv("OLLAMA_URL", "http://ollama:11434")
    model: str = os.getenv("LLM_MODEL", "qwen3:8b")
    # Liste de mots à l'orthographe connue : la même que pour Whisper
    glossary: str = os.getenv("WHISPER_HOTWORDS", "")
    # Contexte des mémos (qui parle, de quoi) : aide le modèle à bien corriger
    context: str = os.getenv("LLM_CONTEXT", "")
    # true : le modèle « réfléchit » avant de répondre (plus lent, plus juste)
    think: bool = os.getenv("LLM_THINK", "false").lower() in ("1", "true", "yes", "oui")
    # Taille de la mémoire de travail du modèle, en jetons (texte + consignes)
    # (même valeur pour la relecture et l'agent : sinon Ollama recharge le modèle)
    # Mémoire de travail du modèle. 8192 suffit (mesuré : 1 400 jetons au plus) et laisse
    # de la place à Whisper et à Windows sur une carte de 12 Go.
    num_ctx: int = int(os.getenv("LLM_NUM_CTX", "8192"))
    # Envoyer aussi le texte brut de Whisper (utile pour comparer avant/après)
    show_raw: bool = os.getenv("DST_SHOW_RAW", "false").lower() in ("1", "true", "yes", "oui")
    # Afficher les textes (brut, relu, questions, réponses) dans les logs Docker.
    # Désactivé par défaut : les mémos sont personnels.
    log_text: bool = os.getenv("DST_LOG_TEXT", "false").lower() in ("1", "true", "yes", "oui")


@dataclass(frozen=True)
class AgentConfig:
    # Dossier où chaque mémo est archivé (un fichier texte par mémo)
    archive_dir: str = os.getenv("ARCHIVE_DIR", "/carnets")
    # true : répond aux questions écrites en cherchant dans les mémos archivés
    enabled: bool = os.getenv("AGENT_ENABLED", "true").lower() in ("1", "true", "yes", "oui")
    # true : affiche dans Telegram les étapes de l'agent (pratique pour une démo)
    show_steps: bool = os.getenv("DST_SHOW_STEPS", "false").lower() in ("1", "true", "yes", "oui")
