SERVIDOR DE VOZ PARA POMODORO ESP32-C3

Recibe PCM firmado de 16 bits little-endian, mono, 16000 Hz, por POST /command.
Transcribe en espanol con Faster-Whisper base/int8 e interpreta comandos.
La version estudio-v7 incluye contexto de voz para estudio libre, recordatorios y Meet,
ademas de variantes como recordame, recuerdame, recordarme y crear recordatorio.
Respuesta de texto: START|45|ANATOMIA, PAUSE|0|, RESUME|0|, RESET|0|,
BREAK|10|, STATUS|0| o UNKNOWN|0|.
Estudio libre: FREE|0|ANATOMIA (sin limite, contador ascendente).
Finalizar: STOP|0|. Pausar/reanudar mantienen la misma sesion; FREE abre otra.
Ejemplos: Iniciar estudio de Anatomia; Pausar; Reanudar; Finalizar estudio.
Estudiar Anatomia 45 minutos conserva el Pomodoro; sin duracion inicia estudio libre.
Los nuevos comandos FREE y STOP requieren firmware V7; no cambian el formato
de los segmentos de estudio ni borran el historial de versiones anteriores.

DESPLIEGUE
Dockerfile incluye el modelo en la imagen. Gunicorn usa un proceso y dos hilos;
Whisper trabaja con un hilo de CPU.
render.yaml configura un servicio web Docker en plan free y genera
POMODORO_TOKEN automaticamente al crear el Blueprint.
GET /health es publico; POST /command requiere:
  Content-Type: application/octet-stream
  X-Device-Token: valor secreto de POMODORO_TOKEN
El token debe tener al menos 32 caracteres ASCII. Se configura como variable
de entorno y en el dispositivo, sin publicarlo en el repositorio.
GET /command/last requiere ese mismo token: muestra la ultima transcripcion
y respuesta durante un maximo de diez minutos, solo en memoria del proceso.
No se guardan audios ni transcripciones en archivos o en los logs.
Render termina TLS/HTTPS; el proceso escucha en 0.0.0.0 y el puerto PORT.

LIMITES DE LA PRUEBA
El plan gratuito puede suspenderse al quedar inactivo. El primer pedido
necesita despertar el servicio y cargar el modelo. Medir memoria y latencia
en el servidor real antes de dar por terminada la migracion.
El firmware local previo necesita una actualizacion para HTTPS, autenticacion
y espera de arranque. Este repositorio contiene solamente el servidor.

PRUEBAS
En una PC con las dependencias de voz instaladas: python verificar.py
Carga el modelo local y verifica autenticacion, PCM e interpretacion mediante
transcripciones controladas; no reemplaza una prueba de voz en hardware.
