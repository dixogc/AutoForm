"""Acta de nacimiento (formato único: copia certificada en PDF de gob.mx, impresa o escaneada).

Cómo viene el formato (comprobado con un acta real de Tamaulipas, 2023):
- Arriba van los datos de la persona registrada; después, "Datos de filiación de la persona registrada"
  con un bloque por cada padre: Nombre(s), Primer apellido, Segundo apellido, Nacionalidad, CURP.
  Las palabras "Padre"/"Madre" no están en el texto (son imagen): el 1er bloque es el padre y el 2o la madre.
- Cada valor va ARRIBA de su etiqueta (renglón de valores y debajo renglón de etiquetas). También se
  acepta etiqueta arriba / valor abajo y etiqueta y valor en el mismo renglón ("Nombre(s): LUIS").
- El lugar de nacimiento ocupa 2 renglones (municipio y entidad) y la CURP de los padres puede venir
  vacía ("-------"): por eso sexo y fecha se reconocen por su contenido y no solo por su posición.

Cuándo un campo queda "ok":
- Nombre de la persona: solo si reproduce su CURP (ver nombre_curp.py).
- Fecha de nacimiento y sexo: salen de la CURP y se comparan con lo impreso.
- Lugar de nacimiento: debe contener la entidad de la CURP.
- Nombre de cada padre: si su bloque trae CURP, debe reproducirla. Si no (lo normal), su primer apellido
  debe ser el primer (padre) o segundo (madre) apellido de la persona ya validada con la CURP, y deben
  leerse sus 3 partes (el OCR a veces pierde una columna entera). Es una comprobación más débil: no
  valida la ortografía del nombre de pila ni del segundo apellido.
- Sin CURP de la persona, todo lo leído queda en "revisar".
"""
import re
from typing import Dict, List, Optional, Tuple

from app.models import ExtractionResult, FieldInfo, OcrLine
from app.services.extractores.comun import (ENTIDADES, _Texto, _despues_de_etiqueta, _fecha_texto,
                                            _limpia_nombre, armar_resultado, buscar_curp, fecha_de_curp,
                                            info, norm)
from app.services.extractores.nombre_curp import coincide_con_curp, dividir_nombre

CAMPOS = [
    ("curp", "CURP"),
    ("nombre", "Nombre(s)"),
    ("apellido_paterno", "Primer apellido"),
    ("apellido_materno", "Segundo apellido"),
    ("fecha_nacimiento", "Fecha de nacimiento"),
    ("sexo", "Sexo"),
    ("lugar_nacimiento", "Lugar de nacimiento"),
    ("nombre_padre", "Nombre del padre"),
    ("nombre_madre", "Nombre de la madre"),
]
# Etiquetas del formato. El orden importa: "NOMBRE(S)" antes que "NOMBRE".
ETIQUETAS_ACTA = {
    "nombre": r"NOMBRE\s*\(\s*S\s*\)|NOMBRES?\b",
    "ap1": r"PRIMER\s+APELLIDO\b|APELLIDO\s+PATERNO\b",
    "ap2": r"SEGUNDO\s+APELLIDO\b|APELLIDO\s+MATERNO\b",
    "sexo": r"SEXO\b",
    "fecha": r"FECHA\s+DE\s+NACIMIENTO\b",
    "lugar": r"LUGAR\s+DE\s+NACIMIENTO\b",
    "curp": r"CLAVE\s+UNICA\s+DE\s+REGISTRO\s+DE\s+POBLACION\b|CURP\b",
    "nacionalidad": r"NACIONALIDAD\b",
    "edad": r"EDAD\b",
}
_ETIQ_RE = re.compile("|".join(rf"(?P<{k}>\b(?:{v}))" for k, v in ETIQUETAS_ACTA.items()))
_FIN_DOCUMENTO = re.compile(r"ANOTACIONES|CERTIFICACION|OBSERVACIONES")
# Otras formas de escribir la entidad en el lugar de nacimiento
ALIAS_ENTIDAD = {"DF": {"DISTRITO FEDERAL", "CDMX"}, "MC": {"MEXICO"}, "NE": {"EXTRANJERO"}}

