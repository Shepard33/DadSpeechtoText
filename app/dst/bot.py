"""Bot Telegram : reçoit un mémo vocal, renvoie sa transcription.

Le bot interroge les serveurs de Telegram (connexion sortante, "polling") :
aucun port à ouvrir sur la box, aucun nom de domaine nécessaire.
"""

import asyncio
import logging
import sys
import tempfile
from pathlib import Path

from telegram import Message, Update
from telegram.constants import ChatAction
from telegram.error import NetworkError, TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from . import __version__
from .agent import CarnetAgent
from .archive import Archive
from .config import AgentConfig, LLMConfig, TelegramConfig
from .proofreader import Proofreader
from .transcriber import Transcriber

log = logging.getLogger("dst.bot")

# Limite de l'API Telegram pour les bots : 20 Mo par fichier téléchargé
MAX_FILE_SIZE = 20 * 1024 * 1024
# Nombre d'essais pour envoyer un message en cas de coupure réseau
SEND_RETRIES = 3
# Limite de Telegram : 4096 caractères par message (on garde une marge)
MAX_MESSAGE_LENGTH = 4000

# Tout ce qui peut contenir de l'audio : message vocal, fichier audio,
# fichier .m4a de l'app Dictaphone envoyé comme document, vidéo...
AUDIO_FILTER = (
    filters.VOICE
    | filters.AUDIO
    | filters.VIDEO
    | filters.VIDEO_NOTE
    | filters.Document.AUDIO
    | filters.Document.VIDEO
    | filters.Document.FileExtension("m4a")
)

WELCOME = (
    "Bonjour ! Je suis DST, je transforme vos mémos vocaux en texte.\n\n"
    "Depuis l'app Dictaphone de l'iPhone : touchez un enregistrement, "
    "puis « … » → Partager → Telegram → choisissez-moi.\n"
    "Vous pouvez aussi m'envoyer directement un message vocal.\n\n"
    "Je garde vos mémos : posez-moi ensuite vos questions par écrit, par exemple "
    "« Où avons-nous mangé l'aligot ? »"
)


def _format_duration(seconds: float) -> str:
    minutes, secs = divmod(round(seconds), 60)
    return f"{minutes} min {secs:02d} s" if minutes else f"{secs} s"


def _split_text(text: str, limit: int = MAX_MESSAGE_LENGTH) -> list[str]:
    """Découpe un long texte en morceaux, de préférence entre deux mots."""
    chunks = []
    while len(text) > limit:
        cut = text.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        chunks.append(text[:cut])
        text = text[cut:].lstrip()
    chunks.append(text)
    return chunks


# Noms par défaut des enregistrements : ils ne disent rien du contenu
GENERIC_NAMES = ("nouvel enregistrement", "new recording", "audio", "voice", "memo", "enregistrement")


def _clean_name(raw: str | None) -> str:
    name = Path(raw or "").stem if "." in (raw or "") else (raw or "")
    name = name.replace("_", " ").strip()
    if not name or name.lower().startswith(GENERIC_NAMES):
        return ""
    return name


def _memo_name(attachment) -> str:
    """Nom donné au mémo dans l'app Dictaphone (« Année II jour 3… »), s'il a voyagé
    avec le fichier : nom du fichier, ou titre audio rempli par Telegram.
    Renvoie une chaîne vide pour un nom générique ou absent."""
    for raw in (getattr(attachment, "file_name", None), getattr(attachment, "title", None)):
        name = _clean_name(raw)
        if name:
            return name
    return ""


def _file_metadata_title(path: Path) -> str:
    """Dernier recours : le titre éventuellement inscrit dans le fichier audio lui-même."""
    try:
        import av

        with av.open(str(path)) as container:
            return _clean_name(container.metadata.get("title"))
    except Exception:
        return ""


def _get_attachment(message: Message):
    """Renvoie la pièce jointe audio du message et une extension de fichier."""
    if message.voice:
        return message.voice, ".ogg"
    if message.video_note:
        return message.video_note, ".mp4"
    attachment = message.audio or message.video or message.document
    suffix = Path(getattr(attachment, "file_name", None) or "").suffix or ".audio"
    return attachment, suffix


