"""Groq transcription only: no calendar actions, retries, files or secret logs."""
import io
import os
import wave

import numpy as np
import requests


class VozNoDisponible(RuntimeError):
    pass


def transcribir(audio: np.ndarray) -> str:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise VozNoDisponible("Falta configurar Groq")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        pcm = np.rint(np.clip(audio, -1, 32767 / 32768) * 32768).astype("<i2")
        wav.writeframes(pcm.tobytes())
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": "Bearer " + key},
            files={"file": ("comando.wav", buffer.getvalue(), "audio/wav")},
            data={"model": "whisper-large-v3-turbo", "language": "es",
                  "response_format": "json", "temperature": "0",
                  "prompt": "Anatomía, Fisiología, Farmacología, Histología, Bioquímica. "
                            "Estudiar una hora y media. Iniciar estudio. Pausar. Reanudar. "
                            "Finalizar estudio. Reiniciar contador. Recordame repasar. Crear un Meet ahora con Ana."},
            timeout=(5, 25),
        )
        if response.status_code != 200:
            # Do not include a response body which may contain private content.
            raise VozNoDisponible(f"Groq HTTP {response.status_code}")
        result = response.json()
        text = result.get("text") if isinstance(result, dict) else None
        if not isinstance(text, str) or len(text) > 2000:
            raise VozNoDisponible("Respuesta de voz inválida")
        return text.strip()
    except (requests.RequestException, ValueError) as exc:
        raise VozNoDisponible("No se pudo consultar Groq") from None