NOTA_SIN_VALIDAR = "No coincide con la CURP. Comparar con el acta."
NOTA_SIN_CURP = "No se encontró la CURP para verificarlo. Comparar con el acta."
NOTA_CURP_DUDOSA = "La CURP no pasó la verificación. Comparar con el acta."

Valor = Tuple[str, float]   # (texto, confianza)


# --- Etiquetas y valores --------------------------------------------------------------------------

def _segmentos(texto: str) -> List[Tuple[Optional[str], str]]:
    """'NOMBRE(S): LUIS PRIMER APELLIDO: PEREZ' -> [('nombre', 'LUIS'), ('ap1', 'PEREZ')].
    El texto sin etiqueta delante queda con clave None."""
    ms = list(_ETIQ_RE.finditer(texto))
    if not ms:
        return [(None, texto.strip())]
    seg = []
    if pre := texto[:ms[0].start()].strip(" :-."):
        seg.append((None, pre))
    for a, b in zip(ms, ms[1:] + [None]):
        seg.append((a.lastgroup, texto[a.end():b.start() if b else len(texto)].strip(" :-.")))
    return seg


def _secuencias(lines: List[OcrLine]):
    """Agrupa los renglones en corridas: 'E' = renglones de solo etiquetas [(clave, índice)],
    'V' = renglones sin etiqueta [(texto, confianza)]. Un valor vacío ("-------") cuenta como valor ''.
    Lo que trae etiqueta y valor en el mismo renglón va directo a 'directos' y corta las corridas."""
    directos: Dict[str, Valor] = {}
    corridas: List[list] = []

    def agregar(tipo, item):
        if corridas and corridas[-1][0] == tipo:
            corridas[-1][1].append(item)
        else:
            corridas.append([tipo, [item]])

    for i, l in enumerate(lines):
        segs = _segmentos(norm(l.text))
        if len(segs) == 1 and segs[0][0] is None:
            v = segs[0][1]
            agregar("V", ("" if re.fullmatch(r"[-_ ]*", v) else v, l.score))
            continue
        en_linea = False
        for k, v in segs:
            if k is None:
                continue
            if v:
                directos.setdefault(k, (v, l.score))
                en_linea = True
            else:
                agregar("E", (k, i))
        if en_linea:
            corridas.append(["X", []])
    return directos, corridas


def _valor_primero(corridas) -> bool:
    """¿Los valores van antes (arriba) de sus etiquetas? Gana la orientación en la que más corridas de
    etiquetas tienen al lado una corrida de valores, sobre todo del mismo tamaño. Empate: valor primero."""
    puntos = {-1: 0, 1: 0}
    for j, (tipo, items) in enumerate(corridas):
        if tipo != "E":
            continue
        for d in (-1, 1):
            if 0 <= j + d < len(corridas) and corridas[j + d][0] == "V":
                puntos[d] += 2 if len(corridas[j + d][1]) == len(items) else 1
    return puntos[-1] >= puntos[1]


def _sexo_texto(t: str) -> Optional[str]:
    p = t.split()[0] if t.split() else ""
    return "H" if p in ("H", "HOMBRE", "MASCULINO") else "M" if p in ("M", "MUJER", "FEMENINO") else None


