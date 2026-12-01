# DST – DadSpeechToText

**L'agent IA local qui transforme les mémos vocaux de mon père en notes et en actions, sans cloud.**

> 🇬🇧 *DadSpeechToText is a fully local AI agent: my father records voice memos on his iPhone, sends them to a Telegram bot, and gets back a clean, punctuated transcript with a summary and suggested actions. Speech recognition (Whisper) and language processing (local LLM) run on a home PC with an NVIDIA GPU – no cloud AI, no subscription. One `docker compose up` to run it.*

> 🚧 **Projet en cours** – réalisé pour l'[ASUS Agent Computer Challenge](https://www.asus.com/microsite/agent-computer/fr/) (catégorie *Developer*).

---

## Le problème

Mon père enregistre beaucoup de choses avec l'app **Dictaphone de son iPhone**. Il y a notamment la relecture à voix haute de ses **carnets de pèlerinage sur le chemin de Saint-Jacques-de-Compostelle (août 1996)**.

Ces enregistrements restent ensuite dans son téléphone : pas de texte, rien à relire, rien à retrouver, rien à partager avec la famille.

Ses contraintes :
- pas d'adresse e-mail (et il n'en veut pas) ;
- il doit pouvoir s'en servir **sans aide**, avec les gestes qu'il connaît déjà ;
- ce sont des souvenirs **personnels** : ils ne doivent pas partir chez un service d'IA en ligne.

## La solution

