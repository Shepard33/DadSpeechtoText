"""Transcription locale des mémos vocaux avec faster-whisper."""

import re
import time
from dataclasses import dataclass

from faster_whisper import WhisperModel

from .config import WhisperConfig

# Whisper "hallucine" parfois des formules de sous-titrage sur les silences
# (il a été entraîné sur beaucoup de vidéos sous-titrées). On les retire.
HALLUCINATIONS = [
    r"sous-titrage soci[ée]t[ée] radio-canada",
    r"sous-titrage st'? ?\d+",
    r"sous-titres? r[ée]alis[ée]s? par la communaut[ée] d'amara\.org",
    r"merci d'avoir regard[ée] (cette vid[ée]o)?",
    r"abonnez-vous",
]
_HALLUCINATION_RE = re.compile(
    r"^\s*(" + "|".join(HALLUCINATIONS) + r")[\s.!]*$", re.IGNORECASE
)


@dataclass
class Transcription:
    text: str
    language: str
    audio_duration: float  # durée de l'audio, en secondes
    processing_time: float  # temps de transcription, en secondes


class Transcriber:
    def __init__(self, config: WhisperConfig | None = None):
        self.config = config or WhisperConfig()
        start = time.perf_counter()
        self.model = WhisperModel(
            self.config.model,
            device=self.config.device,
            compute_type=self.config.compute_type,
        )
        self.load_time = time.perf_counter() - start

    def transcribe(self, audio_path: str) -> Transcription:
        start = time.perf_counter()
        segments, info = self.model.transcribe(
            audio_path,
            language=self.config.language,
            hotwords=self.config.hotwords,  # aide pour les noms propres
            vad_filter=True,  # ignore les silences : moins d'hallucinations
            condition_on_previous_text=False,  # évite qu'une erreur se répète en boucle
        )
        kept = [
            s.text.strip()
            for s in segments
            if s.text.strip() and not _HALLUCINATION_RE.match(s.text)
        ]
        return Transcription(
            text=" ".join(kept),
            language=info.language,
            audio_duration=info.duration,
            processing_time=time.perf_counter() - start,
        )
