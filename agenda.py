"""Calendar OAuth + persisted study bridge. Secrets never leave the backend."""
import json
import os
import re
import secrets
import time
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from cryptography.fernet import Fernet
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import Flow
from flask import Blueprint, request, redirect, jsonify
from comandos import normalizar, extraer_duracion

bp = Blueprint("agenda", __name__)
TZ = ZoneInfo("America/Buenos_Aires")
SCOPES = ["https://www.googleapis.com/auth/calendar.events.owned"]
LOCK = threading.RLock()

def store(op, **kwargs):
    url = os.environ.get("STUDY_SITE_URL", "").rstrip("/")
    if not url:
        raise ValueError("La página de estudio todavía no está configurada")
    r = requests.post(url + "/api/device", json={"op": op, **kwargs}, headers={
        "X-Device-Token": os.environ["POMODORO_TOKEN"],
        "OAI-Sites-Authorization": "Bearer " + os.environ["STUDY_SITE_ACCESS_TOKEN"],
    }, timeout=20)
    if not r.ok:
        raise ValueError("La página de estudio no respondió correctamente")
    return r.json()

def configured():
    return all(os.environ.get(k) for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "OAUTH_ENCRYPTION_KEY", "STUDY_SITE_URL"))

def flow(state=None):
    f = Flow.from_client_config({"web": {
        "client_id": os.environ["GOOGLE_CLIENT_ID"], "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }}, scopes=SCOPES, state=state)
    f.redirect_uri = os.environ.get("GOOGLE_REDIRECT_URI", "https://pomodoro-voz-prueba.onrender.com/google/callback")
    return f

def save_credentials(c):
    value = Fernet(os.environ["OAUTH_ENCRYPTION_KEY"].encode()).encrypt(c.to_json().encode()).decode()
    store("set", key="google_credentials", value=value)

def credentials():
    if not configured():
        raise ValueError("Primero configurá Google en la página")
    with LOCK:
        value = store("get", key="google_credentials")["value"]
        if not value:
            raise ValueError("Primero conectá tu cuenta de Google en la página")
        c = Credentials.from_authorized_user_info(json.loads(Fernet(os.environ["OAUTH_ENCRYPTION_KEY"].encode()).decrypt(value.encode())), scopes=SCOPES)
        if not c.valid:
            if not c.refresh_token:
                raise ValueError("Volvé a conectar Google")
            c.refresh(Request())
            save_credentials(c)
        return c

@bp.get("/api/google/status")
def status():
    if not configured():
        return {"configured": False, "connected": False}
    value = store("get", key="google_credentials")["value"]
    return {"configured": True, "connected": bool(value)}

@bp.post("/api/google/connect")
def connect():
    if not configured():
        return {"error": "Falta configurar el cliente OAuth de Google"}, 400
    f = flow()
    url, state = f.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    # The library's default state need not be hex; supply our opaque random state explicitly.
    state = secrets.token_hex(24)
    url, _ = f.authorization_url(access_type="offline", prompt="consent", state=state)
    store("set", key="google_oauth_state:" + state, value={"created": time.time(), "verifier": f.code_verifier})
    return {"url": url}

@bp.get("/google/callback")
def callback():
    state = request.args.get("state", "")
    if not re.fullmatch(r"[a-f0-9]{48}", state):
        return "Autorización inválida. Volvé a conectar desde la página.", 400
    raw = store("consume", key="google_oauth_state:" + state)["value"]
    if not raw or time.time() - json.loads(raw)["created"] > 600 or request.args.get("error"):
        return "Autorización cancelada o vencida. Volvé a conectar desde la página.", 400
    f = flow(state)
    f.code_verifier = json.loads(raw).get("verifier")
    f.fetch_token(code=request.args.get("code", ""))
    save_credentials(f.credentials)
    return redirect(os.environ["STUDY_SITE_URL"] + "/?google=connected")

@bp.post("/telemetry")
def telemetry():
    data = request.get_json(silent=True) or {}
    return jsonify(store("ingest", segments=data.get("segments", []), state=data.get("state")))

def validate_event(p):
    if not re.fullmatch(r"[a-f0-9]{32,64}", str(p.get("id", ""))):
        raise ValueError("ID de evento inválido")
    kind = p.get("kind")
    if kind not in ("meet", "reminder"):
        raise ValueError("Tipo de evento inválido")
    title = str(p.get("title", "")).strip()
    immediate = p.get("immediate", False)
    if type(immediate) is not bool or immediate and kind != "meet":
        raise ValueError("Inicio inmediato inválido")
    start = datetime.now(TZ) if immediate else datetime.fromisoformat(str(p.get("start", "")))
    duration = p.get("duration", 45)
    reminder = p.get("reminder_minutes", 10)
    if not title or len(title) > 150 or start.tzinfo is None or (not immediate and start <= datetime.now(TZ)):
        raise ValueError("Indicá título, fecha y hora futura")
    if type(duration) is not int or not 1 <= duration <= 240 or type(reminder) is not int or not 0 <= reminder <= 40320:
        raise ValueError("Duración o aviso inválido")
    contacts = store("contacts")["contacts"]
    ids = p.get("contact_ids", [])
    if not isinstance(ids, list) or len(ids) > 10 or len(set(ids)) != len(ids):
        raise ValueError("Contactos inválidos")
    selected = [c for c in contacts if c["id"] in ids]
    if len(selected) != len(ids) or kind == "meet" and not selected:
        raise ValueError("Elegí un contacto de tu agenda")
    result = {"id": p["id"], "kind": kind, "title": title, "start": start.isoformat(), "duration": duration,
              "reminder_minutes": reminder, "contact_ids": ids}
    if immediate:
        result["immediate"] = True
    return result, selected

def event_result(event):
    entries = event.get("conferenceData", {}).get("entryPoints", [])
    return {"event_url": event.get("htmlLink"), "meet_url": event.get("hangoutLink") or next((x["uri"] for x in entries if x.get("entryPointType") == "video"), None),
            "message": "Evento creado en Google Calendar."}

def create_event(raw):
    p, contacts = validate_event(raw)
    c = credentials()
    headers = {"Authorization": "Bearer " + c.token}
    url = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
    body = {"id": p["id"], "summary": p["title"],
            "start": {"dateTime": p["start"], "timeZone": "America/Buenos_Aires"},
            "end": {"dateTime": (datetime.fromisoformat(p["start"]) + timedelta(minutes=p["duration"])).isoformat(), "timeZone": "America/Buenos_Aires"},
            "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": p["reminder_minutes"]}]}}
    if p["kind"] == "meet":
        body["attendees"] = [{"email": email} for email in dict.fromkeys(x["email"].lower() for x in contacts)]
        body["conferenceData"] = {"createRequest": {"requestId": p["id"], "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
    with LOCK:
        claim = store("claim_action", id=p["id"], kind=p["kind"], title=p["title"], payload=p)
        old = claim["action"]
        if not claim["created"]:
            previous = json.loads(old["payload"])
            current = p
            if previous.get("immediate") is True and p.get("immediate") is True:
                # "Now" is evaluated again on retry. Compare the intent while
                # preserving the original stored date and invitation ID.
                previous = {k: v for k, v in previous.items() if k != "start"}
                current = {k: v for k, v in p.items() if k != "start"}
            if previous != current:
                raise ValueError("El ID corresponde a otra solicitud")
            if old["status"] == "created":
                return json.loads(old["result"])
            # Never blindly repeat an insert that may already have sent invitations.
            r = requests.get(url + "/" + p["id"], headers=headers, timeout=15)
            if r.ok:
                result = event_result(r.json())
                store("update_action", id=p["id"], status="created", result=result)
                return result
            raise ValueError("Revisá Calendar antes de intentar otra vez; no se repitió la invitación")
        try:
            r = requests.post(url, params={"conferenceDataVersion": 1, "sendUpdates": "all" if contacts else "none"}, headers=headers, json=body, timeout=20)
            if not r.ok:
                store("update_action", id=p["id"], status="failed", result={"error": "Google rechazó la solicitud", "http": r.status_code})
                raise ValueError("Google rechazó la solicitud. Revisá la autorización y los permisos")
            result = event_result(r.json())
            store("update_action", id=p["id"], status="created", result=result)
            return result
        except requests.RequestException:
            store("update_action", id=p["id"], status="uncertain", result={"error": "Respuesta pendiente; revisá Calendar antes de repetir"})
            raise ValueError("No se pudo confirmar el resultado. Revisá Calendar") from None

@bp.post("/api/calendar/create")
def create():
    return jsonify(create_event(request.get_json()))


def cancel_event(event_id):
    if not isinstance(event_id, str) or not re.fullmatch(r"[a-f0-9]{32,64}", event_id):
        raise ValueError("ID de evento inválido")
    with LOCK:
        action = store("get_action", id=event_id).get("action")
        if not action:
            raise ValueError("La actividad no existe en esta agenda")
        if action["status"] == "cancelled":
            return {"message": "El evento ya estaba cancelado en Google Calendar."}
        if action["status"] not in ("created", "uncertain", "cancel_uncertain"):
            raise ValueError("Revisá el estado del evento antes de cancelarlo")
        c = credentials()
        old_result = json.loads(action.get("result") or "{}")
        try:
            r = requests.delete("https://www.googleapis.com/calendar/v3/calendars/primary/events/" + event_id,
                                headers={"Authorization": "Bearer " + c.token},
                                params={"sendUpdates": "all" if action["kind"] == "meet" else "none"}, timeout=20)
            if r.status_code not in (200, 204, 404, 410):
                raise ValueError("Google rechazó la cancelación. Revisá tu autorización")
        except requests.RequestException:
            store("update_action", id=event_id, status="cancel_uncertain", result={**old_result, "error": "No se confirmó la cancelación; revisá Google Calendar"})
            raise ValueError("No se confirmó la cancelación. Revisá Google Calendar antes de continuar") from None
        result = {k: v for k, v in old_result.items() if k != "error"}
        result["message"] = "Evento cancelado en Google Calendar."
        store("update_action", id=event_id, status="cancelled", result=result)
        return result


@bp.post("/api/calendar/cancel")
def cancel():
    payload = request.get_json(silent=True) or {}
    return jsonify(cancel_event(payload.get("id")))

def scheduled_start(s, now):
    """Return an explicit scheduled time or a request for missing details."""
    if re.search(r"\bhoy\b", s):
        day = now.date()
    elif re.search(r"(?<!de la )(?<!por la )\bmanana\b", s):
        day = (now + timedelta(days=1)).date()
    else:
        m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", s)
        if not m:
            return "MESSAGE|0|DECIME HOY O MANANA"
        try:
            day = datetime(int(m[3]), int(m[2]), int(m[1])).date()
        except ValueError:
            return "MESSAGE|0|FECHA INVALIDA"
    # Whisper normally renders spoken hours as digits; accept named Spanish hours too.
    hours = {"una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12}
    for word, n in hours.items():
        s = re.sub(r"(a las?\s+)" + word + r"\b", lambda m: m[1] + str(n), s)
    m = re.search(r"\ba las?\s+(\d{1,2})(?::(\d{2})|\s+y\s+(media|cuarto))?", s)
    if not m:
        return "MESSAGE|0|DECIME A QUE HORA"
    hour, minute = int(m[1]), int(m[2] or (30 if m[3] == "media" else 15 if m[3] else 0))
    if 1 <= hour <= 12 and not re.search(r"\b(de la manana|de la tarde|de la noche|madrugada|mediodia|medianoche)\b", s):
        return "MESSAGE|0|USA HORA DE 24 H"
    if 1 <= hour <= 11 and re.search(r"\b(tarde|noche)\b", s): hour += 12
    if hour == 12 and "madrugada" in s: hour = 0
    if hour == 12 and "medianoche" in s: hour = 0
    try:
        start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ)
    except ValueError:
        return "MESSAGE|0|HORA INVALIDA"
    return start


def grupo_contactos(s):
    return re.search(r"\bcon\s+(.+?)(?=\s+(?:ahora|ya|hoy|manana|a las?|durante|por)\b|[.!?]|$)", s)


def nombres_contactos(s):
    match = grupo_contactos(s)
    if not match: return []
    parts = re.split(r"\s+(?:y|e)\s+|,\s*(?:(?:y|e)\s+)?", match[1])
    return [re.sub(r"^(?:con|a)\s+", "", p.strip()) for p in parts if p.strip()]


def buscar_contactos(s, contacts):
    group = grupo_contactos(s)
    if not group:
        found = [c for c in contacts if re.search(r"(?<!\w)" + re.escape(normalizar(c["alias"])) + r"(?!\w)", s)]
        return (found, None) if len(found) == 1 else ([], "MESSAGE|0|INDICA UN CONTACTO")
    aliases = {normalizar(c["alias"]): c for c in contacts}
    names = [group[1]] if group[1] in aliases else nombres_contactos(s)
    if len(names) > 2: return [], "MESSAGE|0|MAXIMO DOS CONTACTOS"
    if not names or any(n not in aliases for n in names):
        return [], "MESSAGE|0|REPETI CONTACTOS" if len(names) > 1 else "MESSAGE|0|INDICA UN CONTACTO"
    found = list({aliases[n]["id"]: aliases[n] for n in names}.values())
    return found, None


def voice_calendar(text, request_id):
    """Use a saved contact and either an explicit schedule or an immediate Meet."""
    s = normalizar(text)
    reminder_words = r"recordatorios?|recordame|recordarme|recordar|recorda|recuerdame|recuerdeme|recuerda|acordame|avisame|agenda|agendar|agendame"
    kind = "meet" if re.search(r"\b(meet|mit|reunion|videollamada)\b", s) else "reminder" if re.search(r"\b(" + reminder_words + r")\b", s) else None
    if not kind:
        return None
    if not configured():
        return "MESSAGE|0|CONECTA GOOGLE WEB"
    contacts = store("contacts")["contacts"] if kind == "meet" else []
    found, contact_error = buscar_contactos(s, contacts) if kind == "meet" else ([], None)
    if contact_error:
        return contact_error
    immediate = kind == "meet" and bool(re.search(r"\b(ahora|ya|ahorita|en este momento|en este instante|inmediatamente)\b", s))
    if immediate and re.search(r"\b(no ahora|ahora no|no ya|ya no|manana|a las?)\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", s):
        return "MESSAGE|0|INDICA UN HORARIO"
    start = None if immediate else scheduled_start(s, datetime.now(TZ))
    if isinstance(start, str):
        return start
    duration = 45 if kind == "meet" else 15
    clause = re.search(r"\b(?:durante|por)\s+(?!la\b|el\b|favor\b)(.+)", s)
    if clause:
        try:
            duration, _ = extraer_duracion(clause[1])
        except ValueError:
            duration = None
        if duration is None or not 1 <= duration <= 240:
            return "MESSAGE|0|DURACION INVALIDA"
    reminder_verb = next((m for m in re.finditer(r"\w+", text) if re.fullmatch(reminder_words, normalizar(m[0]))), None)
    title = "Sesión de estudio" if kind == "meet" else text[reminder_verb.end():].strip() if reminder_verb else text
    title = re.sub(r"^(?:de|para|que)\s+", "", title, flags=re.I)
    title = re.split(r"\b(?:hoy|mañana|manana|a las?)\b", title, flags=re.I)[0].strip(" .,:") or "Repaso de estudio"
    payload = {"id": request_id, "kind": kind, "title": title[:150], "duration": duration,
               "reminder_minutes": 0 if immediate or kind == "reminder" else 10,
               "contact_ids": [c["id"] for c in found]}
    if immediate:
        payload["immediate"] = True
    else:
        payload["start"] = start.isoformat()
    create_event(payload)
    return "MESSAGE|0|" + ("MEET CREADO" if kind == "meet" else "RECORDATORIO CREADO")
