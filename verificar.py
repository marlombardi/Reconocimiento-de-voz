"""Comprueba contrato del servicio sin abrir puertos ni modificar V4."""
import os
import secrets
os.environ["POMODORO_TOKEN"] = secrets.token_hex(32)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["STT_PROVIDER"] = "local"
os.environ.pop("WHISPER_MODEL_PATH", None)
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import server_voz as s

class Control:
    frase = ""
    def transcribe(self, audio, **kw):
        assert audio.shape == (16000,) and audio.dtype == np.float32
        assert kw["language"] == "es"
        return iter([SimpleNamespace(text=self.frase)]), None

cliente = s.app.test_client()
assert cliente.get("/health").json["version"] == "estudio-v7.3"
assert cliente.get("/command/last").status_code == 401
assert cliente.post("/command", data=bytes(32000)).status_code == 401
assert cliente.post("/command", headers={"X-Device-Token": "incorrecta"}, data=bytes(32000)).status_code == 401
headers = {"X-Device-Token": os.environ["POMODORO_TOKEN"]}
assert cliente.get("/command/last", headers=headers).json == {"available": False}
def post(datos, tipo="application/octet-stream"):
    return cliente.post("/command", headers=headers, data=datos, content_type=tipo)
assert post(bytes(32000), "audio/wav").status_code == 415
assert post(bytes(100)).status_code == 400
assert post(bytes(32001)).status_code == 400
assert post(bytes(384002)).status_code == 400
assert post(bytes(400002)).status_code == 413
silencio = post(bytes(32000))
assert silencio.status_code == 200 and silencio.text == "UNKNOWN|0|"
control = Control()
modelo_real = s.model
pcm = np.zeros(16000, dtype="<i2")
pcm[0] = 3000
s.model = control
try:
    for frase, esperado in [
        ("Estudiar Anatomía 45 minutos", "START|45|ANATOMIA"),
        ("Voy a estudiar Anatomía una hora", "START|60|ANATOMIA"),
        ("Durante una hora quiero estudiar Fisiología", "START|60|FISIOLOGIA"),
        ("Reiniciar contador", "RESET|0|"),
        ("Empezar de nuevo", "RESET|0|"),
        ("Pausar", "PAUSE|0|"),
        ("Reanudar", "RESUME|0|"),
        ("Descansar diez minutos", "BREAK|10|"),
        ("Cuánto falta", "STATUS|0|"),
        ("Iniciar estudio de Anatomía", "FREE|0|ANATOMIA"),
        ("Estudiar Fisiología", "FREE|0|FISIOLOGIA"),
        ("Finalizar estudio", "STOP|0|"),
        ("Cuánto tiempo llevo", "STATUS|0|"),
    ]:
        control.frase = frase
        r = post(pcm.tobytes())
        assert r.status_code == 200 and r.text == esperado, (frase, r.text)
        assert r.headers["Cache-Control"] == "no-store"
        diagnostic = cliente.get("/command/last", headers=headers)
        assert diagnostic.status_code == 200 and diagnostic.json["transcript"] == frase
        assert diagnostic.json["result"] == esperado
        assert diagnostic.json["timings_ms"]["total"] >= 0
    with patch.object(s.time, "time", return_value=s.ultima_voz["captured_at"] + 601):
        assert cliente.get("/command/last", headers=headers).json == {"available": False}
    import agenda
    with patch.object(agenda, "configured", return_value=True), patch.object(agenda, "store", return_value={"contacts": [{"id": "ana", "alias": "ana", "email": "ana@example.invalid"}]}), patch.object(agenda, "create_event") as crear:
        control.frase = "Crear un Meet con Ana"
        assert post(pcm.tobytes()).text == "MESSAGE|0|AHORA O CUANDO"
        crear.assert_not_called()
        control.frase = "Ahora"
        assert post(pcm.tobytes()).text == "MESSAGE|0|MEET CREADO"
        crear.assert_called_once()
        assert crear.call_args.args[0]["immediate"] is True
    with patch.object(s, "PROVEEDOR", "groq"), patch.object(s, "transcribir_groq", return_value="Una hora de Anatomía quiero estudiar") as groq:
        assert post(pcm.tobytes()).text == "START|60|ANATOMIA"
        groq.assert_called_once()
    with patch.object(s, "PROVEEDOR", "groq"), patch.object(s, "transcribir_groq", side_effect=s.VozNoDisponible("Groq HTTP 429")), patch.object(s, "voice_calendar") as calendar, patch.object(s, "transcribir_local") as local:
        assert post(pcm.tobytes()).text == "MESSAGE|0|VOZ NO DISPONIBLE"
        calendar.assert_not_called()
        local.assert_not_called()
    class Fallo:
        def transcribe(self, *a, **kw):
            raise RuntimeError("prueba controlada")
    s.model = Fallo()
    assert post(pcm.tobytes()).status_code == 500
finally:
    s.model = modelo_real
print("OK: modelo real base/int8 cargado; auth, PCM, limites, comandos y error controlado.")
print("Falta validar Docker/Render, consumo de memoria y latencia en el plan gratuito.")
