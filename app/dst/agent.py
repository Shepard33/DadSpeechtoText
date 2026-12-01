"""Agent « carnets » : répond aux questions sur les mémos archivés.

Le modèle de langage reçoit la question et des outils (lister, chercher, lire
les mémos). Il décide lui-même quels outils appeler et dans quel ordre, lit
les résultats, puis rédige sa réponse : c'est la boucle d'un agent.
"""

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import date

import httpx

from .archive import Archive
from .config import LLMConfig

log = logging.getLogger("dst.agent")

# Nombre maximum d'allers-retours entre le modèle et les outils
MAX_STEPS = 6
# Nombre maximum de mémos examinés un par un (examine_memos)
MAX_EXAMINED = 20

EXAMINE_PROMPT = """\
Tu lis UN SEUL mémo d'un carnet de voyage. Réponds à la question uniquement \
d'après CE mémo. Si le mémo n'en parle pas, « pertinent » vaut false. \
Sinon, « pertinent » vaut true et « resume » est une phrase courte qui rapporte \
ce que dit le mémo à ce sujet, avec ses propres mots, sans rien ajouter ni deviner.
"""

EXAMINE_SCHEMA = {
    "type": "object",
    "properties": {"pertinent": {"type": "boolean"}, "resume": {"type": "string"}},
    "required": ["pertinent", "resume"],
}

# Indices d'une question qui porte sur plusieurs jours : on oriente vers examine_memos
WIDE_QUESTION_HINTS = (
    "tous les", "toutes les", "chaque", "combien de fois", "quels jours",
    "quel jour", "quelles", "quels", "où ", "ou avons", "liste",
)

# Taille maximale (en caractères) des mémos renvoyés en entier par une recherche.
# Environ 3 500 jetons : de quoi lire tous les mémos concernés sans saturer le modèle.
MAX_RESULT_CHARS = 14000

