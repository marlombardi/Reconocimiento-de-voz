"""Servicio de voz para la prueba en nube; PCM16 LE / mono / 16 kHz."""
import hmac
import os
import time
import re
import secrets

import numpy as np
from flask import Flask, Response, request
from faster_whisper import WhisperModel
from comandos import interpretar, normalizar
from agenda import bp, voice_calendar, store, TZ
from datetime import datetime
from voz_groq import transcribir as transcribir_groq, VozNoDisponible
from dialogo import interpretar_dialogo, contexto_voz

TOKEN = os.environ.get("POMODORO_TOKEN", "")
if len(TOKEN) < 32 or not TOKEN.isascii():
    raise RuntimeError("Configurar POMODORO_TOKEN: al menos 32 caracteres ASCII.")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 400_000
app.register_blueprint(bp)
# Temporary, authenticated diagnostic. Never persist audio or transcriptions.
ultima_voz = {}
contexto_contactos = {"until": 0, "text": ""}


def nombres_para_voz():
    if time.monotonic() >= contexto_contactos["until"]:
        try:
            contacts = store("contacts")["contacts"]
            names = [re.sub(r"[^\w -]", "", str(c["alias"]))[:40] for c in contacts[:20]]
            contexto_contactos["text"] = " Contactos de la agenda: " + ", ".join(names) + "." if names else ""
        except Exception:
            contexto_contactos["text"] = ""
        contexto_contactos["until"] = time.monotonic() + 60
    return contexto_contactos["text"]

def recordar_diagnostico(frase, resultado, detalle=None, tiempos=None):
    global ultima_voz
    ultima_voz = {"captured_at": time.time(), "transcript": frase[:512],
                  "result": resultado, "detail": detalle, "timings_ms": tiempos}

@app.before_request
def autorizar():
    if request.path in ("/health", "/google/callback"):
        return None
    enviado = request.headers.get("X-Device-Token", "")
    if not enviado.isascii() or not hmac.compare_digest(enviado, TOKEN):
        return {"error": "No autorizado"}, 401

@app.errorhandler(ValueError)
def valor_invalido(exc):
    return {"error": str(exc)}, 400

@app.errorhandler(Exception)
def inesperado(exc):
    from werkzeug.exceptions import HTTPException
    if isinstance(exc, HTTPException):
        return {"error": exc.description}, exc.code
    print(f"Solicitud fallo: {type(exc).__name__}", flush=True)
    return {"error": "No se pudo completar la operación; intentá desde la página"}, 503

PROVEEDOR = os.environ.get("STT_PROVIDER", "local").strip().lower()
if PROVEEDOR not in ("local", "groq"):
    raise RuntimeError("STT_PROVIDER debe ser local o groq")
model = None
if PROVEEDOR == "local":
    modelo = os.environ.get("WHISPER_MODEL_PATH") or "base"
    print("Cargando Whisper base, CPU int8, un hilo...", flush=True)
    model = WhisperModel(modelo, device="cpu", compute_type="int8", cpu_threads=1, num_workers=1)
elif not os.environ.get("GROQ_API_KEY", "").strip():
    raise RuntimeError("Configurar GROQ_API_KEY antes de activar Groq")
print("Modelo listo. Pomodoro Nube.", flush=True)


def texto(cuerpo, estado=200):
    return Response(cuerpo, status=estado, mimetype="text/plain",
                    headers={"Cache-Control": "no-store"})


@app.get("/health")
def health():
    return {"ok": True, "service": "pomodoro-voz", "version": "estudio-v7.7", "speech_provider": PROVEEDOR}


@app.get("/command/last")
def diagnostico_voz():
    snapshot = ultima_voz
    if not snapshot or time.time() - snapshot["captured_at"] > 600:
        return {"available": False}, 200, {"Cache-Control": "no-store"}
    return {"available": True, **snapshot}, 200, {"Cache-Control": "no-store"}


