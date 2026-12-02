# DadSpeechtoText - image légère : faster-whisper sans PyTorch
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    # Les modèles Whisper sont téléchargés une seule fois dans ce dossier (monté en volume)
    HF_HOME=/models

# Fuseaux horaires : pour que les logs soient à l'heure locale (variable TZ)
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# CTranslate2 doit trouver cuBLAS et cuDNN installés par pip
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.12/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.12/site-packages/nvidia/cudnn/lib

COPY app/ ./

# Utilisateur non-root
RUN useradd --create-home --uid 1000 dst \
    && mkdir -p /models /audio /carnets \
    && chown -R dst:dst /models /audio /carnets /app
USER dst

ENTRYPOINT ["python", "-m", "dst"]
CMD ["--help"]