class DSTBot:
    def __init__(
        self,
        config: TelegramConfig,
        transcriber: Transcriber,
        proofreader: Proofreader | None = None,
        show_raw: bool = False,
        archive: Archive | None = None,
        agent: CarnetAgent | None = None,
        show_steps: bool = False,
        log_text: bool = False,
    ):
        self.config = config
        self.transcriber = transcriber
        self.proofreader = proofreader
        self.show_raw = show_raw
        self.archive = archive
        self.agent = agent
        self.show_steps = show_steps
        self.log_text = log_text

    async def _send(self, message: Message, text: str) -> None:
        """Envoie un message, en réessayant en cas de coupure réseau passagère."""
        for attempt in range(1, SEND_RETRIES + 1):
            try:
                await message.reply_text(text)
                return
            except NetworkError as exc:  # inclut les délais dépassés
                if attempt == SEND_RETRIES:
                    raise
                log.warning("Envoi Telegram raté (%s), nouvel essai %d/%d", exc, attempt + 1, SEND_RETRIES)
                await asyncio.sleep(2 * attempt)

    async def _send_long(self, message: Message, text: str) -> None:
        for chunk in _split_text(text):
            await self._send(message, chunk)

    @staticmethod
    async def _quietly(action, what: str) -> None:
        """Action secondaire (mettre à jour ou effacer « Relecture… ») : un échec
        ne doit jamais empêcher l'envoi du texte."""
        try:
            await action
        except TelegramError as exc:
            log.warning("Action Telegram secondaire ratée (%s) : %s", what, exc)

    async def _is_allowed(self, update: Update) -> bool:
        user = update.effective_user
        if user and user.id in self.config.allowed_user_ids:
            return True
        # Inconnu : on lui donne son identifiant (utile pour l'ajouter au .env)
        user_id = user.id if user else "inconnu"
        log.warning("Accès refusé pour l'identifiant %s", user_id)
        if update.effective_message:
            await update.effective_message.reply_text(
                "Désolé, ce bot est privé.\n"
                f"Votre identifiant Telegram : {user_id}\n"
                "(à ajouter dans TELEGRAM_ALLOWED_USER_IDS pour autoriser l'accès)"
            )
        return False

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if await self._is_allowed(update):
            await update.effective_message.reply_text(WELCOME)

    async def text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._is_allowed(update):
            return
        message = update.effective_message
        if not self.agent:
            await message.reply_text("Envoyez-moi un mémo vocal et je vous renvoie le texte.")
            return

        # Une question écrite : l'agent cherche la réponse dans les carnets
        log.info("🔎 Question reçue, recherche dans les carnets…")
        status = await message.reply_text("🔎 Je cherche dans les carnets…")
        await self._quietly(message.chat.send_action(ChatAction.TYPING), "indicateur")
        try:
            answer = await self.agent.ask(message.text)
        except Exception as exc:
            log.warning("Échec de l'agent : %s %s", type(exc).__name__, exc)
            await self._quietly(
                status.edit_text("Désolé, je n'arrive pas à consulter les carnets pour l'instant."),
                "message d'erreur",
            )
            return

        # Dans les logs : le nombre d'étapes, pas le contenu de la question
        log.info(
            "Question traitée en %.1f s, %d appel(s) d'outils",
            answer.processing_time,
            len(answer.steps),
        )
        if self.log_text:
            log.info("Question : %s", message.text)
            for step in answer.steps:
                log.info("  étape : %s", step)
            log.info("Réponse : %s", answer.text)
        if self.show_steps and answer.steps:
            await self._quietly(
                status.edit_text("Étapes de l'agent :\n" + "\n".join(answer.steps)), "étapes"
            )
        else:
            await self._quietly(status.delete(), "effacer le statut")
        await self._send_long(message, answer.text or "Je n'ai pas trouvé de réponse.")

        # Journal sur le PC : on retrouve les échanges sans rien demander à l'utilisateur
        if self.archive:
            user = update.effective_user
            name = user.first_name if user and user.first_name else str(user.id if user else "?")
            try:
                self.archive.log_exchange(name, message.text, answer.steps, answer.text)
            except OSError:
                log.exception("Impossible d'écrire le journal des conversations")

    async def audio(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._is_allowed(update):
            return
        message = update.effective_message
        attachment, suffix = _get_attachment(message)

        if attachment.file_size and attachment.file_size > MAX_FILE_SIZE:
            await message.reply_text(
                "Ce fichier dépasse 20 Mo, la limite de Telegram pour les bots. "
                "Essayez avec un enregistrement plus court."
            )
            return

        memo_name = _memo_name(attachment)
        # Diagnostic : ce que Telegram transmet avec le fichier (aide à régler les noms)
        log.info(
            "Fichier reçu : type=%s, nom=%r, titre=%r, format=%s",
            type(attachment).__name__,
            getattr(attachment, "file_name", None),
            getattr(attachment, "title", None),
            getattr(attachment, "mime_type", None),
        )
        log.info("⏳ Mémo reçu%s, transcription en cours…", f" : « {memo_name} »" if memo_name else "")
        status = await message.reply_text("⏳ Mémo reçu, transcription en cours…")
        await self._quietly(message.chat.send_action(ChatAction.TYPING), "indicateur")
        try:
            # Dossier temporaire : l'audio est effacé dès la fin du traitement
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / f"memo{suffix}"
                tg_file = await attachment.get_file()
                await tg_file.download_to_drive(path)
                if not memo_name:
                    memo_name = _file_metadata_title(path)
                # Whisper bloque le processeur : on le lance dans un thread
                # pour que le bot reste réactif pendant la transcription.
                result = await asyncio.to_thread(self.transcriber.transcribe, str(path))
        except Exception:
            log.exception("Échec de la transcription")
            await self._quietly(
                status.edit_text(
                    "Désolé, je n'ai pas réussi à transcrire ce mémo. Réessayez plus tard."
                ),
                "message d'erreur",
            )
            return

        log.info(
            "Mémo transcrit : %.0f s d'audio en %.1f s",
            result.audio_duration,
            result.processing_time,
        )

        if not result.text:
            await self._quietly(status.delete(), "effacer le statut")
            await self._send(message, "Je n'ai pas entendu de parole dans ce mémo.")
            return

        # Relecture par le LLM local ; en cas de problème, on envoie le texte brut
        text, notes, timing, title = result.text, [], "", ""
        if self.proofreader and result.language != "fr":
            # La relecture est écrite pour le français : une autre langue garde le texte de Whisper
            log.info("Langue détectée : %s, relecture ignorée (réservée au français)", result.language)
        if self.proofreader and result.language == "fr":
            log.info("✍️ Relecture du texte en cours…")
            await self._quietly(status.edit_text("✍️ Relecture du texte…"), "statut")
            await self._quietly(message.chat.send_action(ChatAction.TYPING), "indicateur")
            try:
                proof = await self.proofreader.proofread(result.text, memo_name)
                text, notes, title = proof.text, proof.notes, proof.title
                timing = f", relu en {_format_duration(proof.processing_time)}"
                log.info("Texte relu en %.1f s", proof.processing_time)
            except Exception as exc:
                # Le type d'erreur aide au diagnostic (ex. ReadTimeout = modèle trop lent)
                log.warning(
                    "Relecture impossible, envoi du texte brut : %s %s", type(exc).__name__, exc
                )
                notes = ["Relecture automatique indisponible : voici le texte brut."]
        # Le nom choisi par l'utilisateur prime sur le titre trouvé par le LLM,
        # qui devient un sous-titre (résumé).
        summary = title if memo_name else ""
        title = memo_name or title

        # Archivage EN PREMIER : même si Telegram est injoignable ensuite,
        # le mémo n'est jamais perdu (il est dans les carnets du PC).
        if self.archive:
            try:
                self.archive.save(
                    text, result.text, title or text[:60], result.audio_duration, notes, summary
                )
            except OSError:
                log.exception("Impossible d'archiver le mémo")

        if self.log_text:
            log.info("Texte brut de Whisper :\n%s", result.text)
            log.info("Titre : %s\nTexte relu :\n%s", title, text)
            for note in notes:
                log.info("À vérifier : %s", note)

        await self._quietly(status.delete(), "effacer le statut")

        header = (
            (f"📝 « {title} »\n" if title else "📝 ")
            + (f"{summary}\n" if summary else "")
            + f"Mémo de {_format_duration(result.audio_duration)} "
            f"(transcrit en {_format_duration(result.processing_time)}{timing}) :"
        )
        await self._send(message, header)
        await self._send_long(message, text)

        if notes:
            await self._send(message, "📌 À vérifier :\n" + "\n".join(f"• {n}" for n in notes))
        if self.show_raw and text != result.text:
            await self._send(message, "🔎 Texte brut de Whisper, avant relecture :")
            await self._send_long(message, result.text)
        log.info("📤 Texte envoyé%s", f" : « {title} »" if title else "")


def run() -> int:
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s : %(message)s", level=logging.INFO
    )
    # httpx écrit les adresses appelées, qui contiennent le jeton du bot :
    # on le fait taire pour ne jamais afficher le jeton dans les logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    log.info("DST version %s : démarrage", __version__)
    config = TelegramConfig()
    if not config.token:
        log.error("TELEGRAM_BOT_TOKEN est vide : renseignez-le dans le fichier .env")
        return 1
    if not config.allowed_user_ids:
        log.warning(
            "TELEGRAM_ALLOWED_USER_IDS est vide : tout le monde sera refusé. "
            "Écrivez au bot pour connaître votre identifiant."
        )

    transcriber = Transcriber()
    log.info(
        "Modèle %s chargé sur %s en %.1f s",
        transcriber.config.model,
        transcriber.config.device,
        transcriber.load_time,
    )

    llm_config = LLMConfig()
    proofreader = Proofreader(llm_config) if llm_config.enabled else None

    async def prepare(_: Application) -> None:
        # Au démarrage : télécharge le modèle de relecture s'il manque
        if proofreader:
            try:
                await proofreader.ensure_model()
                await proofreader.warm_up()
            except Exception as exc:
                log.error(
                    "Ollama injoignable (%s) : les textes seront envoyés sans relecture", exc
                )

    agent_config = AgentConfig()
    archive = Archive(agent_config.archive_dir)
    log.info("Carnets : %d mémo(s) archivé(s)", len(archive.all()))
    agent = CarnetAgent(archive, llm_config) if agent_config.enabled and proofreader else None

    bot = DSTBot(
        config,
        transcriber,
        proofreader,
        llm_config.show_raw,
        archive,
        agent,
        agent_config.show_steps,
        llm_config.log_text,
    )
    app = (
        Application.builder()
        .token(config.token)
        .post_init(prepare)
        # Délais plus larges : une connexion lente ne doit pas faire échouer un envoi
        .connect_timeout(20)
        .read_timeout(30)
        .write_timeout(30)
        .build()
    )

    async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        # Erreur imprévue : une ligne claire dans les logs, le bot continue de tourner
        if isinstance(context.error, NetworkError):
            # Coupure passagère avec Telegram : la bibliothèque réessaie toute seule
            log.warning("Connexion à Telegram interrompue, nouvel essai automatique : %s", context.error)
            return
        log.error("Erreur pendant le traitement : %s", context.error, exc_info=context.error)

    app.add_error_handler(on_error)
    app.add_handler(CommandHandler("start", bot.start))
    app.add_handler(MessageHandler(AUDIO_FILTER, bot.audio))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, bot.text))

    log.info("Bot prêt : en attente de mémos (Ctrl+C pour arrêter)")
    # Les messages envoyés pendant que le PC était éteint sont traités au démarrage
    # (Telegram les conserve 24 h).
    app.run_polling(allowed_updates=Update.ALL_TYPES)
    return 0


if __name__ == "__main__":
    sys.exit(run())