def _emparejar(etiquetas: List[str], valores: List[Valor], valor_primero: bool) -> Dict[str, Valor]:
    """Asigna valores a una corrida de etiquetas. Sexo y fecha se reconocen por su contenido; el lugar
    de nacimiento junta lo que sobre (municipio y entidad). El resto, en orden, con los valores más
    cercanos a las etiquetas."""
    res: Dict[str, Valor] = {}
    valores = list(valores)
    for clave, prueba in (("sexo", _sexo_texto), ("fecha", _fecha_texto)):
        if clave in etiquetas:
            v = next((v for v in valores if v[0] and prueba(v[0])), None)
            if v:
                res[clave] = v
                valores.remove(v)
    resto = [e for e in etiquetas if e not in res]
    if resto == ["lugar"]:
        llenos = [v for v in valores if v[0]]
        n = 2 if len(llenos) <= 2 else 1      # municipio + entidad solo si no hay más texto alrededor
        partes = llenos[-n:] if valor_primero else llenos[:n]
        if partes:
            res["lugar"] = (", ".join(t for t, _ in partes), min(s for _, s in partes))
        return res
    # Si faltan valores se alinean por la izquierda: lo que suele faltar es la CURP vacía, al final
    cercanos = valores[-len(resto):] if valor_primero and resto else valores[:len(resto)]
    for clave, v in zip(resto, cercanos):
        if v[0]:
            res[clave] = v
    return res


def _campos_etiquetados(lines: List[OcrLine]) -> Dict[str, Valor]:
    directos, corridas = _secuencias(lines)
    vals = dict(directos)
    vp = _valor_primero(corridas)
    for j, (tipo, items) in enumerate(corridas):
        if tipo != "E":
            continue
        k = j - 1 if vp else j + 1
        valores = corridas[k][1] if 0 <= k < len(corridas) and corridas[k][0] == "V" else []
        for clave, v in _emparejar([c for c, _ in items], valores, vp).items():
            vals.setdefault(clave, v)
    return vals


# --- Secciones del acta ---------------------------------------------------------------------------

def _bloques_filiacion(lines: List[OcrLine]) -> List[List[OcrLine]]:
    """Divide la sección de filiación en un bloque por padre: cada corrida de etiquetas que incluye
    'Nombre(s)' cierra (valor primero) o abre (etiqueta primero) un bloque."""
    _, corridas = _secuencias(lines)
    vp = _valor_primero(corridas)
    cortes = [items[-1][1] + 1 if vp else items[0][1]
              for tipo, items in corridas if tipo == "E" and any(c == "nombre" for c, _ in items)]
    if vp:
        return [lines[a:b] for a, b in zip([0] + cortes, cortes)]
    return [lines[a:b] for a, b in zip(cortes, cortes[1:] + [len(lines)])]


def _secciones(lines: List[OcrLine]):
    """(persona, padre, madre): renglones de cada bloque. Los de los padres quedan vacíos si no se hallan."""
    fin_persona, marcas = len(lines), {}
    for i, l in enumerate(lines):
        p = _limpia_nombre(norm(l.text)).split()
        if "FILIACION" in p:
            fin_persona = min(fin_persona, i)
        if p and len(p) <= 3 and p[-1] in ("PADRE", "MADRE") and p[-1] not in marcas:
            marcas[p[-1]] = i
            fin_persona = min(fin_persona, i)
    desde = max(marcas.values(), default=fin_persona)
    fin_doc = next((i for i in range(desde + 1, len(lines)) if _FIN_DOCUMENTO.search(norm(lines[i].text))),
                   len(lines))
    persona = lines[:fin_persona]
    if marcas:   # formato con las palabras "Padre" / "Madre" en el texto
        limites = sorted(marcas.values()) + [fin_doc]

        def bloque(quien):
            if quien not in marcas:
                return []
            ini = marcas[quien]
            return lines[ini + 1:next(x for x in limites if x > ini)]
        return persona, bloque("PADRE"), bloque("MADRE")
    bloques = _bloques_filiacion(lines[fin_persona + 1:fin_doc]) if fin_persona < len(lines) else []
    return persona, (bloques[0] if bloques else []), (bloques[1] if len(bloques) > 1 else [])


# --- Nombre validado con la CURP ------------------------------------------------------------------

