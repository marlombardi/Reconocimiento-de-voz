SERVIDOR DE VOZ PARA POMODORO ESP32-C3

Recibe PCM firmado de 16 bits little-endian, mono, 16000 Hz, por POST /command.
Transcribe en espanol con Faster-Whisper base/int8 e interpreta comandos.
La version estudio-v7.7 incluye contexto de voz para estudio libre, recordatorios y Meet,
ademas de variantes como recordame, recuerdame, recordarme y crear recordatorio.
Respuesta de texto: START|45|ANATOMIA, PAUSE|0|, RESUME|0|, RESET|0|,
BREAK|10|, STATUS|0| o UNKNOWN|0|.
Estudio libre: FREE|0|ANATOMIA (sin limite, contador ascendente).
Finalizar: STOP|0|. Pausar/reanudar mantienen la misma sesion; FREE abre otra.
Ejemplos: Iniciar estudio de Anatomia; Pausar; Reanudar; Finalizar estudio.
Estudiar Anatomia 45 minutos conserva el Pomodoro; sin duracion inicia estudio libre.
Duraciones: una hora (60 min), media hora (30), una hora y media (90),
una hora y veinte (80), dos horas (120), 1h30 (90), 1,5 horas (90).
El orden es flexible: "Voy a estudiar Anatomia una hora",
"Durante una hora quiero estudiar Anatomia" y "Una hora de estudio de Anatomia".
La duracion se elimina antes de extraer la materia; tambien se aceptan materias
nuevas como Salud Publica y Medicina Interna (nombre de hasta 18 caracteres).
Los limites actuales son 1..180 minutos de estudio y 1..60 de descanso.
Una duracion cero, fuera de rango o ambigua no inicia una sesion libre.
Los nuevos comandos FREE y STOP requieren firmware V7; no cambian el formato
de los segmentos de estudio ni borran el historial de versiones anteriores.

MEET INMEDIATO
"Crea un Meet ahora con Ana", "Cree un Meet con Ana ahora", "Hacer un Meet ya
con Ana" o "Crear una reunion en este momento con Ana" usan la hora actual del
servidor en America/Buenos_Aires. Ana debe ser un alias unico de la agenda web.
Se crea el enlace de Meet y se solicita enviar la invitacion al correo guardado.
Duracion predeterminada: 45 minutos. Se puede indicar "durante media hora",
"por una hora" o "durante 30 minutos" (1..240 min).
La OLED responde MEET CREADO. Los enlaces estan en Agenda de la pagina.
No abre la videollamada ni conecta automaticamente a la otra persona.
Sin contacto, con varios contactos o con horarios contradictorios no se envia.
Repetir el mismo ID no duplica la invitacion ni cambia la hora inicial guardada.
Los eventos programados siguen exigiendo una fecha y hora futura explicitas.

DIALOGO DE CALENDARIO
Un pedido incompleto queda pendiente en memoria durante 3 minutos (un dispositivo).
"Crear un Meet con Ana" -> AHORA O CUANDO -> "Ahora" -> MEET CREADO.
"Crear un Meet" -> CON QUIEN -> "Ana" -> AHORA O CUANDO -> "Manana"
-> A QUE HORA -> "18" -> MEET CREADO.
"Recordame repasar Anatomia" -> QUE DIA -> "Manana a las 18".
Cada respuesta se graba con la misma pulsacion larga habitual, sin repetir el pedido.
"Cancelar" descarta el pedido; un comando de estudio o de calendario nuevo lo reemplaza.
No se envia nada hasta completar los datos. Una falla al crear el evento descarta
el dialogo para no repetir automaticamente una invitacion de resultado incierto.
Se pierde el pedido incompleto si se reinicia el servidor o vence el plazo.
Whisper local recibe los alias de Contactos como contexto (cache de 60 segundos,
sin correos). Si un nombre no coincide pero hay una unica sugerencia cercana,
la OLED pregunta QUISISTE seguido del alias. Decir Si confirma ese contacto;
Cancelar o No descarta el pedido. Nunca se selecciona por similitud sin confirmar.
Confirmaciones naturales: Si, si; Si, correcto; Si, Marian; Si, ese; Claro que si;
Confirmo. Una negacion, otro nombre o un comando adicional no confirma.
REUNIONES CON DOS CONTACTOS
"Crear un Meet ahora con Marian y Bati" invita a ambos al mismo evento y enlace.
Tambien: "Crear una reunion con Marian y Bati manana a las 18". Ambos deben estar
guardados en Contactos. Se aceptan separadores y/e/coma y hasta dos contactos.
Si falta un nombre, se pide REPETI LOS NOMBRES y no se invita solo al reconocido.
Una sugerencia de nombre parecido se confirma sin perder al otro participante.
El dialogo AHORA O CUANDO conserva ambos invitados. Alias repetidos y correos
repetidos no duplican destinatarios. Las pruebas usan Google simulado, sin enviar
invitaciones reales; validar el reconocimiento real con el microfono.
Mientras espera esta confirmacion, Whisper recibe contexto corto de respuestas
afirmativas y negativas en lugar del contexto general de comandos de estudio.

