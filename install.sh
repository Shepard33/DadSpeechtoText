#!/usr/bin/env bash
# Installeur DST : vérifie Docker et choisit le mode GPU ou processeur

# 1. Docker est-il installé et lancé ?
if ! docker info > /dev/null 2>&1; then
    echo "✗ Docker n'est pas lancé (ou pas installé). Lance Docker Desktop puis relance ce script."
    exit 1
fi
echo "✓ Docker est lancé"

# 2. Connexion internet : on télécharge la petite image de test
if ! docker pull ubuntu > /dev/null 2>&1; then
    echo "✗ Impossible de télécharger les images Docker. Vérifie ta connexion internet puis relance ce script."
    exit 1
fi
echo "✓ Connexion internet OK"

# 3. Une carte NVIDIA est-elle utilisable par Docker ?
if docker run --rm --gpus all ubuntu nvidia-smi > /dev/null 2>&1; then
    MODE="gpu"
    echo "✓ Carte NVIDIA détectée : mode GPU"
else
    MODE="cpu"
    echo "• Pas de carte NVIDIA utilisable : mode processeur"
fi
