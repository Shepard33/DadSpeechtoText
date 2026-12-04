"""Point d'entrée en ligne de commande.

Exemples :
    docker compose run --rm dst transcribe /audio/mon_memo.m4a
    docker compose up -d          (lance le bot Telegram en arrière-plan)
"""

import argparse
import asyncio
import sys
from pathlib import Path

from . import __version__


async def _prepare_proofreader() -> None:
    from .proofreader import Proofreader

    proofreader = Proofreader()
    await proofreader.ensure_model()
    await proofreader.client.aclose()


async def _proofread(text: str):
    # Un client par appel : chaque asyncio.run() crée sa propre boucle
    from .proofreader import Proofreader

    proofreader = Proofreader()
    try:
        return await proofreader.proofread(text)
    finally:
        await proofreader.client.aclose()


def cmd_transcribe(args: argparse.Namespace) -> int:
    from .transcriber import Transcriber

    files = [Path(f) for f in args.files]
    missing = [f for f in files if not f.is_file()]
    if missing:
        for f in missing:
            print(f"Fichier introuvable : {f}", file=sys.stderr)
        return 1

    if args.proofread:
        asyncio.run(_prepare_proofreader())

    transcriber = Transcriber()
    cfg = transcriber.config
    print(
        f"Modèle {cfg.model} chargé sur {cfg.device} "
        f"en {transcriber.load_time:.1f} s\n"
    )

    for f in files:
        result = transcriber.transcribe(str(f))
        speed = result.audio_duration / max(result.processing_time, 0.001)
        print(f"=== {f.name}")
        print(
            f"Audio : {result.audio_duration:.0f} s | "
            f"transcription : {result.processing_time:.1f} s "
            f"({speed:.0f}x plus rapide que le temps réel)\n"
        )
        print(result.text + "\n")
        text = result.text
        if args.proofread and text and result.language != "fr":
            print(f"(langue détectée : {result.language}, relecture réservée au français)\n")
        if args.proofread and text and result.language == "fr":
            proof = asyncio.run(_proofread(text))
            text = proof.text
            print(f"--- Après relecture ({proof.processing_time:.1f} s)\n")
            print(text + "\n")
            for note in proof.notes:
                print(f"  * {note}")
            print()
        if args.srt:
            srt = f.with_suffix(".srt")
            srt.write_text(result.to_srt(), encoding="utf-8")
            print(f"-> sous-titres horodatés dans {srt}\n")
        if args.save:
            out = f.with_suffix(".txt")
            out.write_text(text + "\n", encoding="utf-8")
            print(f"-> enregistré dans {out}\n")
    return 0


def cmd_bot(args: argparse.Namespace) -> int:
    from .bot import run

    return run()


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="dst", description="DadSpeechtoText - agent IA local pour mémos vocaux"
    )
    parser.add_argument("--version", action="version", version=f"dst {__version__}")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("transcribe", help="transcrire un ou plusieurs fichiers audio")
    p.add_argument("files", nargs="+", help="chemins des fichiers audio (dans /audio)")
    p.add_argument("--save", action="store_true", help="enregistrer un .txt à côté de chaque audio")
    p.add_argument("--proofread", action="store_true", help="relire le texte avec le LLM local")
    p.add_argument("--srt", action="store_true", help="enregistrer des sous-titres horodatés (.srt)")
    p.set_defaults(func=cmd_transcribe)

    p = sub.add_parser("bot", help="lancer le bot Telegram")
    p.set_defaults(func=cmd_bot)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
