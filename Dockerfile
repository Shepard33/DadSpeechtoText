# DadSpeechToText - image légère : faster-whisper sans PyTorch
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    # Les modèles Whisper sont téléchargés une seule fois dans ce dossier (monté en volume)
    HF_HOME=/models

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# CTranslate2 doit trouver cuBLAS et cuDNN installés par pip
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.12/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.12/site-packages/nvidia/cudnn/lib

COPY app/ ./

# Utilisateur non-root
RUN useradd --create-home --uid 1000 dst \
    && mkdir -p /models /audio \
    && chown -R dst:dst /models /audio /app
USER dst

ENTRYPOINT ["python", "-m", "dst"]
CMD ["--help"]
