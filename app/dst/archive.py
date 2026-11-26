"""Archive des mémos : un fichier Markdown par mémo, dans un dossier du PC.

Les fichiers restent lisibles et modifiables à la main (Bloc-notes, Obsidian...).
C'est aussi la « mémoire » dans laquelle l'agent cherche pour répondre aux questions.
"""

import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

RAW_MARKER = "\n\n---\nTexte brut de Whisper (avant relecture) :\n\n"


@dataclass
class Memo:
    id: str
    title: str
    received_at: str
    text: str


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


class Archive:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, text: str, raw_text: str, title: str, audio_duration: float) -> str:
        now = datetime.now()
        memo_id = now.strftime("%Y-%m-%d_%H%M%S")
        body = (
            "---\n"
            f"titre: {title}\n"
            f"recu_le: {now:%Y-%m-%d %H:%M}\n"
            f"duree_audio: {audio_duration:.0f} s\n"
            "---\n\n"
            f"{text}\n"
        )
        if raw_text and raw_text != text:
            body += RAW_MARKER + raw_text + "\n"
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
        text = text.split(RAW_MARKER.strip(), 1)[0].strip().removesuffix("---").strip()
        return Memo(path.stem, meta.get("titre", ""), meta.get("recu_le", ""), text)

    def all(self) -> list[Memo]:
        return [self._load(p) for p in sorted(self.root.glob("*.md"))]

    def read(self, memo_id: str) -> Memo | None:
        path = self.root / f"{Path(memo_id).stem}.md"  # Path().stem : pas de ../
        return self._load(path) if path.is_file() else None

    def search(self, query: str, limit: int = 5) -> list[tuple[Memo, list[str]]]:
        """Recherche par mots-clés, sans tenir compte des accents ni des majuscules."""
        words = [w for w in _normalize(query).split() if len(w) >= 3]
        results = []
        for memo in self.all():
            normalized = _normalize(memo.title + " " + memo.text)
            score = sum(normalized.count(w) for w in words)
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
