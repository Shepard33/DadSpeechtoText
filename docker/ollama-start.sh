#!/bin/sh
# Démarre Ollama et vérifie qu'il a bien trouvé la carte graphique NVIDIA.
#
# Au démarrage du PC, Docker peut lancer Ollama avant que la carte soit
# accessible : Ollama se rabat alors sur le processeur, 20 fois plus lent,
# et n'en change plus. Dans ce cas, on l'arrête : grâce à
# « restart: unless-stopped », Docker le relance, jusqu'à ce que la carte soit là.

LOG=/tmp/ollama.log
OLLAMA_BIN="${OLLAMA_BIN:-/bin/ollama}"

"$OLLAMA_BIN" serve >"$LOG" 2>&1 &
PID=$!
# Recopie le journal d'Ollama dans les logs Docker
tail -n +1 -f "$LOG" &

# Attend qu'Ollama annonce le matériel détecté (60 s maximum)
i=0
while [ "$i" -lt 60 ] && ! grep -q "inference compute" "$LOG"; do
    kill -0 "$PID" 2>/dev/null || exit 1
    sleep 1
    i=$((i + 1))
done

if grep -qiE "library=cpu|no compatible gpus" "$LOG"; then
    echo "DST : Ollama n'a pas trouvé la carte graphique, nouvel essai dans 10 s..."
    kill "$PID"
    sleep 10
    exit 1
fi

wait "$PID"
