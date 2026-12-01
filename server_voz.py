"""Servicio de voz para la prueba en nube; PCM16 LE / mono / 16 kHz."""
import hmac
import os
import time

import numpy as np
from flask import Flask, Response, request
from faster_whisper import WhisperModel
from comandos import interpretar

TOKEN = os.environ.get("POMODORO_TOKEN", "")
if len(TOKEN) < 32 or not TOKEN.isascii():
    raise RuntimeError("Configurar POMODORO_TOKEN: al menos 32 caracteres ASCII.")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 160_000

modelo = os.environ.get("WHISPER_MODEL_PATH") or "base"
print("Cargando Whisper base, CPU int8, un hilo...", flush=True)
model = WhisperModel(modelo, device="cpu", compute_type="int8", cpu_threads=1, num_workers=1)
print("Modelo listo. Pomodoro Nube.", flush=True)


def texto(cuerpo, estado=200):
    return Response(cuerpo, status=estado, mimetype="text/plain",
                    headers={"Cache-Control": "no-store"})


@app.get("/health")
def health():
    return {"ok": True, "service": "pomodoro-voz", "version": "nube-prueba"}


@app.post("/command")
def command():
    enviado = request.headers.get("X-Device-Token", "")
    if not enviado.isascii() or not hmac.compare_digest(enviado, TOKEN):
        return texto("ERROR|0|NO AUTORIZADO", 401)
    if request.mimetype != "application/octet-stream":
        return texto("ERROR|0|TIPO DE AUDIO", 415)
    datos = request.get_data()
    if len(datos) < 10_000 or len(datos) % 2:
        return texto("ERROR|0|AUDIO INVALIDO", 400)

    inicio = time.monotonic()
    audio = np.frombuffer(datos, dtype="<i2").astype(np.float32) / 32768.0
    pico = float(np.max(np.abs(audio)))
    if pico < 0.001:
        return texto("UNKNOWN|0|")
    audio *= min(8.0, 0.7 / pico)
    try:
        segmentos, _ = model.transcribe(
            audio, language="es", beam_size=2,
            condition_on_previous_text=False, vad_filter=False,
            initial_prompt=("Comandos cortos: empezar, pausar, reanudar, reiniciar contador, "
                            "descansar, estudiar anatomia, fisiologia, farmacologia, 25 o 45 minutos."),
        )
        frase = " ".join(s.text.strip() for s in segmentos).strip()
        resultado = interpretar(frase)
        print(f"PCM {len(datos)} bytes, {time.monotonic()-inicio:.2f} s -> {resultado}", flush=True)
        return texto(resultado)
    except Exception as exc:
        print(f"Transcripcion fallo: {type(exc).__name__}", flush=True)
        return texto("ERROR|0|TRANSCRIPCION", 500)


if __name__ == "__main__":
    # Prueba local. En Render inicia Gunicorn mediante gunicorn.conf.py.
    app.run(host="127.0.0.1", port=5001, debug=False, threaded=False)
