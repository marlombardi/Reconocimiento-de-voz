FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    WHISPER_MODEL_PATH=/opt/whisper-base

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Modelo incluido en la imagen: evita descargarlo cada vez que despierta.
RUN python -c "from faster_whisper import download_model; download_model('base', output_dir='/opt/whisper-base')"
COPY server_voz.py comandos.py agenda.py dialogo.py voz_groq.py gunicorn.conf.py ./
RUN useradd --create-home pomodoro
USER pomodoro
EXPOSE 10000
CMD ["gunicorn", "--config", "gunicorn.conf.py", "server_voz:app"]