def _valores_nombre(lines: List[OcrLine]) -> List[Valor]:
    """Textos que pueden ser parte de un nombre: sin etiqueta y sin números."""
    out = []
    for l in lines:
        for k, v in _segmentos(norm(l.text)):
            if k in (None, "nombre", "ap1", "ap2") and sum(c.isdigit() for c in v) < 3:
                if v := _limpia_nombre(v):
                    out.append((v, l.score))
    return out


def _divisiones(t: List[str], curp: str):
    """Formas de repartir 1-3 renglones consecutivos en (nombres, ap1, ap2) que reproducen la CURP.
    Con varios renglones solo se divide en sus bordes, para no pegar texto de un renglón vecino."""
    if len(t) == 1:
        if p := dividir_nombre(t[0], curp):
            yield p
    elif len(t) == 2:                       # NOMBRE(S) / AP1 [AP2]
        a, pb = t[0], t[1].split()
        for k in range(1, len(pb) + 1):
            partes = (a, " ".join(pb[:k]), " ".join(pb[k:]) or None)
            if coincide_con_curp(*partes, curp):
                yield partes
    else:                                   # orden del acta (NOMBRE AP1 AP2) o el de la INE (AP1 AP2 NOMBRE)
        a, b, c = t
        for partes in ((a, b, c), (c, a, b)):
            if coincide_con_curp(*partes, curp):
                yield partes


def _nombre_validado(valores: List[Valor], curp: str):
    """((nombres, ap1, ap2), confianza) del primer grupo de renglones que reproduce la CURP, o None."""
    for i in range(len(valores)):
        for n in (1, 2, 3):
            ventana = valores[i:i + n]
            if len(ventana) < n:
                break
            for partes in _divisiones([v for v, _ in ventana], curp):
                return partes, min(s for _, s in ventana)
    return None


def _nombre_de_bloque(lines: List[OcrLine], curp: Optional[str], curp_ok: bool):
    """(nombres, ap1, ap2, confianza, validado, nota) de un bloque (persona, padre o madre)."""
    if curp and (validado := _nombre_validado(_valores_nombre(lines), curp)):
        (n, a1, a2), sc = validado
        return n, a1, a2, sc, curp_ok, None if curp_ok else NOTA_CURP_DUDOSA
    # Plan B: lo que esté junto a las etiquetas, sin validar
    etq = _campos_etiquetados(lines)
    partes = [etq.get(k) for k in ("nombre", "ap1", "ap2")]
    textos = [_limpia_nombre(p[0]) or None if p else None for p in partes]
    scores = [p[1] for p in partes if p]
    return (*textos, min(scores) if scores else None, False, NOTA_SIN_CURP if not curp else NOTA_SIN_VALIDAR)


def _completo(*partes) -> Optional[str]:
    return " ".join(p for p in partes if p) or None


def _lugar_coincide(lugar: str, entidad: str) -> bool:
    nombres = {ENTIDADES.get(entidad, "")} | ALIAS_ENTIDAD.get(entidad, set())
    return any(n and n in lugar for n in nombres)


