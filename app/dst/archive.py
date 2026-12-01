"""Archive des mémos : un fichier Markdown par mémo, dans un dossier du PC.

Les fichiers restent lisibles et modifiables à la main (Bloc-notes, Obsidian...).
C'est aussi la « mémoire » dans laquelle l'agent cherche pour répondre aux questions.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# Petits mots trop fréquents pour servir à une recherche
STOP_WORDS = {
    "le", "la", "les", "un", "une", "des", "de", "du", "au", "aux", "et", "ou",
    "en", "on", "a", "il", "ils", "nous", "vous", "je", "ce", "ces", "qui", "que",
    "quoi", "est", "sont", "pour", "par", "sur", "dans", "avec", "pas", "ne", "se",
    "sa", "son", "ses", "mon", "ma", "mes", "y", "l", "d", "qu", "s",
}

RAW_MARKER = "\n\n---\nTexte brut de Whisper (avant relecture) :\n\n"
NOTES_MARKER = "\n\n---\nPoints à vérifier (relecture) :\n\n"


@dataclass
class Memo:
    id: str
    title: str
    received_at: str
    text: str
    summary: str = ""


def _normalize(text: str) -> str:
    """Minuscules et sans accents : « Aumont-Aubrac » et « aumont aubrac » se retrouvent.

    Garde la même longueur que le texte d'origine (un caractère pour un caractère),
    pour pouvoir découper des extraits au bon endroit.
    """
    out = []
    for char in text.lower():
        base = unicodedata.normalize("NFD", char)[0]
        out.append(base if base.isalnum() else " ")
    return "".join(out)


def _fold(text: str) -> str:
    """Tolère les fautes de doublement : « alligot » et « aligot » deviennent « aligot »."""
    return re.sub(r"([a-z])\1+", r"\1", text)


class Archive:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def save(
        self,
        text: str,
        raw_text: str,
        title: str,
        audio_duration: float,
        notes: list[str] | None = None,
        summary: str = "",
    ) -> str:
        now = datetime.now()
        memo_id = now.strftime("%Y-%m-%d_%H%M%S")
        body = (
            "---\n"
            f"titre: {title}\n"
            + (f"resume: {summary}\n" if summary else "")
            + f"recu_le: {now:%Y-%m-%d %H:%M}\n"
            f"duree_audio: {audio_duration:.0f} s\n"
            "---\n\n"
            f"{text}\n"
        )
        if raw_text and raw_text != text:
            body += RAW_MARKER + raw_text + "\n"
        if notes:
            body += NOTES_MARKER + "\n".join(f"- {n}" for n in notes) + "\n"
        (self.root / f"{memo_id}.md").write_text(body, encoding="utf-8")
        return memo_id

    def _load(self, path: Path) -> Memo:
        content = path.read_text(encoding="utf-8")
        meta, text = {}, content
        if content.startswith("---\n"):
            header, _, text = content[4:].partition("\n---\n")
            for line in header.splitlines():
                key, _, value = line.partition(":")
                meta[key.strip()] = value.strip()
        for marker in (RAW_MARKER, NOTES_MARKER):
            text = text.split(marker.strip(), 1)[0]
        text = text.strip().removesuffix("---").strip()
        return Memo(
            path.stem, meta.get("titre", ""), meta.get("recu_le", ""), text, meta.get("resume", "")
        )

    def log_exchange(self, user: str, question: str, steps: list[str], answer: str) -> None:
        """Journal des questions posées à l'agent : un fichier par jour, sur le PC."""
        folder = self.root / "conversations"
        folder.mkdir(exist_ok=True)
        now = datetime.now()
        entry = f"## {now:%H:%M} — {user}\n\n**Question :** {question}\n\n"
        if steps:
            entry += "**Étapes de l'agent :**\n" + "\n".join(f"- {s}" for s in steps) + "\n\n"
        entry += f"**Réponse :** {answer}\n\n"
        with (folder / f"{now:%Y-%m-%d}.md").open("a", encoding="utf-8") as journal:
            journal.write(entry)

    def all(self) -> list[Memo]:
        return [self._load(p) for p in sorted(self.root.glob("*.md"))]

    def read(self, memo_id: str) -> Memo | None:
        path = self.root / f"{Path(memo_id).stem}.md"  # Path().stem : pas de ../
        return self._load(path) if path.is_file() else None

    def search(self, query: str, limit: int | None = None) -> list[tuple[Memo, list[str]]]:
        """Recherche par mots-clés, sans tenir compte des accents ni des majuscules."""
        # Mots d'au moins 2 lettres, et tous les nombres (« jour 3 »)
        words = [
            w for w in _normalize(query).split()
            if (len(w) >= 2 or w.isdigit()) and w not in STOP_WORDS
        ]
        # Pluriels : « kms » trouve « km », « lentilles » trouve « lentille »
        words = [w[:-1] if len(w) > 2 and w.endswith("s") else w for w in words]
        words = [w if w.isdigit() else _fold(w) for w in words]
        results = []
        for memo in self.all():
            # Le titre compte double : c'est là que figurent « Année II jour 3 »
            title = " " + _fold(_normalize(memo.title + " " + memo.summary)) + " "
            normalized = " " + _fold(_normalize(memo.text)) + " "
            score = sum(
                2 * title.count(f" {w} ")
                # Un nombre doit correspondre exactement (« 3 » ne doit pas trouver « 13h »)
                + (normalized.count(f" {w} ") if w.isdigit() else normalized.count(w))
                for w in words
            )
            if score:
                results.append((score, memo))
        results.sort(key=lambda r: r[0], reverse=True)
        return [(memo, self._snippets(memo.text, words)) for _, memo in results[:limit]]

    @staticmethod
    def _snippets(text: str, words: list[str], width: int = 150) -> list[str]:
        """Extraits autour des mots trouvés, pour que l'agent juge sans tout lire."""
        normalized = _normalize(text)
        snippets = []
        for word in words:
            pos = normalized.find(word)
            if pos >= 0:
                start = max(0, pos - width)
                snippets.append("…" + text[start : pos + width].strip() + "…")
            if len(snippets) == 2:
                break
        return snippets
