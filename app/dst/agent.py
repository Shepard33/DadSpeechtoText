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
# Nombre de mémos renvoyés en entier par une recherche (limite la mémoire utilisée)
MAX_FULL_RESULTS = 3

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
mémos un par un (list_memos, puis read_memo).
3. Lis attentivement le texte trouvé : distingue une halte ou un abri d'un \
moment de la nuit, une étape d'une destination finale.
4. Réponds en français, simplement et brièvement, comme à un proche. \
Appuie-toi UNIQUEMENT sur ce que disent les mémos : n'invente rien. \
Si l'information n'y est pas, dis-le gentiment.
5. Quand c'est utile, précise de quel jour du carnet vient l'information.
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
        # Puis le texte complet des premiers : le modèle ne doit pas répondre
        # à partir d'un morceau de phrase sorti de son contexte.
        lines.append("")
        lines += [
            f"=== Mémo id={memo.id} | {memo.title} ===\n{memo.text}\n"
            for memo, _ in results[:MAX_FULL_RESULTS]
        ]
        if len(results) > MAX_FULL_RESULTS:
            lines.append("(Pour les autres mémos de la liste, utilise read_memo.)")
        return "\n".join(lines)

    def _read_memo(self, memo_id: str = "") -> str:
        memo = self.archive.read(memo_id)
        if memo is None:
            return f"Aucun mémo avec l'identifiant « {memo_id} »."
        return f"Titre : {memo.title}\nReçu le : {memo.received_at}\n\n{memo.text}"

    def _list_memos(self) -> str:
        memos = self.archive.all()
        if not memos:
            return "Les carnets sont vides pour l'instant."
        return "\n".join(f"- id={m.id} | {m.title} | reçu le {m.received_at}" for m in memos)

    def _run_tool(self, name: str, args: dict) -> str:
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
                messages.append(
                    {"role": "tool", "tool_name": name, "content": self._run_tool(name, args)}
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
    return f"🛠️ {name}"
