"""Relecture de la transcription par un modèle de langage local (Ollama).

Whisper écrit ce qu'il entend : il confond les homophones (« fin » / « faim »),
oublie des accords et ponctue mal un texte dicté en style télégraphique.
Le LLM corrige ces erreurs de forme, sans jamais toucher au fond.
"""

import os
import json
import logging
import time
from dataclasses import dataclass, field

import httpx

from .config import LLMConfig

log = logging.getLogger("dst.proofreader")

SYSTEM_PROMPT = """\
Tu relis la transcription automatique d'un mémo vocal dicté en français.
Elle vient d'une reconnaissance vocale : elle contient des mots mal entendus \
(homophones), des accords oubliés et presque pas de ponctuation.

Ton travail :
1. Remplace les mots mal entendus par le mot que la personne a voulu dire, \
quand le contexte le rend clair (« la fin se fait sentir » → « la faim se fait sentir »).
2. Corrige l'orthographe et les accords (plusieurs voyageurs : « arrivé » → « arrivés »).
3. Ponctue : le texte est souvent une suite de notes de carnet. Garde ce style \
télégraphique, mais termine chaque note par un point et mets une majuscule au début. \
Une énumération reste dans la même phrase, avec des virgules \
(« Panne d'eau chaude, d'électricité dans les douches. »).
4. Vocabulaire : si un mot ressemble à un mot de la liste de vocabulaire, \
utilise l'orthographe exacte de la liste, sans le signaler.

Interdits :
- Ne change pas le sens, les faits, les chiffres, les dates ni l'ordre des notes.
- N'ajoute rien, ne résume rien, ne supprime rien, ne reformule pas.
- Un mot inhabituel mais plausible reste tel quel : il peut être vrai.

Titre : donne aussi un titre court (moins de 12 mots) qui situe le mémo : \
la date et le lieu ou le sujet principal s'ils sont mentionnés.

Remarques : signale seulement ce que tu n'as PAS pu corriger avec certitude \
(mot incompréhensible, nom inconnu), ou un passage qui ne semble pas faire \
partie de la dictée (conversation en arrière-plan). Ne liste pas tes corrections. \
Une remarque = une phrase courte. S'il n'y a rien à signaler, la liste est vide.
"""

CONTEXT_PROMPT = "Contexte des mémos : {context}"
GLOSSARY_PROMPT = "Liste de vocabulaire (orthographe exacte) : {glossary}"

# Un exemple concret vaut mieux qu'une longue consigne : on montre au modèle
# le résultat attendu sur un petit texte inventé.
EXAMPLE_INPUT = (
    "jeudi départ 9h la fin se fait sentir, arrivé au refuge de Plambelle vers midi, "
    "mouillé, gelé, on mange un morceau de conté, le gardien nous dis que la route "
    "est coupé, repos"
)
EXAMPLE_OUTPUT = {
    "titre": "Jeudi : arrivée au refuge de Plambelle sous la pluie",
    "texte": (
        "Jeudi. Départ 9h. La faim se fait sentir. Arrivés au refuge de Plambelle "
        "vers midi. Mouillés, gelés. On mange un morceau de comté. Le gardien nous "
        "dit que la route est coupée. Repos."
    ),
    "remarques": ["« Plambelle » : nom de lieu inconnu, orthographe à vérifier."],
}
EXAMPLE_CONTEXT = "(Pour cet exemple : deux randonneurs.)"

# Réponse imposée au modèle (sorties structurées d'Ollama)
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "titre": {"type": "string"},
        "texte": {"type": "string"},
        "remarques": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["titre", "texte", "remarques"],
}

# Garde-fou : un texte relu beaucoup plus court ou plus long que l'original
# signifie que le modèle a résumé ou inventé. On garde alors le texte brut.
MIN_LENGTH_RATIO = 0.8
MAX_LENGTH_RATIO = 1.25


@dataclass
class Proofreading:
    text: str
    notes: list[str] = field(default_factory=list)
    processing_time: float = 0.0
    title: str = ""


class ProofreaderError(Exception):
    pass


