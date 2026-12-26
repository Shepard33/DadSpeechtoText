# Feuille de route DST (branche feat/installeur)

## Principe
Un seul moteur de transcription, plusieurs portes d'entrée.
Toutes les entrées déposent l'audio dans le dossier surveillé `audio/`,
qui lance la transcription et range le résultat.

## Étapes
1. [x] Installeur : vérification de Docker, de la connexion et du GPU (install.sh)
2. [ ] Dossier surveillé : un audio déposé dans `audio/` est transcrit automatiquement
3. [ ] Page web locale (http://localhost:8080) : envoi du fichier, suivi, résultat
4. [ ] Installeur complet : écriture du .env, choix GPU/processeur automatique,
       « Bot Telegram ? (o/N) », lancement de docker compose, adresse de la page web
5. [ ] install.ps1 pour Windows (test en mode GPU sur PC NVIDIA)
6. [ ] dst-web : la page web exposée sur internet, hébergée sur un serveur

## Choix
- Telegram devient facultatif (idéal pour un proche sur iPhone, mais trop complexe à configurer pour démarrer).
- Mode par défaut : page web locale, sans compte ni secret.