def extraer(lines: List[OcrLine], requested_fields: List[str], engine: str = "") -> ExtractionResult:
    persona, padre, madre = _secciones(lines)
    warnings: List[str] = []

    # --- Persona registrada
    curp, curp_sc, curp_ok, curp_nota = buscar_curp(_Texto(persona))
    nombres, ap1, ap2, nom_sc, nom_ok, nom_nota = _nombre_de_bloque(persona, curp, curp_ok)
    etq = _campos_etiquetados(persona)

    def f_padre(bloque, apellido_hijo, cual):
        """Con CURP en el bloque, el nombre debe reproducirla; sin ella, su primer apellido debe ser el
        apellido correspondiente de la persona (ya validada con su propia CURP)."""
        def f():
            if not bloque:
                return FieldInfo()
            pc, _, pc_ok, _ = buscar_curp(_Texto(bloque))
            n, a1, a2, sc, ok, nota = _nombre_de_bloque(bloque, pc, pc_ok)
            if not pc and a1:
                ok = bool(nom_ok and apellido_hijo and a1 == apellido_hijo)
                nota = None if ok else f"No se pudo verificar con el {cual} apellido de la persona registrada. Comparar con el acta."
                if ok and not (n and a2):   # sin CURP no hay cómo saber si falta una parte: que lo vea el usuario
                    ok, nota = False, "Falta el nombre o el segundo apellido. Comparar con el acta."
            return info(_completo(n, a1, a2), sc, ok, nota)
        return f

    def f_fecha():
        impresa = etq.get("fecha")
        d = _fecha_texto(impresa[0]) if impresa else None
        fc = fecha_de_curp(curp)
        if fc:
            fi = info(fc.strftime("%d/%m/%Y"), curp_sc, curp_ok, curp_nota)
            if d and d != fc:
                fi.status, fi.note = "revisar", f"El acta dice {d.strftime('%d/%m/%Y')} y la CURP no coincide."
            return fi
        return info(d.strftime("%d/%m/%Y"), impresa[1], False, NOTA_SIN_CURP) if d else FieldInfo()

    def f_sexo():
        impreso = etq.get("sexo")
        s = _sexo_texto(impreso[0]) if impreso else None
        if curp:
            fi = info(curp[10], curp_sc, curp_ok, curp_nota)
            if s and s != curp[10]:
                fi.status, fi.note = "revisar", f"El acta dice {s} y la CURP {curp[10]}."
            return fi
        return info(s, impreso[1], False, NOTA_SIN_CURP) if s else FieldInfo()

    def f_lugar():
        impreso = etq.get("lugar")
        if impreso:
            lugar = re.sub(r"\s+", " ", impreso[0]).strip(" ,")
            if not curp:
                return info(lugar, impreso[1], False, NOTA_SIN_CURP)
            ok = _lugar_coincide(lugar, curp[11:13])
            nota = None if ok else f"No coincide con la entidad de la CURP ({ENTIDADES.get(curp[11:13])})."
            if ok and "," not in lugar:     # el acta trae municipio y entidad; si solo hay uno, falta algo
                ok, nota = False, "Solo se leyó una parte (falta el municipio o la entidad). Comparar con el acta."
            return info(lugar, impreso[1], ok and curp_ok, nota)
        if curp and curp[11:13] in ENTIDADES:
            return info(ENTIDADES[curp[11:13]], curp_sc, curp_ok, "Solo la entidad, tomada de la CURP.")
        return FieldInfo()

    calculados = {
        "curp": lambda: info(curp, curp_sc, curp_ok, curp_nota),
        "nombre": lambda: info(nombres, nom_sc, nom_ok, nom_nota),
        "apellido_paterno": lambda: info(ap1, nom_sc, nom_ok, nom_nota),
        "apellido_materno": lambda: info(ap2, nom_sc, nom_ok, nom_nota),
        "nombre_completo": lambda: info(_completo(nombres, ap1, ap2), nom_sc, nom_ok, nom_nota),
        "fecha_nacimiento": f_fecha,
        "sexo": f_sexo,
        "lugar_nacimiento": f_lugar,
        "nombre_padre": f_padre(padre, ap1, "primer"),
        "nombre_madre": f_padre(madre, ap2, "segundo"),
    }

    det: Dict[str, FieldInfo] = {}
    for campo in requested_fields:
        k = campo.lower().strip()
        if k in calculados:
            det[campo] = calculados[k]()
        else:  # campo genérico: etiqueta + valor en el mismo renglón o el siguiente
            v, s = _despues_de_etiqueta(lines, re.escape(norm(campo)))
            det[campo] = info(v, s)

    if not curp:
        warnings.append("No se encontró la CURP de la persona registrada.")
    return armar_resultado(det, warnings, lines, engine)