DESPLIEGUE
Dockerfile incluye el modelo en la imagen. Gunicorn usa un proceso y dos hilos;
Whisper trabaja con un hilo de CPU.
Groq opcional: configurar GROQ_API_KEY como secreto de Render y luego
STT_PROVIDER=groq; el valor predeterminado es local. Requiere redesplegar.
Con Groq no se carga el modelo de CPU al iniciar. Se envia un WAV mono 16 kHz
a whisper-large-v3-turbo, idioma es, HTTPS verificado, timeout 5/25 s,
sin reintentos automaticos ni guardado de audio. La ESP32 sigue usando el
mismo endpoint y token: la clave de Groq nunca se copia al firmware.
GET /health informa speech_provider (local o groq), sin revelar claves.
Una falla del proveedor muestra VOZ NO DISPONIBLE y no ejecuta comandos.
Para volver al modo anterior: STT_PROVIDER=local y redesplegar.
render.yaml configura un servicio web Docker en plan free y genera
POMODORO_TOKEN automaticamente al crear el Blueprint.
GET /health es publico; POST /command requiere:
  Content-Type: application/octet-stream
  X-Device-Token: valor secreto de POMODORO_TOKEN
El token debe tener al menos 32 caracteres ASCII. Se configura como variable
de entorno y en el dispositivo, sin publicarlo en el repositorio.
GET /command/last requiere ese mismo token: muestra la ultima transcripcion
y respuesta durante un maximo de diez minutos, solo en memoria del proceso.
Incluye timings_ms con transcripcion, ejecucion del comando y total del servidor;
no incluye el despertar de Render, la conexion Wi-Fi ni la subida del audio.
No se guardan audios ni transcripciones en archivos o en los logs.
Render termina TLS/HTTPS; el proceso escucha en 0.0.0.0 y el puerto PORT.

LIMITES DE LA PRUEBA
Cancelacion desde la pagina: POST /api/calendar/cancel requiere autenticacion
del dispositivo y un ID de actividad conocido. Elimina el evento en primary;
para Meet solicita avisar a todos los invitados (sendUpdates=all). Un resultado
incierto se registra como cancel_uncertain para revisar/reintentar sin crear otro
evento. Quitar una actividad de la pagina es una operacion separada de Sites.
Pruebas de cancelacion sin Google real: python -m unittest -v test_cancelar

El plan gratuito puede suspenderse al quedar inactivo. El primer pedido
necesita despertar el servicio y cargar el modelo. Medir memoria y latencia
en el servidor real antes de dar por terminada la migracion.
El firmware local previo necesita una actualizacion para HTTPS, autenticacion
y espera de arranque. Este repositorio contiene solamente el servidor.

PRUEBAS
En una PC con las dependencias de voz instaladas: python verificar.py
Pruebas de duraciones, orden, estudio libre y agenda:
  python -m unittest -v test_duraciones test_estudio_libre test_agenda test_voz_groq test_dialogo
Carga el modelo local y verifica autenticacion, PCM e interpretacion mediante
transcripciones controladas; no reemplaza una prueba de voz en hardware.