1. Mon père envoie son mémo vocal à un **bot Telegram** (ou parle directement dans Telegram).
2. Sur un PC de la maison, **DST** :
   - transcrit l'audio en local avec **Whisper** ;
   - fait relire le texte par un **LLM local** (Ollama) : homophones, accords, ponctuation, et une liste de points « à vérifier » ;
   - **archive** chaque mémo dans un dossier du PC, comme un carnet ;
   - répond aux **questions écrites** sur les carnets (« Où avons-nous mangé l'aligot ? ») : un **agent** cherche lui-même dans les mémos avant de répondre.
3. Le résultat revient dans la conversation Telegram quelques secondes plus tard.

**Toute l'IA tourne en local.** Telegram ne sert que de canal de transport (voir [Confidentialité](#confidentialité)).

## Architecture

```mermaid
flowchart LR
    A["📱 iPhone de papa<br/>app Dictaphone + Telegram"] -->|"1. mémo vocal"| T["☁️ Serveurs Telegram<br/>transport uniquement"]
    T -->|"2. le bot récupère le mémo<br/>(connexion sortante, aucun port ouvert)"| B
    subgraph PC["🖥️ PC de la maison – un seul docker compose"]
        B["🤖 Bot DST"] --> C["🎙️ Whisper<br/>faster-whisper, GPU"]
        C --> D["🧠 LLM local (Ollama)<br/>relecture, points à vérifier"]
        D --> K[("📚 Carnets<br/>un fichier par mémo")]
        D --> B
        Q["🤖 Agent<br/>outils : chercher, lire, lister"] <--> K
        B <-->|"question écrite"| Q
    end
    B -->|"3. texte relu"| T
    T -->|"4. réponse dans la conversation"| A
```

Le PC n'a besoin d'**aucun port ouvert** ni d'aucun nom de domaine : c'est lui qui va chercher les nouveaux messages chez Telegram.

## Démarrage rapide

**Prérequis :**
- Docker Desktop (Windows/macOS) ou Docker Engine (Linux) ;
- pour l'accélération GPU : une **carte NVIDIA** avec un pilote récent (sous Linux, avec le *NVIDIA Container Toolkit*) ;
- un compte Telegram.

> ⚠️ **Compatibilité matérielle**
> - **NVIDIA (CUDA)** : testé et validé sur une RTX 5070.
> - **AMD (ROCm) et Intel** : non pris en charge par l'image actuelle. Le moteur CTranslate2 propose des versions ROCm séparées, mais **nous n'avons pas de carte AMD sous la main pour les tester**. Les contributions sont les bienvenues !
> - **Sans carte NVIDIA** (AMD, Intel, Mac…) : utiliser la variante **processeur** `dst-cpu` au lieu de `dst` (voir plus bas). Ça fonctionne partout, mais plus lentement.

### 1. Créer le bot Telegram (5 minutes, une seule fois)

1. Dans Telegram, ouvrir une conversation avec **@BotFather** et envoyer `/newbot`.
2. Choisir un nom, puis un identifiant qui finit par `bot`.
3. BotFather répond avec un **jeton** (`123456789:AAH…`). C'est le mot de passe du bot : **ne jamais le publier**.

### 2. Installer et lancer DST

> 💡 Sous Windows et macOS, **lancer Docker Desktop d'abord** et attendre « Engine running » : sans lui, aucune commande `docker` ne fonctionne. Pour un bot toujours disponible : *Settings → General → Start Docker Desktop when you sign in to your computer*. Le bot redémarre alors tout seul à chaque allumage du PC.

```bash
git clone https://github.com/Shepard33/DadSpeechToText.git
cd DadSpeechToText
cp .env.example .env          # sous Windows PowerShell : Copy-Item .env.example .env
```

Ouvrir `.env` et coller le jeton après `TELEGRAM_BOT_TOKEN=`, puis :

```bash
docker compose up -d --build              # carte NVIDIA
docker compose --profile cpu up -d dst-cpu   # ou : sans carte NVIDIA
```

Au premier lancement, le modèle Whisper (~1,6 Go) est téléchargé une seule fois et conservé dans un volume Docker.

### 3. Autoriser les utilisateurs

Le bot est **privé** : il ne répond qu'aux identifiants Telegram listés dans `.env`.

1. Chaque utilisateur envoie un message au bot : comme il n'est pas encore autorisé, le bot lui **répond avec son identifiant**.
2. Ajouter ces identifiants dans `.env`, séparés par des virgules : `TELEGRAM_ALLOWED_USER_IDS=123456789,987654321`.
3. Relancer : `docker compose up -d`.

### 4. Envoyer un mémo

Depuis l'app **Dictaphone** de l'iPhone : toucher un enregistrement, puis **… → Partager → Telegram →** choisir le bot. Quelques secondes plus tard, la transcription arrive dans la conversation. Un message vocal Telegram fonctionne aussi.

> 🔌 **Aucun port à ouvrir, aucun nom de domaine** : le bot va lui-même chercher les messages chez Telegram (connexion sortante). Si le PC était éteint, les mémos reçus entre-temps sont traités au démarrage (Telegram les conserve 24 h).

Commandes utiles :

```bash
docker compose logs -f dst      # suivre ce que fait le bot
docker compose down             # arrêter le bot

# Transcrire un fichier sans passer par Telegram (fichier déposé dans audio/) :
docker compose run --rm dst transcribe /audio/mon_memo.m4a --save
```

### Formats pris en charge

DST lit directement les fichiers audio et vidéo courants, **sans conversion préalable** : le décodage est fait par faster-whisper (via PyAV).

| Format | Exemple d'origine |
|---|---|
| `.m4a` | mémos de l'app Dictaphone de l'iPhone |
| `.ogg` (Opus) | messages vocaux Telegram |
| `.mp3`, `.wav` | enregistreurs, fichiers audio classiques |
| `.webm`, `.mp4`, `.mkv` | vidéos : seule la piste audio est utilisée |

Inutile de convertir un fichier avant de le donner à DST : la conversion fait perdre du temps (plusieurs minutes pour un enregistrement d'une heure et demie) sans améliorer le résultat.

## Choix techniques

### Une image Docker légère

Les images Whisper « toutes faites » avec GPU pèsent souvent **plus de 15 Go**, parce qu'elles embarquent PyTorch.
DST utilise **faster-whisper** (moteur CTranslate2), qui n'a pas besoin de PyTorch. Les seules bibliothèques CUDA nécessaires (cuBLAS, cuDNN) sont installées par pip.
→ **Image optimisée, sans dépendances inutiles.**

### Choix du modèle Whisper

Mesures réelles sur un mémo de 1 min 14 (RTX 5070) :

| Modèle | Temps de transcription | Qualité observée |
|---|---|---|
| `large-v3` | 13,6 s | erreurs sur un nom de lieu et une date |
| **`large-v3-turbo`** ✅ | **4,2 s** (2,7 s dans l'image DST) | noms de lieux et date corrects, ponctuation propre |

`large-v3-turbo` est **3 fois plus rapide**, meilleur sur nos enregistrements, et plus léger en mémoire vidéo, ce qui laisse de la place au LLM.

Dans l'image DST, ce mémo de 74 s est transcrit en **2,7 s, soit 27 fois plus vite que le temps réel**. La toute première transcription après le démarrage est plus lente (préchauffage du GPU) : c'est pourquoi le bot gardera le modèle chargé en permanence.

### Gestion des « hallucinations » de Whisper

Sur les silences de fin d'enregistrement, Whisper invente parfois des phrases comme *« Sous-titrage Société Radio-Canada »* (il a été entraîné sur beaucoup de vidéos sous-titrées).
DST les élimine de deux façons :
- un filtre de détection de la voix (VAD) qui ignore les silences ;
- une liste de formules parasites connues, supprimées du texte.

### Un agent qui connaît les carnets

Chaque mémo transcrit est rangé dans le dossier `carnets/` du PC : un fichier texte par mémo, avec un titre trouvé par le LLM (« Mercredi 21 août : le grand départ »). On peut l'ouvrir avec le Bloc-notes, le sauvegarder, l'imprimer.

Quand mon père **écrit une question** au bot, ce n'est plus une simple transcription : un **agent** prend le relais. Le LLM local reçoit la question et trois **outils** :

| Outil | Rôle |
|---|---|
| `search_memos` | chercher des mots-clés dans tous les mémos (sans tenir compte des accents) |
| `read_memo` | lire un mémo en entier |
| `list_memos` | lister les mémos avec leur titre |

Le modèle **décide seul** quels outils appeler et dans quel ordre. Par exemple, pour « Où avons-nous mangé l'aligot ? », il cherche « aligot », lit le mémo trouvé, puis répond en citant le jour du carnet. S'il ne trouve rien, il essaie d'autres mots-clés ou le dit simplement : **il ne répond qu'à partir des mémos**, sans rien inventer.

Avec `DST_SHOW_STEPS=true`, le bot affiche aussi les étapes de l'agent (« 🔎 recherche « aligot » », « 📖 lecture du mémo… ») : pratique pour comprendre ce qu'il fait.

Chaque échange est aussi noté dans un **journal** sur le PC (`carnets/conversations/`, un fichier par jour : question, étapes, réponse). On peut ainsi vérifier les réponses de l'agent sans rien demander à l'utilisateur.

Tout se passe sur le PC : les outils lisent des fichiers locaux, le modèle tourne dans Ollama, rien ne part sur Internet.

### Noms propres et lieux

Whisper connaît mal les petits villages et les noms de famille (« Haumont-Aubrac » au lieu d'**Aumont-Aubrac**). La variable `WHISPER_HOTWORDS` du fichier `.env` lui donne une liste de mots à privilégier (la même liste sert au LLM de relecture) :

```
WHISPER_HOTWORDS=Le Puy-en-Velay, Aumont-Aubrac, Nasbinals
```

### Relecture par un LLM local

Whisper écrit **ce qu'il entend**. Sur les carnets de mon père, ses erreurs typiques sont :

| Whisper a écrit | Mon père a dit | Type d'erreur |
|---|---|---|
| la **fin** devient insistante | la **faim** devient insistante | homophone |
| ni **paix**, ni **roux** | ni **pets**, ni **rots** | homophone |
| son modèle de société **des armées** sans rival | **désormais** sans rival | homophone |
| **Arrivé** à Nasbinals | **Arrivés** (ils sont deux) | accord |
| un **Alligo**, des **tripots** | un **aligot**, des **tripoux** | mots régionaux |

Le texte passe donc par un **LLM local** (par défaut `qwen3:8b` via Ollama, environ 5 Go, qui tient sur la carte graphique à côté de Whisper). Ses consignes sont strictes :

- corriger **la forme** (homophones évidents, accords, ponctuation), **jamais le fond** : ni les faits, ni les chiffres, ni le style télégraphique du carnet ;
- un mot inhabituel mais plausible **reste tel quel** : il y avait vraiment une barque au milieu d'un dortoir ;
- en cas de doute, **ne pas corriger mais signaler** : les remarques arrivent dans un message « 📌 À vérifier » ;
- signaler un passage qui ne semble pas faire partie de la dictée (conversation en arrière-plan).

Deux réglages du fichier `.env` améliorent nettement la relecture :
- `LLM_CONTEXT` décrit les mémos en une phrase (« carnets d'un pèlerinage à pied, écrits à deux ») : le modèle comprend qu'il faut accorder au pluriel, que « causette » a plus de sens que « Cosette »… ;
- `WHISPER_HOTWORDS` sert aussi de vocabulaire au LLM, qui reprend l'orthographe exacte des lieux et des noms.

> 🖥️ Au démarrage du PC, Docker peut lancer Ollama avant que la carte graphique soit prête : Ollama tournerait alors sur le processeur, 20 fois plus lentement. Le petit script `docker/ollama-start.sh` vérifie ce qu'Ollama a détecté et le relance si besoin. DST vérifie aussi, au démarrage, que le modèle est chargé à 100 % sur la carte.

Deux garde-fous techniques :
- la réponse du modèle est **structurée** (schéma JSON imposé par Ollama) ;
- si le texte relu est beaucoup plus court ou plus long que l'original (résumé ou invention), il est **rejeté** et le texte brut est envoyé à la place. Même chose si Ollama ne répond pas : le texte de Whisper arrive toujours.

Pour comparer avant/après, `DST_SHOW_RAW=true` envoie aussi le texte brut, et en ligne de commande :

```bash
docker compose run --rm dst transcribe /audio/mon_memo.m4a --proofread
```

> Le modèle de langage est téléchargé automatiquement au premier lancement, puis conservé dans un volume Docker. Ollama n'expose **aucun port** : seul DST peut l'appeler, sur le réseau interne de Docker.

### Bonnes pratiques du dépôt

- **Dépendances épinglées** : toutes les versions sont fixées dans `requirements.txt`. Une mise à jour non maîtrisée de PyAV (le décodeur audio) a déjà cassé la transcription pendant le développement.
- **Fins de ligne imposées en LF** (`.gitattributes`) : le code tourne dans un conteneur Linux, même quand il est cloné sous Windows. Ça évite les erreurs dues aux fins de ligne Windows (CRLF).
- **Secrets hors du dépôt** : le fichier `.env` (jeton du bot, identifiants) est ignoré par git. Seul `.env.example` est publié.
- **Données personnelles hors du dépôt** : aucun fichier audio n'est jamais publié (`audio/` et `*.m4a` sont ignorés).
- **Conteneur non-root** : l'application tourne avec un utilisateur dédié, sans droits administrateur.

## Confidentialité

- **Transcription et traitement 100 % locaux** : aucun service d'IA en ligne, aucune clé d'API payante.
- Les audios transitent par Telegram (chiffrement client-serveur) le temps de l'envoi. Une évolution prévue propose un canal entièrement privé.
- Le bot ne répond qu'aux comptes Telegram autorisés dans `.env`.
- Les mémos reçus par le bot sont écrits dans un dossier temporaire et **effacés dès la fin de la transcription** ; les logs n'affichent que les étapes (« transcription en cours… », titre du mémo, mots-clés cherchés par l'agent), jamais le texte complet, sauf option `DST_LOG_TEXT=true`.
- Le jeton du bot n'apparaît jamais dans les logs. Le texte des mémos non plus, sauf si on l'active (`DST_LOG_TEXT=true`, utile pour le réglage).
- Aucun mémo n'est publié dans ce dépôt : les dossiers `audio/` et `carnets/` sont ignorés par git.

## Matériel utilisé

| Composant | Modèle |
|---|---|
| Processeur | Intel Core i9-9900K |
| Carte graphique | NVIDIA GeForce RTX 5070 (12 Go) |
| Mémoire | 32 Go DDR4 |
| Logiciel | Windows + Docker Desktop (WSL2) |

## Évolutions prévues

- [x] Bot Telegram : envoi d'un mémo, réception du texte
- [x] LLM local : homophones, accords, ponctuation, points à vérifier
- [x] Agent local : archive des mémos et questions sur les carnets
- [ ] Installation simplifiée : script de mise en route, autorisation des utilisateurs en un clic
- [ ] Canal bonus : dossier partagé surveillé (iCloud, Google Drive, Syncthing…), avec retrait automatique des audios
- [ ] Canal 100 % privé : raccourci iPhone + tunnel chiffré de bout en bout
- [ ] Mode homelab : nœud toujours allumé qui réveille le PC GPU à la demande (Wake-on-LAN)

## Licence

[MIT](LICENSE)
