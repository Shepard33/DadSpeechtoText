# DST – DadSpeechtoText

**L'agent IA local qui transforme les mémos vocaux de mon père en carnets écrits, et qui répond à ses questions sur ces carnets. Sans cloud.**

> 🇬🇧 *DadSpeechtoText is a fully local AI agent. My 77-year-old father dictates the travel diaries he wrote on the way to Santiago de Compostela into his iPhone's Voice Memos app and shares them to a Telegram bot. A home PC with an NVIDIA GPU transcribes them (Whisper), proofreads them (local LLM via Ollama), files them as a diary, and answers his written questions about it with a tool-using agent. No cloud AI, no subscription, no open port: one `docker compose up`.*

🎬 **[Vidéo de démonstration (1 min 51)](https://youtu.be/Nf3e7MUM5_8)** · *Demo video, French with English subtitles*

Projet réalisé pour l'[ASUS Agent Computer Challenge](https://www.asus.com/microsite/agent-computer/fr/), catégorie *Developer*.

**Sommaire**

- [L'histoire](#lhistoire)
- [Ce que fait DST](#ce-que-fait-dst)
- [Architecture](#architecture)
- [Résultats mesurés](#résultats-mesurés)
- [Démarrage rapide](#démarrage-rapide)
- [Comment ça marche](#comment-ça-marche)
- [Limites connues](#limites-connues)
- [Confidentialité](#confidentialité)
- [Évolutions prévues](#évolutions-prévues)

---

## L'histoire

De 1996 à 2000, mon père (« Gugut ») et son ami Charlie ont marché quelques jours chaque été vers Saint-Jacques-de-Compostelle. Chaque soir, l'un des deux tenait le carnet. Ils s'étaient promis de le retranscrire un jour pour le partager avec leurs amis. Charlie est mort en juin 2026, et le carnet n'était toujours pas retranscrit.

Mon père, 77 ans, a donc entrepris de relire ses carnets à voix haute avec l'app **Dictaphone** de son iPhone. Restait à transformer ces enregistrements en texte. Ses contraintes :

- **pas d'adresse e-mail**, et il n'en veut pas ;
- uniquement les gestes qu'il connaît déjà sur son téléphone ;
- ce sont des **souvenirs personnels** : ils ne doivent pas partir chez un service d'IA en ligne.

## Ce que fait DST

1. Mon père partage son mémo depuis l'app Dictaphone vers un **bot Telegram**, en deux gestes : **… → Partager → Telegram → le bot**.
2. Sur le PC de la maison, DST :
   - **transcrit** l'audio avec **Whisper** (faster-whisper, sur la carte graphique) ;
   - fait **relire** le texte par un **LLM local** (Qwen3 8B via Ollama) : ponctuation, accords, vocabulaire, et une liste de points « à vérifier » ;
   - **archive** chaque mémo dans un dossier du PC, comme un carnet ;
   - répond aux **questions écrites** (« Combien coûtait le taxi qu'on a refusé ? ») grâce à un **agent** qui choisit lui-même ses outils pour chercher dans les carnets.
3. Le texte ou la réponse revient dans la conversation Telegram, en quelques secondes.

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
        Q["🤖 Agent<br/>outils : chercher, examiner,<br/>lire, lister"] <--> K
        B <-->|"question écrite"| Q
    end
    B -->|"3. texte relu ou réponse"| T
    T -->|"4. dans la conversation"| A
```

Le PC n'a besoin d'**aucun port ouvert** ni d'aucun nom de domaine : c'est lui qui va chercher les nouveaux messages chez Telegram.

## Résultats mesurés

Toutes les mesures ont été faites sur les **vrais carnets** de mon père, avec une RTX 5070 (12 Go).

**Vitesse**

| Situation | Temps |
|---|---|
| Mémo de 3 min 28 : transcription + relecture | **17 s** (9,5 s + 8 s) |
| 12 mémos envoyés d'un coup (de 1 à 7 min chacun) | **4 min** au total, dont 2 min pour les 11 derniers |
| Question précise à l'agent (« Combien coûtait le taxi ? ») | **2 s** |
| Question sur plusieurs jours (« A-t-il plu tous les jours ? ») | **environ 20 s** |
| Tout premier mémo après le démarrage (chargement des modèles) | 30 à 60 s |

**Qualité de la transcription**

Mon père a corrigé lui-même deux mémos transcrits par DST. On a comparé mot à mot :

| Mémo | Taux d'erreur par mot | Longueur |
|---|---|---|
| Mercredi 21 août 1997, première dictée, vocabulaire de base | 7,3 % | 386 mots |
| Jeudi 22 août 1997, diction plus posée, vocabulaire complété | **4,3 %** | 256 mots |

Soit **plus de 95 % des mots justes** sur des carnets pleins d'argot et de noms de villages. Ce n'est mesuré que sur deux textes : c'est une indication, pas une étude.

**Réponses de l'agent** (vérifiées à la main contre les textes)

| Question | Réponse | Verdict |
|---|---|---|
| Combien coûtait le taxi qu'on a refusé ? | 400 francs, d'après le mémo du jour 5 | ✅ |
| Combien coûtait le forfait pèlerin ? | 37 francs, d'après le mémo du 22 août 1997 | ✅ |
| A-t-il plu tous les jours ? | 4 jours cités, dont 2 justes ; un jour de pluie oublié ; conclusion fausse | ❌ voir [Limites](#limites-connues) |

## Démarrage rapide

**Prérequis :**
- un PC avec une **carte NVIDIA** (12 Go de mémoire graphique pour la configuration par défaut) et un pilote récent ;
- **Docker Desktop** sous Windows, ou Docker Engine avec le *NVIDIA Container Toolkit* sous Linux ;
- un compte Telegram.

> ⚠️ **Ce qui a été testé, et ce qui ne l'a pas été**
>
> | Configuration | État |
> |---|---|
> | **Windows + Docker Desktop + carte NVIDIA** (RTX 5070) | ✅ Testé et utilisé au quotidien |
> | Linux + carte NVIDIA | Non testé. Devrait fonctionner : le conteneur est déjà un Linux, y compris sous Windows |
> | Mac Apple Silicon (M2, 8 Go), variante **processeur** `dst-cpu` | ✅ Construction et transcription testées : modèle `small`, 61 s d'audio transcrites en 8,8 s. Relecture et agent non testés, faute de mémoire (16 Go conseillés) |
> | Autres machines sans carte NVIDIA (AMD, Intel) | Non testé. Même variante **processeur** `dst-cpu` (voir plus bas) : beaucoup plus lente |
>
> Les cartes AMD (ROCm) ne sont pas prises en charge par l'image actuelle : nous n'en avons pas pour tester. Les contributions sont les bienvenues !

### 1. Créer le bot Telegram (5 minutes, une seule fois)

1. Dans Telegram, ouvrir une conversation avec **@BotFather** et envoyer `/newbot`.
2. Choisir un nom, puis un identifiant qui finit par `bot`.
3. BotFather répond avec un **jeton** (`123456789:AAH…`). C'est le mot de passe du bot : **ne jamais le publier**.

### 2. Installer et lancer DST

> 💡 Sous Windows, **lancer Docker Desktop d'abord** et attendre « Engine running » : sans lui, aucune commande `docker` ne fonctionne. Pour un bot toujours disponible : *Settings → General → Start Docker Desktop when you sign in to your computer*. Le bot redémarre alors tout seul à chaque allumage du PC.

```bash
git clone https://github.com/Shepard33/DadSpeechtoText.git
cd DadSpeechtoText
cp .env.example .env          # sous Windows PowerShell : Copy-Item .env.example .env
```

Ouvrir `.env` et coller le jeton après `TELEGRAM_BOT_TOKEN=`, puis :

```bash
docker compose up -d --build                 # carte NVIDIA
docker compose --profile cpu up -d dst-cpu   # ou : sans carte NVIDIA
```

Au premier lancement, DST télécharge une seule fois le modèle Whisper (~1,6 Go) et le modèle de langage (~5 Go), puis les garde dans des volumes Docker. Attendre dans les logs la ligne **« Modèle qwen3:8b chargé à 100 % sur le GPU »**. En variante processeur, la ligne est **« Modèle qwen3:8b chargé en mode processeur »**.

### 3. Autoriser les utilisateurs

Le bot est **privé** : il ne répond qu'aux identifiants Telegram listés dans `.env`.

1. Chaque utilisateur envoie un message au bot : comme il n'est pas encore autorisé, le bot lui **répond avec son identifiant**.
2. Ajouter ces identifiants dans `.env`, séparés par des virgules : `TELEGRAM_ALLOWED_USER_IDS=123456789,987654321`.
3. Relancer : `docker compose up -d`.

### 4. Utiliser

- **Un mémo** : depuis l'app **Dictaphone** de l'iPhone, toucher un enregistrement, puis **… → Partager → Telegram →** le bot. Un message vocal Telegram fonctionne aussi.
- **Une question** : l'écrire au bot, simplement (« Où avons-nous dormi le premier soir ? »).

> 🔌 Si le PC était éteint, les mémos reçus entre-temps sont traités au démarrage : Telegram les conserve 24 h.

### Réglages utiles (`.env`)

| Variable | Rôle |
|---|---|
| `WHISPER_LANGUAGE` | Vide par défaut : langue détectée automatiquement. `fr`, `en`… pour la forcer |
| `WHISPER_HOTWORDS` | Facultatif : vocabulaire difficile de vos enregistrements (villages, noms, plats régionaux), utilisé par Whisper **et** par la relecture |
| `LLM_CONTEXT` | Les mémos décrits en une phrase (« carnets d'un pèlerinage à pied, écrits à deux ») |
| `LLM_MODEL` | Modèle Ollama (`qwen3:8b` par défaut) |
| `LLM_NUM_CTX` | Mémoire de travail du modèle : `8192` par défaut, adapté à une carte de 12 Go |
| `DST_SHOW_RAW` | Envoyer aussi le texte brut de Whisper, pour comparer avant et après relecture |
| `DST_SHOW_STEPS` | Afficher dans Telegram les étapes de l'agent |
| `TZ` | Fuseau horaire des logs (`Europe/Paris`) |

### Commandes utiles

```bash
docker compose logs -f dst      # suivre ce que fait le bot
docker compose down             # arrêter le bot

# En variante processeur, remplacer dst par dst-cpu dans ces commandes.

# Transcrire un fichier sans passer par Telegram (fichier déposé dans audio/) :
docker compose run --rm dst transcribe /audio/mon_memo.m4a --save --proofread

# Produire des sous-titres horodatés (.srt), par exemple pour une vidéo :
docker compose run --rm dst transcribe /audio/ma_video.mp4 --srt
```

DST lit directement les formats courants, **sans conversion préalable** : `.m4a` (Dictaphone), `.ogg` (messages vocaux Telegram), `.mp3`, `.wav`, et même les vidéos `.mp4`, `.mov`, `.mkv`, `.webm` (seule la piste audio est utilisée).

## Comment ça marche

### Transcription : une image légère et rapide

Les images Whisper « toutes faites » avec GPU pèsent souvent **plus de 15 Go**, parce qu'elles embarquent PyTorch. DST utilise **faster-whisper** (moteur CTranslate2), qui n'en a pas besoin : seules les bibliothèques CUDA utiles (cuBLAS, cuDNN) sont installées par pip. L'image DST pèse **2 Go**.

Le modèle **`large-v3-turbo`** a été retenu après comparaison sur un vrai mémo de 1 min 14 : 4,2 s de transcription au lieu de 13,6 s pour `large-v3`, et moins d'erreurs sur les noms de lieux. Il laisse aussi de la place au LLM sur la carte graphique.

Sur les silences, Whisper invente parfois des phrases comme *« Sous-titrage Société Radio-Canada »*. DST les élimine avec un filtre de détection de la voix (VAD) et une liste de formules parasites connues.

### Relecture par un LLM local

Whisper écrit **ce qu'il entend**. La relecture par Qwen3 corrige la **forme**, jamais le **fond** :

- ponctuation et majuscules, dans le style télégraphique du carnet ;
- accords et homophones évidents (« la **fin** devient insistante » → « la **faim** ») ;
- orthographe exacte du vocabulaire fourni (`WHISPER_HOTWORDS`) ;
- un mot inhabituel mais plausible **reste tel quel** : il y avait vraiment une barque au milieu d'un dortoir ;
- en cas de doute, **ne pas corriger mais signaler** dans un message « 📌 À vérifier ».

Deux garde-fous : la réponse du modèle est **structurée** (schéma JSON imposé par Ollama), et un texte relu beaucoup plus court ou plus long que l'original (résumé, invention) est **rejeté** au profit du texte brut. Si Ollama ne répond pas, le texte de Whisper arrive quand même.

### Un agent qui connaît les carnets

Chaque mémo est rangé dans le dossier `carnets/` du PC : un fichier texte par mémo, lisible avec le Bloc-notes. Quand mon père **écrit une question**, un **agent** prend le relais. Le LLM reçoit la question et quatre **outils**, et **décide seul** lesquels appeler et dans quel ordre :

| Outil | Rôle |
|---|---|
| `search_memos` | chercher des mots-clés dans tous les mémos (sans tenir compte des accents ni des fautes de doublement : « alligot » trouve « aligot ») |
| `examine_memos` | poser la question à **chaque mémo séparément**, puis rassembler les réponses : pour les questions sur plusieurs jours |
| `read_memo` | lire un mémo en entier |
| `list_memos` | lister les mémos avec leur titre |

Pourquoi `examine_memos` ? Un modèle de 8 milliards de paramètres se perd quand on lui donne dix mémos d'un coup : sur « A-t-il plu tous les jours ? », il ne résumait que le premier. Interrogé sur un seul mémo à la fois, il répond bien mieux. C'est plus lent (un appel par mémo), mais plus fiable.

Garde-fous de l'agent :
- **il doit chercher avant de répondre**. Lors des tests, le modèle a tenté plusieurs fois de répondre de mémoire : DST le détecte et le relance (« cherche d'abord dans les mémos ») ;
- consignes strictes : pas de « probablement », chaque information doit venir d'un mémo cité ;
- chaque échange est noté dans un **journal** sur le PC (`carnets/conversations/`), pour vérifier les réponses à froid.

### Robustesse

- **Archivage avant envoi** : un mémo est enregistré sur le PC avant d'être renvoyé sur Telegram. Une coupure réseau ne fait jamais perdre un texte, et chaque envoi est réessayé jusqu'à 3 fois.
- **Démarrage du GPU** : au démarrage du PC, Docker peut lancer Ollama avant que la carte graphique soit prête ; Ollama tournerait alors 20 fois plus lentement, sur le processeur. Le script `docker/ollama-start.sh` vérifie ce qu'Ollama a détecté et le relance si besoin, et DST vérifie au démarrage que le modèle est bien chargé à 100 % sur la carte (sinon, un avertissement explicite s'affiche dans les logs).

## Limites connues

Nous les avons rencontrées en testant avec les vrais carnets. Les voici telles quelles.

- **La relecture et l'agent sont faits pour le français.** La transcription fonctionne dans toutes les langues de Whisper (détection automatique). Un mémo dans une autre langue reçoit donc le texte de Whisper **sans relecture**, et l'agent répond en français.

- **Jeux de mots et argot.** « Ni **pet**, ni **rôt** » est transcrit « ni **paix**, ni **roux** » : une phrase correcte en français, que seul l'humour du contexte permet de corriger. Le modèle de 8B n'y arrive pas. Même chose pour « au **pieu** » ou « **dix balles** ».
- **La relecture peut introduire des fautes.** Rarement, mais c'est arrivé : « 1996 à 2000 » devenu « 1996 à **2,000** », « pluie » devenu « **plue** », deux phrases fusionnées.
- **Les questions sur plusieurs jours restent partielles.** Sur « A-t-il plu tous les jours ? », l'agent distingue bien les années et les jours, mais il oublie encore un jour de pluie et conclut mal. Les questions **précises** (un prix, un lieu, une date), elles, sont fiables dans nos tests.
- **Le nom des mémos se perd.** Quand on partage un mémo de l'app Dictaphone vers Telegram sur iPhone, Telegram le convertit en message vocal, **sans son nom**. Pour que l'agent s'y retrouve, mieux vaut **dire l'année et le jour au début** de chaque enregistrement.
- **12 Go de mémoire graphique, c'est juste.** Whisper et Qwen3 occupent environ 9 Go ; avec Windows, un navigateur et un grand écran, la carte peut saturer. Le pilote déborde alors en silence vers la mémoire du PC, et la relecture passe de 83 à 6 jetons par seconde (mesuré). D'où `LLM_NUM_CTX=8192` par défaut, au lieu de 16384 : nos plus longues requêtes font 1 400 jetons. Si DST ralentit, fermer les applications gourmandes, ou un autre Ollama qui garderait un modèle chargé.
- **Le démarrage du GPU n'est pas encore infaillible.** Le script de relance a fonctionné après un redémarrage de Docker, mais il a laissé passer un démarrage raté une fois. L'avertissement dans les logs permet alors de relancer à la main : `docker compose restart ollama`, puis `docker compose restart dst`.

**Notre hypothèse pour la suite**, non vérifiée : avec 12 Go de mémoire graphique, DST doit se contenter d'un modèle de 8 milliards de paramètres à côté de Whisper. Une carte de 24 à 32 Go permettrait des modèles de 24 à 32 milliards de paramètres, réputés nettement meilleurs pour croiser plusieurs documents. C'est la première évolution à tester.

## Confidentialité

- **Transcription, relecture et agent 100 % locaux** : aucun service d'IA en ligne, aucune clé d'API payante.
- Les audios transitent par Telegram (chiffrement client-serveur, pas de bout en bout) le temps de l'envoi.
- Le bot ne répond qu'aux comptes Telegram autorisés dans `.env`.
- Les audios reçus sont écrits dans un dossier temporaire et **effacés dès la fin de la transcription**.
- Les logs n'affichent que les étapes (« transcription en cours… », titre du mémo, mots-clés cherchés), jamais le texte complet ni le jeton du bot. L'option `DST_LOG_TEXT=true` affiche les textes, pour le réglage.
- Ollama n'expose **aucun port** : seul DST peut l'appeler, sur le réseau interne de Docker.
- Aucun mémo n'est publié dans ce dépôt : `audio/`, `carnets/` et les fichiers `.env` sont ignorés par git.

## Bonnes pratiques du dépôt

- **Dépendances épinglées** dans `requirements.txt` et images Docker versionnées : une mise à jour non maîtrisée de PyAV (le décodeur audio) a déjà cassé la transcription pendant le développement.
- **Fins de ligne imposées en LF** (`.gitattributes`) : le code tourne dans un conteneur Linux, même cloné sous Windows.
- **Secrets hors du dépôt** : seul `.env.example` est publié.
- **Conteneur non-root** : l'application tourne avec un utilisateur dédié.
- **Numéro de version** affiché au démarrage dans les logs.

## Matériel utilisé

| Composant | Modèle |
|---|---|
| Processeur | Intel Core i9-9900K |
| Carte graphique | NVIDIA GeForce RTX 5070 (12 Go) |
| Mémoire | 32 Go DDR4 |
| Logiciel | Windows + Docker Desktop (WSL2) |

## Évolutions prévues

- [x] Bot Telegram : envoi d'un mémo, réception du texte
- [x] Relecture par LLM local : ponctuation, accords, vocabulaire, points à vérifier
- [x] Agent local : archive des mémos, questions sur les carnets, examen mémo par mémo
- [ ] Tester un modèle plus gros sur une carte de 24 à 32 Go, pour les questions sur plusieurs jours
- [ ] Vocabulaire auto-apprenant : quand la relecture doute d'un nom propre, le bot propose de l'ajouter au vocabulaire en un clic
- [ ] Carnet de corrections personnel : DST apprend des corrections de l'auteur (« ni paix, ni roux » → « ni pet, ni rôt »)
- [ ] Installation simplifiée : script de mise en route, autorisation des utilisateurs en un clic
- [ ] Canal 100 % privé, chiffré de bout en bout (raccourci iPhone + tunnel)
- [ ] Mise en page des carnets complets, pour les imprimer et les partager avec les amis de Charlie

## Licence

[MIT](LICENSE)
