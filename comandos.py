import re
import unicodedata

def normalizar(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).strip()

_UNIDADES = dict(zip(
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho diecinueve veinte veintiuno veintidos veintitres veinticuatro veinticinco veintiseis veintisiete veintiocho veintinueve".split(),
    range(30)))
_UNIDADES.update(un=1, una=1, veintiun=21)
_DECENAS = dict(zip("treinta cuarenta cincuenta sesenta setenta ochenta noventa".split(), range(30, 100, 10)))
_CENTENAS = dict(zip("cien doscientos trescientos cuatrocientos quinientos seiscientos setecientos ochocientos novecientos".split(), range(100, 1000, 100)))
_CENTENAS["ciento"] = 100
_PEQUENO = (r"(?:" + "|".join(sorted(_DECENAS, key=len, reverse=True)) + r")(?: y (?:uno|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve))?|(?:" + "|".join(sorted(_UNIDADES, key=len, reverse=True)) + r")")
_NUMERO = (r"(?:\d+(?:[.,]\d+)?|(?:" + "|".join(_CENTENAS) + r")(?: (?:" + _PEQUENO + r"))?|" + _PEQUENO + r")")
_DURACION = re.compile(
    r"(?<!\w)(?P<n>-?(?:media|un cuarto de|tres cuartos de|" + _NUMERO + r"))\s*"
    r"(?P<u>horas?|hs?|minutos?|mins?|min|m)\b"
    r"(?:\s+y\s+(?P<f>media|un cuarto|cuarto)|\s+y\s+(?P<extra>" + _NUMERO +
    r")(?!\w)(?!\s*(?:minutos?|mins?|min|m)\b))?")
_COMPACTA = re.compile(r"(?<!\w)(-?\d+)\s*h\s*(\d{1,2})(?:\s*(?:minutos?|mins?|min|m))?(?!\w)")


def numero(s: str) -> float:
    if re.fullmatch(r"-?\d+(?:[.,]\d+)?", s):
        return float(s.replace(",", "."))
    if s.startswith("-"):
        return -numero(s[1:])
    if s == "media": return 0.5
    if s == "un cuarto de": return 0.25
    if s == "tres cuartos de": return 0.75
    return float(sum(_UNIDADES.get(w, _DECENAS.get(w, _CENTENAS.get(w, 0))) for w in s.split()))


def extraer_duracion(s: str):
    """Return minutes and text without duration; None means no duration was given.

    Keep zero/invalid/conflicting durations distinct from absent durations so they
    cannot accidentally start free study. All matches use normalized text offsets.
    """
    compacta = _COMPACTA.search(s)
    if compacta:
        if int(compacta[1]) < 0 or int(compacta[2]) >= 60:
            raise ValueError("Minutos inválidos")
        resto = s[:compacta.start()] + " " + s[compacta.end():]
        if _DURACION.search(resto) or _COMPACTA.search(resto):
            raise ValueError("Varias duraciones")
        return int(compacta[1]) * 60 + int(compacta[2]), resto
    matches = list(_DURACION.finditer(s))
    if matches:
        tipos = [m["u"].startswith("h") for m in matches]
        if len(matches) > 2 or len(set(tipos)) != len(tipos):
            raise ValueError("Varias duraciones")
        if len(matches) == 2 and not re.fullmatch(r"[\s,]*(?:y\s*)?", s[matches[0].end():matches[1].start()]):
            raise ValueError("Duración ambigua")
        total = 0.0
        for m, horas in zip(matches, tipos):
            valor = numero(m["n"])
            if valor < 0 or (m["f"] and not horas):
                raise ValueError("Duración inválida")
            total += valor * (60 if horas else 1)
            if m["f"]: total += 30 if m["f"] == "media" else 15
            if m["extra"]:
                extra = numero(m["extra"])
                if not horas or not 0 <= extra < 60 or not extra.is_integer():
                    raise ValueError("Minutos inválidos")
                total += extra
        if not total.is_integer():
            raise ValueError("Usá minutos enteros")
        for m in reversed(matches):
            s = s[:m.start()] + " " + s[m.end():]
        return int(total), s
    # Preserve short commands such as "Estudiar Anatomía 45". Multiple numbers
    # or unquantified units must be clarified instead of becoming a course name.
    if re.search(r"\b(horas?|minutos?|mins?|hs?)\b", s):
        raise ValueError("Indicá una duración")
    sueltos = list(re.finditer(r"(?<!\w)-?" + _NUMERO + r"(?!\w)", s))
    # Articles 'un/una' in "un Pomodoro" are not unitless durations.
    sueltos = [m for m in sueltos if m[0] not in ("un", "una", "uno")]
    if len(sueltos) > 1:
        raise ValueError("Varias duraciones")
    if sueltos:
        m = sueltos[0]
        valor = numero(m[0])
        if not valor.is_integer(): raise ValueError("Usá minutos enteros")
        return int(valor), s[:m.start()] + " " + s[m.end():]
    return None, s


def tiempo_minutos(s: str, defecto: int) -> int:
    minutos, _ = extraer_duracion(normalizar(s))
    return defecto if minutos is None else minutos


_ACCIONES = r"empeza|empezar|empieza|comenzar|comienza|comenza|inicia|iniciar|iniciame|arranca|arrancar|estudiar|estudio|pone|poner|poneme|programa|cronometro"


def extraer_materia(s: str) -> str:
    # Remove command scaffolding wherever it occurs; keep the remaining course,
    # including new courses and internal prepositions (Medicina del Trabajo).
    s = re.sub(r"\b(?:sin limite|sin temporizador|voy a|vamos a|me gustaria|por favor)\b", " ", s)
    s = re.sub(r"\b(?:" + _ACCIONES + r"|quiero|quisiera|necesito|podrias|podes|puedes|pomodoro|temporizador|contador|sesion|libre|ahora|hoy)\b", " ", s)
    s = re.sub(r"[^a-z0-9 -]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    borde = r"(?:de|del|sobre|por|durante|para|en|un|una|el|la|los|las|a|y)"
    s = re.sub(r"^(?:" + borde + r"\s+)+|(?:\s+" + borde + r")+$", "", s).strip()
    if re.fullmatch(borde, s): s = ""
    return s[:18].upper() or "ESTUDIO"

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
        try:
            minutos = tiempo_minutos(s, 5)
        except ValueError:
            return "UNKNOWN|0|"
        return f"BREAK|{minutos}|" if 1 <= minutos <= 60 else "UNKNOWN|0|"
    if re.search(r"\b(?:" + _ACCIONES + r")\b", s):
        try:
            minutos, sin_duracion = extraer_duracion(s)
        except ValueError:
            return "UNKNOWN|0|"
        materia = extraer_materia(sin_duracion)
        libre = bool(re.search(r"\b(libre|sin limite|sin temporizador|cronometro)\b", s))
        temporizado = bool(re.search(r"\b(pomodoro|temporizador)\b", s.replace("sin temporizador", "")))
        if libre and (minutos is not None or temporizado):
            return "UNKNOWN|0|"
        if (libre or minutos is None and re.search(r"\b(estudiar|estudio)\b", s)) and not temporizado:
            return f"FREE|0|{materia}"
        minutos = 25 if minutos is None else minutos
        if not 1 <= minutos <= 180:
            return "UNKNOWN|0|"
        return f"START|{minutos}|{materia}"
    return "UNKNOWN|0|"