@app.post("/command")
def command():
    if request.mimetype != "application/octet-stream":
        return texto("ERROR|0|TIPO DE AUDIO", 415)
    datos = request.get_data()
    if len(datos) < 10_000 or len(datos) > 384_000 or len(datos) % 2:
        return texto("ERROR|0|AUDIO INVALIDO", 400)

    inicio = time.monotonic()
    audio = np.frombuffer(datos, dtype="<i2").astype(np.float32) / 32768.0
    pico = float(np.max(np.abs(audio)))
    if pico < 0.001:
        recordar_diagnostico("", "UNKNOWN|0|", "silencio")
        return texto("UNKNOWN|0|")
    audio *= min(8.0, 0.7 / pico)
    frase = ""
    try:
        if PROVEEDOR == "groq":
            frase = transcribir_groq(audio)
        else:
            frase = transcribir_local(audio)
        fin_transcripcion = time.monotonic()
        rid = request.headers.get("X-Request-Id", "")
        if not re.fullmatch(r"[a-f0-9]{32,64}", rid):
            rid = secrets.token_hex(16)
        resultado = interpretar_dialogo(frase, rid)
        if resultado is None and re.search(r"cuanto.*(?:estudie|estudiado).*hoy", normalizar(frase)):
            ms = store("summary", day=datetime.now(TZ).date().isoformat())["today"]["ms"]
            resultado = f"MESSAGE|0|HOY {int(ms)//60000} MIN"
        resultado = resultado or interpretar(frase)
        fin_comando = time.monotonic()
        tiempos = {"transcription": round((fin_transcripcion-inicio)*1000),
                   "command": round((fin_comando-fin_transcripcion)*1000),
                   "total": round((fin_comando-inicio)*1000)}
        recordar_diagnostico(frase, resultado, tiempos=tiempos)
        print(f"PCM {len(datos)} bytes, {PROVEEDOR}, STT {tiempos['transcription']} ms, comando {tiempos['command']} ms -> {resultado}", flush=True)
        return texto(resultado)
    except VozNoDisponible as exc:
        recordar_diagnostico("", "MESSAGE|0|VOZ NO DISPONIBLE", str(exc))
        print(f"Servicio de voz no disponible: {exc}", flush=True)
        return texto("MESSAGE|0|VOZ NO DISPONIBLE")
    except ValueError as exc:
        recordar_diagnostico(frase, "MESSAGE|0|REVISAR PAGINA WEB", str(exc)[:240])
        print(f"Comando no ejecutado: {type(exc).__name__}", flush=True)
        return texto("MESSAGE|0|REVISAR PAGINA WEB")
    except Exception as exc:
        recordar_diagnostico(frase, "ERROR|0|TRANSCRIPCION", type(exc).__name__)
        print(f"Transcripcion fallo: {type(exc).__name__}", flush=True)
        return texto("ERROR|0|TRANSCRIPCION", 500)


def transcribir_local(audio):
    segmentos, _ = model.transcribe(
            audio, language="es", beam_size=2,
            condition_on_previous_text=False, vad_filter=False,
            initial_prompt=contexto_voz() or ("Asistente de estudio en español de Argentina. "
                            "Estudiar Anatomía 45 minutos. Pausar. Reanudar. Reiniciar contador. "
                            "Voy a estudiar Anatomía una hora. Media hora de Fisiología quiero estudiar. "
                            "Estudiar Salud Pública durante una hora y media. "
                            "Iniciar estudio de Anatomía. Estudio libre de Fisiología. "
                            "Finalizar estudio. Cuánto tiempo llevo. "
                            "Descansar diez minutos. Cuánto estudié hoy. "
                            "Recordame repasar Anatomía mañana a las 18. "
                            "Recuérdame estudiar Fisiología hoy a las veinte. "
                            "Crear un recordatorio para repasar Farmacología mañana a las 19. "
                            "Ahora. Mañana a las 18. Con Ana. Cancelar. "
                            "Agendar un repaso. Crear un Meet ahora con Marian y Bati. "
                            "Crear un Meet con Ana mañana a las 18 durante 45 minutos." + nombres_para_voz()),
        )
    return " ".join(s.text.strip() for s in segmentos).strip()


if __name__ == "__main__":
    # Prueba local. En Render inicia Gunicorn mediante gunicorn.conf.py.
    app.run(host="127.0.0.1", port=5001, debug=False, threaded=False)