SYSTEM_PROMPT = """\
Tu es DST, l'assistant des carnets de voyage d'une personne âgée. \
Ses carnets sont des mémos vocaux transcrits, que tu peux consulter avec tes outils. \
Tu ne connais RIEN de ces carnets sans tes outils : cherche TOUJOURS avant de répondre.

Pour répondre :
1. Cherche dans les mémos (search_memos) avec UN ou DEUX mots-clés, \
choisis parmi les mots que l'auteur a pu employer dans son carnet, \
pas forcément ceux de la question. Les carnets sont écrits en style télégraphique : \
pour « dormir », cherche plutôt « gîte », « lit » ou « dortoir » ; \
pour « manger », plutôt « repas », « resto » ou le nom d'un plat. \
Pour les distances, cherche « km » et aussi « kilomètres ».
2. Si la recherche ne donne rien, essaie d'autres mots-clés, puis lis les \
mémos un par un (list_memos, puis read_memo). \
Les mémos portent souvent un nom choisi par l'auteur (« Année II jour 3… ») : \
pour une question sur un jour ou une année précise, commence par list_memos \
pour trouver le bon mémo, puis lis-le avec read_memo.
3. Lis attentivement CHAQUE mémo trouvé : distingue une halte ou un abri d'un \
moment de la nuit, le repas de midi de celui du soir, une étape d'une destination finale.
4. Pour une question qui porte sur plusieurs jours (« tous les jours », « chaque fois », \
« combien de fois », « où… », « quels jours »), utilise examine_memos : il pose \
la question à chaque mémo séparément et te renvoie ce que dit chacun. \
Puis donne la réponse jour par jour, d'après cette liste.
5. Réponds en français, simplement, comme à un proche. \
Appuie-toi UNIQUEMENT sur ce que disent les mémos. N'invente rien, ne devine rien : \
pas de « probablement », pas de « sans doute ». Si un détail n'est pas écrit, \
ne le donne pas. Si l'information n'y est pas, dis-le simplement.
6. Indique de quel mémo (jour, date) vient chaque information.
{context}
Date d'aujourd'hui : {today}.
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_memos",
            "description": "Cherche des mots-clés dans tous les mémos. "
            "Renvoie le texte complet des mémos qui les contiennent.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Un ou quelques mots-clés (lieu, plat, personne...)",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "examine_memos",
            "description": "Pose une question à chaque mémo séparément (un par un) et "
            "renvoie ce que dit chaque mémo concerné. À utiliser pour les questions "
            "qui portent sur plusieurs jours.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "La question à poser"},
                    "query": {
                        "type": "string",
                        "description": "Mots-clés pour choisir les mémos à examiner "
                        "(vide = tous les mémos)",
                    },
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_memo",
            "description": "Lit le texte complet d'un mémo à partir de son identifiant.",
            "parameters": {
                "type": "object",
                "properties": {
                    "memo_id": {"type": "string", "description": "Identifiant du mémo"}
                },
                "required": ["memo_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_memos",
            "description": "Liste tous les mémos (identifiant, titre, date de réception).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


@dataclass
class AgentAnswer:
    text: str
    steps: list[str] = field(default_factory=list)
    processing_time: float = 0.0


class CarnetAgent:
    def __init__(self, archive: Archive, config: LLMConfig | None = None):
        self.archive = archive
        self.config = config or LLMConfig()
        self.client = httpx.AsyncClient(base_url=self.config.url, timeout=300)

    # --- Outils mis à disposition du modèle ---

    def _search_memos(self, query: str = "") -> str:
        results = self.archive.search(query)
        if not results:
            # Rien trouvé : on donne la liste, pour que le modèle lise les mémos
            return (
                f"Aucun mémo ne contient « {query} ». Essaie d'autres mots-clés, "
                "ou lis les mémos de cette liste :\n" + self._list_memos()
            )
        # D'abord la liste COMPLÈTE des mémos trouvés (pour « quels carnets parlent de… »)
        lines = [f"{len(results)} mémo(s) contiennent « {query} » :"]
        lines += [f"- id={memo.id} | {memo.title}" for memo, _ in results]
        lines.append("")
        # Puis le texte complet du plus grand nombre possible de ces mémos :
        # le modèle ne doit jamais répondre à partir d'un morceau sorti de son contexte.
        budget, shown = MAX_RESULT_CHARS, 0
        for memo, _ in results:
            block = f"=== Mémo id={memo.id} | {memo.title} ===\n{memo.text}\n"
            if len(block) > budget and shown:
                break
            lines.append(block)
            budget -= len(block)
            shown += 1
        if shown < len(results):
            lines.append(
                f"({len(results) - shown} autre(s) mémo(s) de la liste à lire avec read_memo.)"
            )
        return "\n".join(lines)

    def _read_memo(self, memo_id: str = "") -> str:
        memo = self.archive.read(memo_id)
        if memo is None:
            return f"Aucun mémo avec l'identifiant « {memo_id} »."
        summary = f"Résumé : {memo.summary}\n" if memo.summary else ""
        return f"Titre : {memo.title}\n{summary}\n{memo.text}"

    def _list_memos(self) -> str:
        memos = self.archive.all()
        if not memos:
            return "Les carnets sont vides pour l'instant."
        return "\n".join(
            f"- id={m.id} | {m.title}" + (f" ({m.summary})" if m.summary else "")
            for m in memos
        )

    async def _examine_memos(self, question: str = "", query: str = "") -> str:
        """Examen un par un : un petit modèle se perd dans dix mémos lus d'un coup,
        mais répond bien à une question précise sur un seul mémo à la fois."""
        memos = [m for m, _ in self.archive.search(query)] if query.strip() else []
        if not memos:
            memos = self.archive.all()
        # Ordre des carnets (et non ordre de pertinence) : la réponse suit les jours
        memos = sorted(memos, key=lambda m: m.id)[:MAX_EXAMINED]
        if not memos:
            return "Les carnets sont vides pour l'instant."

        found = []
        for memo in memos:
            response = await self.client.post(
                "/api/chat",
                json={
                    "model": self.config.model,
                    "messages": [
                        {"role": "system", "content": EXAMINE_PROMPT},
                        {
                            "role": "user",
                            "content": f"Mémo « {memo.title} » :\n{memo.text}\n\n"
                            f"Question : {question}",
                        },
                    ],
                    "format": EXAMINE_SCHEMA,
                    "think": False,
                    "stream": False,
                    "options": {"temperature": 0, "num_ctx": self.config.num_ctx},
                    "keep_alive": "30m",
                },
            )
            try:
                data = json.loads(response.json()["message"]["content"])
            except (KeyError, ValueError):
                continue
            if data.get("pertinent") and str(data.get("resume", "")).strip():
                found.append(f"- {memo.title} : {data['resume'].strip()}")

        header = f"{len(memos)} mémo(s) examiné(s) un par un, {len(found)} concerné(s)."
        if not found:
            return header + " Aucun ne parle de ce sujet."
        return header + "\n" + "\n".join(found)

    async def _run_tool(self, name: str, args: dict) -> str:
        if name == "examine_memos":
            try:
                return await self._examine_memos(**args)
            except TypeError:
                return f"Paramètres invalides pour {name} : {args}"
        tools = {
            "search_memos": self._search_memos,
            "read_memo": self._read_memo,
            "list_memos": self._list_memos,
        }
        if name not in tools:
            return f"Outil inconnu : {name}"
        try:
            return tools[name](**args)
        except TypeError:
            return f"Paramètres invalides pour {name} : {args}"

    # --- Boucle de l'agent ---

    async def ask(self, question: str) -> AgentAnswer:
        start = time.perf_counter()
        context = f"Contexte des carnets : {self.config.context}\n" if self.config.context else ""
        messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT.format(context=context, today=date.today()),
            },
            {"role": "user", "content": question},
        ]
        if any(hint in f" {question.lower()} " for hint in WIDE_QUESTION_HINTS):
            # Question sur plusieurs jours : on oriente le modèle vers l'examen un par un
            messages[-1]["content"] += (
                "\n(Cette question porte sur plusieurs jours : utilise examine_memos.)"
            )
        steps = []

        for _ in range(MAX_STEPS):
            response = await self.client.post(
                "/api/chat",
                json={
                    "model": self.config.model,
                    "messages": messages,
                    "tools": TOOLS,
                    "think": False,
                    "stream": False,
                    "options": {"temperature": 0.2, "num_ctx": self.config.num_ctx},
                    "keep_alive": "30m",
                },
            )
            response.raise_for_status()
            message = response.json()["message"]
            messages.append(message)

            calls = message.get("tool_calls") or []
            if not calls and not steps:
                # Garde-fou : un petit modèle « oublie » parfois ses outils et répond
                # de mémoire. Interdit : on le relance pour qu'il cherche d'abord.
                log.info("Réponse sans recherche : l'agent est relancé")
                messages.append(
                    {
                        "role": "user",
                        "content": "Tu n'as pas encore cherché dans les mémos. "
                        "Utilise d'abord tes outils (search_memos, ou list_memos "
                        "puis read_memo) avant de répondre.",
                    }
                )
                continue
            if not calls:
                # Plus d'outil demandé : le modèle a rédigé sa réponse finale
                answer = message.get("content", "").strip()
                return AgentAnswer(answer, steps, time.perf_counter() - start)

            for call in calls:
                name = call["function"]["name"]
                args = call["function"].get("arguments") or {}
                if isinstance(args, str):
                    args = json.loads(args or "{}")
                steps.append(_describe_step(name, args))
                log.info("  agent : %s", steps[-1])
                messages.append(
                    {
                        "role": "tool",
                        "tool_name": name,
                        "content": await self._run_tool(name, args),
                    }
                )

        return AgentAnswer(
            "Désolé, je n'ai pas réussi à trouver la réponse dans les carnets.",
            steps,
            time.perf_counter() - start,
        )


def _describe_step(name: str, args: dict) -> str:
    """Description lisible d'un appel d'outil (pour la démo et les logs)."""
    if name == "search_memos":
        return f"🔎 recherche « {args.get('query', '')} »"
    if name == "read_memo":
        return f"📖 lecture du mémo {args.get('memo_id', '')}"
    if name == "list_memos":
        return "📚 liste des mémos"
    if name == "examine_memos":
        query = args.get("query", "")
        return f"🔍 examen des mémos un par un{f' (« {query} »)' if query else ''}"
    return f"🛠️ {name}"
