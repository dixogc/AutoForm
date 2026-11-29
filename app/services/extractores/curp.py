"""Constancia de la CURP (PDF de gob.mx, impresa o escaneada).

- El nombre completo va en UN renglón: NOMBRE(S) PRIMER-APELLIDO SEGUNDO-APELLIDO. Se busca el renglón
  que, dividido en esas tres partes, reproduce la propia CURP (ver nombre_curp.py). No depende del orden
  de los renglones ni de la basura que el OCR lee en logos y sellos.
- Si ningún renglón coincide, se toma el primero con pinta de nombre después de la etiqueta "Nombre"
  (saltando texto fijo del formato) y queda en "revisar": nunca se marca como correcto sin validar.
- Fecha de nacimiento, sexo y entidad de nacimiento salen de la propia CURP.
"""
import difflib
import re
from typing import Dict, List

from app.models import ExtractionResult, FieldInfo, OcrLine
from app.services.extractores.comun import (ENTIDADES, _Texto, _despues_de_etiqueta, _es_etiqueta,
                                            _limpia_nombre, armar_resultado, buscar_curp, fecha_de_curp,
                                            info, norm)
from app.services.extractores.nombre_curp import dividir_nombre

CAMPOS = [
    ("curp", "CURP"),
    ("nombre", "Nombre(s)"),
    ("apellido_paterno", "Primer apellido"),
    ("apellido_materno", "Segundo apellido"),
    ("fecha_nacimiento", "Fecha de nacimiento"),
    ("sexo", "Sexo"),
    ("entidad_nacimiento", "Entidad de nacimiento"),
]
# Texto impreso en el formato de la constancia: nunca es un nombre
TEXTO_FIJO = ["CLAVE", "NOMBRE", "ENTIDAD DE REGISTRO", "FECHA DE INSCRIPCION", "FOLIO", "CURP CERTIFICADA",
              "ESTADOS UNIDOS MEXICANOS", "SEGOB", "CONSTANCIA DE LA CLAVE UNICA", "DIRECCION GENERAL DEL",
              "DE REGISTRO DE POBLACION", "REGISTRO NACIONAL DE POBLACION", "E IDENTIDAD", "SOY MEXICO",
              "PRESENTE", "TRAMITE GRATUITO", "SECRETARIO DE GOBERNACION", "SECRETARIA DE GOBERNACION"]
NOTA_SIN_VALIDAR = "No coincide con la CURP: compáralo con el documento."
NOTA_CURP_DUDOSA = "Coincide con la CURP, pero la CURP tiene un carácter mal leído: compáralo con el documento."
NOTA_SIN_CURP ="No se encontró la CURP para comprobarlo: compáralo con el documento."


def _sin_etiqueta(txt: str) -> str:
    """'NOMBRE DIANA ...' -> 'DIANA ...' (cuando etiqueta y valor salen en el mismo renglón)."""
    return re.sub(r"^NOMBRES?\b\s*(\(S\))?\s*[:\-]?\s*", "", txt)


def _es_texto_fijo(txt: str) -> bool:
    return any(difflib.SequenceMatcher(None, txt, f).ratio() >= 0.8 for f in TEXTO_FIJO)


def _parece_nombre(txt: str) -> bool:
    palabras = txt.split()
    return 2 <= len(palabras) <= 7 and all(len(p) >= 2 for p in palabras) and not _es_texto_fijo(txt)


def _nombre_validado(lines: List[OcrLine], curp: str):
    """Primer renglón cuya división reproduce la CURP: ((nombres, ap1, ap2), confianza) o None."""
    for l in lines:
        partes = dividir_nombre(_sin_etiqueta(_limpia_nombre(norm(l.text))), curp)
        if partes:
            return partes, l.score
    return None


def _nombre_tras_etiqueta(lines: List[OcrLine]):
    """Plan B: primer renglón con pinta de nombre después de 'Nombre', dividido como en la CURP
    (las dos últimas palabras son los apellidos)."""
    textos = [_limpia_nombre(norm(l.text)) for l in lines]
    for i, x in enumerate(textos):
        if x and _es_etiqueta(x, "NOMBRE") and len(x.split()) <= 2:
            for j in range(i + 1, min(i + 7, len(lines))):
                if _parece_nombre(textos[j]):
                    p = textos[j].split()
                    partes = (" ".join(p[:-2]), p[-2], p[-1]) if len(p) >= 3 else (p[0], p[1], None)
                    return partes, lines[j].score
            break
    return None


def extraer(lines: List[OcrLine], requested_fields: List[str], engine: str = "") -> ExtractionResult:
    curp, curp_sc, curp_ok, curp_nota = buscar_curp(_Texto(lines))
    warnings: List[str] = []

    # --- Nombre y apellidos
    validado = _nombre_validado(lines, curp) if curp else None
    encontrado = validado or _nombre_tras_etiqueta(lines)
    (nombres, ap1, ap2), nom_sc = encontrado if encontrado else ((None, None, None), None)
    nom_ok = bool(validado) and curp_ok
    nom_nota = None if nom_ok else (NOTA_SIN_CURP if not curp else NOTA_CURP_DUDOSA if validado else NOTA_SIN_VALIDAR)

    # --- Datos que vienen dentro de la CURP
    fecha = fecha_de_curp(curp)
    calculados = {
        "curp": lambda: info(curp, curp_sc, curp_ok, curp_nota),
        "nombre": lambda: info(nombres, nom_sc, nom_ok, nom_nota),
        "apellido_paterno": lambda: info(ap1, nom_sc, nom_ok, nom_nota),
        "apellido_materno": lambda: info(ap2, nom_sc, nom_ok, nom_nota),
        "nombre_completo": lambda: info(" ".join(x for x in (nombres, ap1, ap2) if x) or None, nom_sc, nom_ok, nom_nota),
        "fecha_nacimiento": lambda: info(fecha.strftime("%d/%m/%Y") if fecha else None, curp_sc, curp_ok, curp_nota),
        "sexo": lambda: info(curp[10] if curp else None, curp_sc, curp_ok, curp_nota),
        "entidad_nacimiento": lambda: info(ENTIDADES.get(curp[11:13]) if curp else None, curp_sc, curp_ok, curp_nota),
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
        warnings.append("No se encontró una CURP con formato válido en el documento.")
    return armar_resultado(det, warnings, lines, engine)
