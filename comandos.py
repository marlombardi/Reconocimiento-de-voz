import re
import unicodedata

def normalizar(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))

def tiempo_minutos(s: str, defecto: int) -> int:
    m = re.search(r"\b(\d{1,3})\s*(?:minutos?|mins?)?\b", s)
    if m:
        return int(m.group(1))
    nombres = {
        "cinco": 5, "diez": 10, "quince": 15, "veinte": 20,
        "veinticinco": 25, "treinta": 30, "cuarenta": 40,
        "cuarenta y cinco": 45, "cuarenta y cinco minutos": 45,
        "cincuenta": 50, "sesenta": 60,
    }
    for nombre, valor in sorted(nombres.items(), key=lambda kv: -len(kv[0])):
        if re.search(r"\b" + re.escape(nombre) + r"\b", s):
            return valor
    return defecto

def interpretar(frase: str) -> str:
    s = normalizar(frase)
    if re.search(r"\b(finalizar|finaliza|finalizame|terminar|termina|cerrar sesion|fin de estudio)\b", s):
        return "STOP|0|"
    # Antes de START: "empezar de nuevo" debe reiniciar la sesion existente.
    if re.search(
        r"\b(reinicia|reiniciar|reinicie|reiniciame|reset|resetear|resetea|reseteame|"
        r"volver a empezar|empezar de nuevo|comenzar de nuevo|volver al inicio)\b", s
    ):
        return "RESET|0|"
    if re.search(r"\b(cuanto falta|cuanto tiempo falta|cuanto llevo|cuanto tiempo llevo|tiempo de estudio|tiempo restante|que tiempo queda|cuantos minutos quedan)\b", s):
        return "STATUS|0|"
    if re.search(r"\b(pausa|pausar|detene|detener|parar|frenar)\b", s):
        return "PAUSE|0|"
    if re.search(r"\b(reanuda|reanudar|continuar|continua|seguir|retomar)\b", s):
        return "RESUME|0|"
    if re.search(r"\b(descanso|descansar|recreo)\b", s):
        minutos = tiempo_minutos(s, 5)
        return f"BREAK|{minutos}|" if 1 <= minutos <= 60 else "UNKNOWN|0|"
    if re.search(r"\b(empeza|empezar|empieza|inicia|iniciar|arranca|arrancar|estudiar|estudio|pone|poner|programa|cronometro)\b", s):
        materias = ["anatomia", "fisiologia", "farmacologia", "patologia",
                    "histologia", "embriologia", "bioquimica", "microbiologia",
                    "cardiologia", "neurologia", "medicina", "inmunologia"]
        materia = next((x.upper() for x in materias if re.search(r"\b" + x + r"\b", s)), "ESTUDIO")
        libre = bool(re.search(r"\b(libre|sin limite|sin temporizador|cronometro)\b", s))
        estudio_sin_duracion = bool(re.search(r"\b(estudiar|estudio)\b", s)) and tiempo_minutos(s, 0) == 0
        if (libre or estudio_sin_duracion) and not re.search(r"\b(pomodoro|temporizador)\b", s.replace("sin temporizador", "")):
            # Free study may use other subjects, without reducing them to ESTUDIO.
            match = re.search(r"\b(?:estudio(?:\s+libre)?|estudiar|cronometro)(?:\s+(?:de|sobre))?\s+(.+?)(?=\s+sin (?:limite|temporizador)\b|$)", s)
            if match:
                nombre = re.sub(r"[^a-z0-9 -]", "", match[1]).strip()
                if nombre and nombre not in ("libre", "sin limite", "sin temporizador"):
                    materia = nombre[:18].upper()
            return f"FREE|0|{materia}"
        minutos = tiempo_minutos(s, 25)
        if not 1 <= minutos <= 180:
            return "UNKNOWN|0|"
        return f"START|{minutos}|{materia}"
    return "UNKNOWN|0|"