class Proofreader:
    def __init__(self, config: LLMConfig | None = None):
        self.config = config or LLMConfig()
        # Le premier appel peut être long : chargement du modèle en mémoire vidéo
        self.client = httpx.AsyncClient(base_url=self.config.url, timeout=300)

    async def ensure_model(self) -> None:
        """Télécharge le modèle au premier lancement (quelques Go, une seule fois)."""
        response = await self.client.post("/api/show", json={"model": self.config.model})
        if response.status_code == 200:
            log.info("Modèle de relecture %s disponible", self.config.model)
            return

        log.info("Téléchargement du modèle %s (une seule fois)…", self.config.model)
        last_percent = -10
        async with self.client.stream(
            "POST", "/api/pull", json={"model": self.config.model}, timeout=None
        ) as stream:
            async for line in stream.aiter_lines():
                if not line:
                    continue
                status = json.loads(line)
                if "error" in status:
                    raise ProofreaderError(status["error"])
                total, done = status.get("total"), status.get("completed")
                if total and done:
                    percent = int(done * 100 / total)
                    if percent >= last_percent + 10:
                        log.info("  %s : %d %%", status.get("status", ""), percent)
                        last_percent = percent
        log.info("Modèle %s téléchargé", self.config.model)

    def _options(self) -> dict:
        options = {"num_ctx": self.config.num_ctx}
        if self.config.think:
            # Réglages recommandés par Qwen en mode réflexion : une température
            # à 0 peut le faire « réfléchir » en boucle sans jamais répondre.
            options.update(temperature=0.6, top_p=0.95, top_k=20)
            # Plafond de jetons (réflexion + réponse) : jamais de boucle sans fin
            options["num_predict"] = 6000
        else:
            options["temperature"] = 0  # pas de créativité
            options["num_predict"] = 3000
        return options

    async def warm_up(self) -> None:
        """Charge le modèle en mémoire dès le démarrage, puis vérifie qu'il est sur le GPU.

        Si Ollama démarre avant que Docker ait accès à la carte graphique (au
        démarrage du PC, par exemple), il se rabat sur le processeur : la
        relecture devient 20 fois plus lente. On le détecte et on le dit.
        """
        await self.client.post(
            "/api/generate",
            json={
                "model": self.config.model,
                "prompt": "",
                "keep_alive": "30m",
                # Même mémoire de travail que la relecture et l'agent : le modèle est
                # chargé une seule fois, avec sa taille réelle, et vérifié comme tel.
                "options": {"num_ctx": self.config.num_ctx},
            },
        )
        response = await self.client.get("/api/ps")
        for model in response.json().get("models", []):
            if model.get("name") != self.config.model and model.get("model") != self.config.model:
                continue
            size, vram = model.get("size", 0), model.get("size_vram", 0)
            if os.getenv("WHISPER_DEVICE", "cuda") == "cpu":
                # Variante processeur (dst-cpu) : pas de GPU, c'est voulu
                log.info("Modèle %s chargé en mode processeur (relecture plus lente, c'est normal)", self.config.model)
            elif size and vram >= size:
                log.info("Modèle %s chargé à 100 %% sur le GPU", self.config.model)
            else:
                percent = int(vram * 100 / size) if size else 0
                log.warning(
                    "ATTENTION : modèle %s chargé à seulement %d %% sur le GPU "
                    "(relecture très lente). Si la carte graphique a assez de mémoire "
                    "libre, relancez Ollama : docker compose restart ollama",
                    self.config.model,
                    percent,
                )

    async def proofread(self, raw_text: str, memo_name: str = "") -> Proofreading:
        start = time.perf_counter()
        system = SYSTEM_PROMPT
        if self.config.context.strip():
            system += "\n" + CONTEXT_PROMPT.format(context=self.config.context)
        if self.config.glossary.strip():
            system += "\n" + GLOSSARY_PROMPT.format(glossary=self.config.glossary)
        if memo_name:
            system += f"\nNom donné à ce mémo par son auteur : {memo_name}"

        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"{EXAMPLE_CONTEXT}\n{EXAMPLE_INPUT}"},
                {
                    "role": "assistant",
                    "content": json.dumps(EXAMPLE_OUTPUT, ensure_ascii=False),
                },
                {"role": "user", "content": raw_text},
            ],
            "format": RESPONSE_SCHEMA,
            # Réflexion avant réponse : plus juste mais plus lent (réglable)
            "think": self.config.think,
            "stream": False,
            "options": self._options(),
            "keep_alive": "30m",  # garde le modèle chargé entre deux mémos
        }
        response = await self.client.post("/api/chat", json=payload)
        if response.status_code == 400 and "think" in response.text:
            # Certains modèles (gemma3...) ne connaissent pas l'option « think »
            payload.pop("think")
            response = await self.client.post("/api/chat", json=payload)
        if response.status_code != 200:
            raise ProofreaderError(f"Ollama a répondu {response.status_code} : {response.text[:200]}")

        body = response.json()
        # Statistiques d'Ollama (en nanosecondes) : utiles pour comprendre une lenteur
        load_s = body.get("load_duration", 0) / 1e9
        tokens = body.get("eval_count", 0)
        eval_s = body.get("eval_duration", 0) / 1e9
        log.info(
            "Ollama : chargement %.1f s, %d jetons générés à %.0f jetons/s",
            load_s,
            tokens,
            tokens / eval_s if eval_s else 0,
        )

        try:
            data = json.loads(body["message"]["content"])
            text = data["texte"].strip()
            notes = [n.strip() for n in data.get("remarques", []) if n.strip()]
            title = str(data.get("titre", "")).strip().replace("\n", " ")
        except (KeyError, TypeError, ValueError) as exc:
            raise ProofreaderError("réponse du modèle illisible") from exc

        ratio = len(text) / max(len(raw_text), 1)
        if not MIN_LENGTH_RATIO <= ratio <= MAX_LENGTH_RATIO:
            raise ProofreaderError(f"longueur suspecte du texte relu (x{ratio:.2f})")

        return Proofreading(text, notes, time.perf_counter() - start, title)
