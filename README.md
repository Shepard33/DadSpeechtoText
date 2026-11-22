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
   - remet en forme le texte avec un **LLM local** : ponctuation, accords, noms de lieux signalés s'ils sont douteux ;
   - produit un **résumé** et des **actions** (à venir).
3. Le résultat revient dans la conversation Telegram quelques secondes plus tard.

**Toute l'IA tourne en local.** Telegram ne sert que de canal de transport (voir [Confidentialité](#confidentialité)).

## Architecture

```mermaid
flowchart LR
    A["📱 iPhone de papa<br/>app Dictaphone + Telegram"] -->|"1. mémo vocal"| T["☁️ Serveurs Telegram<br/>transport uniquement"]
    T -->|"2. le bot récupère le mémo<br/>(connexion sortante, aucun port ouvert)"| B
    subgraph PC["🖥️ PC de la maison – un seul docker compose"]
        B["🤖 Bot DST"] --> C["🎙️ Whisper<br/>faster-whisper, GPU"]
        C --> D["🧠 LLM local<br/>mise en forme, résumé, actions"]
        D --> B
    end
    B -->|"3. texte + résumé"| T
    T -->|"4. réponse dans la conversation"| A
```

Le PC n'a besoin d'**aucun port ouvert** ni d'aucun nom de domaine : c'est lui qui va chercher les nouveaux messages chez Telegram.

## Démarrage rapide

> Les étapes du bot Telegram arrivent bientôt. Pour l'instant, DST transcrit des fichiers audio en ligne de commande.

**Prérequis :**
- Docker Desktop (Windows/macOS) ou Docker Engine (Linux) ;
- pour l'accélération GPU : une **carte NVIDIA** avec un pilote récent (sous Linux, avec le *NVIDIA Container Toolkit*).

> ⚠️ **Compatibilité matérielle**
> - **NVIDIA (CUDA)** : testé et validé sur une RTX 5070.
> - **AMD (ROCm) et Intel** : non pris en charge par l'image actuelle. Le moteur CTranslate2 propose des versions ROCm séparées, mais **nous n'avons pas de carte AMD sous la main pour les tester**. Les contributions sont les bienvenues !
> - **Sans carte NVIDIA** (AMD, Intel, Mac…) : utiliser la variante **processeur** `dst-cpu` au lieu de `dst`, par exemple `docker compose run --rm dst-cpu transcribe /audio/mon_memo.m4a`. Ça fonctionne partout, mais plus lentement.

```bash
git clone https://github.com/Shepard33/DadSpeechToText.git
cd DadSpeechToText
cp .env.example .env          # sous Windows PowerShell : Copy-Item .env.example .env
docker compose build

# Déposer un mémo dans le dossier audio/, puis :
docker compose run --rm dst transcribe /audio/mon_memo.m4a
```

Au premier lancement, le modèle Whisper (~1,6 Go) est téléchargé une seule fois et conservé dans un volume Docker.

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
- Aucun mémo n'est publié dans ce dépôt (le dossier `audio/` est ignoré par git).

## Matériel utilisé

| Composant | Modèle |
|---|---|
| Processeur | Intel Core i9-9900K |
| Carte graphique | NVIDIA GeForce RTX 5070 (12 Go) |
| Mémoire | 32 Go DDR4 |
| Logiciel | Windows + Docker Desktop (WSL2) |

## Évolutions prévues

- [ ] Bot Telegram : envoi d'un mémo, réception du texte
- [ ] LLM local : ponctuation, accords, noms de lieux, résumé, actions
- [ ] Canal bonus : dossier partagé surveillé (iCloud, Google Drive, Syncthing…), avec retrait automatique des audios
- [ ] Canal 100 % privé : raccourci iPhone + tunnel chiffré de bout en bout
- [ ] Recherche dans les anciens mémos (« qu'est-ce que j'avais noté à Nasbinal ? »)
- [ ] Mode homelab : nœud toujours allumé qui réveille le PC GPU à la demande (Wake-on-LAN)

## Licence

[MIT](LICENSE)
