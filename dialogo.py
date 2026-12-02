"""Short, in-memory calendar follow-ups for the single authenticated device."""
import re
import threading
import time
from difflib import SequenceMatcher

from agenda import voice_calendar, store
from comandos import interpretar, normalizar, numero

LOCK = threading.RLock()
pendiente = None
TTL = 180
CALENDARIO = r"\b(meet|mit|reunion|videollamada|recordatorios?|recordame|recordarme|recordar|recorda|recuerdame|recuerdeme|recuerda|acordame|avisame|agenda|agendar|agendame)\b"
PREGUNTAS = {
    "MESSAGE|0|INDICA UN CONTACTO": ("contacto", "MESSAGE|0|CON QUIEN"),
    "MESSAGE|0|DECIME HOY O MANANA": ("fecha", "MESSAGE|0|QUE DIA"),
    "MESSAGE|0|DECIME A QUE HORA": ("hora", "MESSAGE|0|A QUE HORA"),
    "MESSAGE|0|USA HORA DE 24 H": ("hora", "MESSAGE|0|HORA DE 24 H"),
    "MESSAGE|0|HORA INVALIDA": ("hora", "MESSAGE|0|A QUE HORA"),
    "MESSAGE|0|FECHA INVALIDA": ("fecha", "MESSAGE|0|QUE DIA"),
}


def sugerir_contacto(frase):
    s = normalizar(frase)
    if not re.search(r"\b(meet|mit|reunion|videollamada)\b", s): return None
    match = re.search(r"\bcon\s+(.+?)(?=\s+(?:ahora|ya|hoy|manana|a las?|durante|por)\b|[.,!?]|$)", s)
    if not match: return None
    nombre = match[1].strip()
    contacts = store("contacts")["contacts"]
    scores = sorted([(SequenceMatcher(None, nombre, normalizar(c["alias"])).ratio(), normalizar(c["alias"])) for c in contacts], reverse=True)
    if not scores or scores[0][0] < 0.82 or (len(scores) > 1 and scores[0][0] - scores[1][0] < 0.08): return None
    alias = scores[0][1]
    return s[:match.start(1)] + alias + s[match.end(1):], alias


def completar(texto, etapa):
    s = normalizar(texto).strip(" .,!¿?¡")
    if etapa == "contacto":
        return "con " + re.sub(r"^con\s+", "", s) if len(s) <= 80 else None
    if etapa == "fecha":
        return s if re.search(r"\b(ahora|ya|hoy|manana)\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", s) else None
    if re.search(r"\b(ahora|ya)\b", s): return s
    s = re.sub(r"^(?:a las?|las?|a eso de las?)\s+", "", s)
    if re.fullmatch(r"\d{1,2}(?::\d{2})?(?:\s+de la (?:manana|tarde|noche))?", s):
        return "a las " + s
    # A short named hour, e.g. "dieciocho" or "seis de la tarde".
    m = re.fullmatch(r"([a-z]+(?: y [a-z]+)?)(\s+de la (?:manana|tarde|noche))?", s)
    if m:
        value = numero(m[1])
        if 0 < value <= 23:
            return "a las " + str(int(value)) + (m[2] or "")
    return None


def interpretar_dialogo(texto, request_id):
    global pendiente
    s = normalizar(texto).strip(" .,!¿?¡")
    with LOCK:
        vencido = pendiente is not None and time.monotonic() - pendiente["created"] > TTL
        if vencido: pendiente = None
        if re.fullmatch(r"(?:cancelar|cancela|cancelalo|olvidalo|dejalo|no)(?: el pedido)?", s):
            habia = pendiente is not None
            pendiente = None
            return "MESSAGE|0|PEDIDO CANCELADO" if habia else "MESSAGE|0|SIN PEDIDO PENDIENTE"
        nuevo = bool(re.search(CALENDARIO, s))
        if nuevo:
            pendiente = None
            frase, rid, created = texto, request_id, time.monotonic()
        elif pendiente:
            # Timer controls and new study sessions take priority over follow-ups.
            if interpretar(texto) != "UNKNOWN|0|" or re.search(r"\bcuanto\b.*\bhoy\b", s):
                pendiente = None
                return None
            p = pendiente
            if p["etapa"] == "confirmar_contacto":
                if not re.fullmatch(r"si|si correcto|correcto|exacto|confirmo|dale", s):
                    return "MESSAGE|0|DECIME SI O CANCELAR"
                respuesta = ""
            else:
                respuesta = completar(texto, p["etapa"])
            if respuesta is None: return "MESSAGE|0|REPETI LA RESPUESTA"
            frase = p["frase"]
            if p["etapa"] == "hora":
                frase = re.sub(r"\ba las?\s+\w+(?::\d{2})?(?:\s+y\s+(?:media|cuarto))?(?:\s+de la (?:manana|tarde|noche))?", "", normalizar(frase))
            if p["etapa"] == "fecha":
                frase = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", "", frase)
            frase += " " + respuesta
            rid, created = p["rid"], p["created"]
            pendiente = None  # Never automatically retry a possibly executed action.
        else:
            if interpretar(texto) != "UNKNOWN|0|" or re.search(r"\bcuanto\b.*\bhoy\b", s):
                return None
            return "MESSAGE|0|REPETI PEDIDO ENTERO" if vencido else None
        result = voice_calendar(frase, rid)
        pregunta = PREGUNTAS.get(result)
        if pregunta:
            etapa, mensaje = pregunta
            if etapa == "contacto":
                sugerencia = sugerir_contacto(frase)
                if sugerencia:
                    frase, alias = sugerencia
                    etapa, mensaje = "confirmar_contacto", "MESSAGE|0|QUISISTE " + alias.upper()[:18]
            if etapa == "fecha" and re.search(r"\b(meet|mit|reunion|videollamada)\b", normalizar(frase)):
                mensaje = "MESSAGE|0|AHORA O CUANDO"
            pendiente = {"frase": frase, "rid": rid, "created": created, "etapa": etapa}
            return mensaje
        return result
