"""Extracción de campos de documentos mexicanos (INE, CURP) a partir de líneas de OCR.

Por qué la versión anterior daba poca fidelidad:
- Pegaba todo el texto en una sola línea, y la regex del nombre se "comía" los renglones
  siguientes (DOMICILIO, CALLE...).
- En la INE la etiqueta NOMBRE va en un renglón y los valores en los 3 renglones de abajo;
  las regex esperaban etiqueta y valor en el mismo renglón.
- CURP y clave de elector se buscaban con regex exactas: un solo O/0 o S/5 mal leído y no se
  encontraban. Ahora se corrige por posición y se valida el dígito verificador.
- "confianza" era campos_encontrados / campos_pedidos, no la confianza real del OCR.
"""
import difflib
import re
import unicodedata
from datetime import date
from typing import Dict, List, Optional

from pydantic import BaseModel

from ocr_engine import OcrLine

ESTADOS = ("AS BC BS CC CL CM CS CH DF DG GT GR HG JC MC MN MS NT NL OC PL QT QR "
           "SP SL SR TC TS TL VZ YN ZS NE").split()
CURP_RE = re.compile(
    r"[A-Z][AEIOUX][A-Z]{2}\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[HMX]"
    r"(?:%s)[B-DF-HJ-NP-TV-Z]{3}[A-Z\d]\d" % "|".join(ESTADOS))
CLAVE_RE = re.compile(r"[A-Z]{6}\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?:0[1-9]|[12]\d|3[0-3])[HM]\d{3}")

_ALFABETO = "0123456789ABCDEFGHIJKLMNÑOPQRSTUVWXYZ"
_A_DIGITO = str.maketrans("OQDIZSBGL", "000125861")   # lo que el OCR confunde con dígitos
_A_LETRA = str.maketrans("012586", "OIZSBG")
ETIQUETAS = {"NOMBRE", "DOMICILIO", "FECHA", "CLAVE", "CURP", "SEXO", "ANO", "REGISTRO", "SECCION",
             "VIGENCIA", "EMISION", "ESTADO", "MUNICIPIO", "LOCALIDAD", "INSTITUTO", "NACIONAL",
             "ELECTORAL", "CREDENCIAL", "VOTAR", "MEXICO", "EDAD", "FOLIO", "NACIMIENTO", "APELLIDO",
             "PATERNO", "MATERNO", "CALLE", "COL", "CP"}
UMBRAL_OK = 0.80


class FieldInfo(BaseModel):
    value: Optional[str] = None
    confidence: Optional[float] = None
    status: str = "no_detectado"      # ok | revisar | no_detectado
    note: Optional[str] = None


class ExtractionResult(BaseModel):
    fields: Dict[str, Optional[str]]
    details: Dict[str, FieldInfo]
    confidence: float
    requires_review: bool
    warnings: List[str]
    raw_text: str
    engine: str = ""


# ------------------------------------------------------------------ utilidades
def norm(s: str) -> str:
    """Mayúsculas y sin acentos (conserva la Ñ)."""
    s = unicodedata.normalize("NFD", s.upper().replace("Ñ", "§"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("§", "Ñ").strip()


def digito_verificador_curp(c17: str) -> int:
    return (10 - sum(_ALFABETO.index(c) * (18 - i) for i, c in enumerate(c17)) % 10) % 10


def curp_valida(c: str) -> bool:
    return bool(CURP_RE.fullmatch(c)) and digito_verificador_curp(c[:17]) == int(c[17])


def _corregir(w: str, letras: set, digitos: set) -> str:
    return "".join(ch.translate(_A_LETRA) if i in letras else ch.translate(_A_DIGITO) if i in digitos else ch
                   for i, ch in enumerate(w))


def _corr_curp(w):
    w = _corregir(w, set(range(0, 4)) | {10} | set(range(11, 16)), set(range(4, 10)) | {17})
    # Posición 17: dígito si nació antes de 2000, letra si después. Si el año (2 dígitos) es > al año
    # actual, solo pudo nacer en 19xx -> debe ser dígito (O->0, S->5...).
    if w[4:6].isdigit() and int(w[4:6]) > date.today().year % 100:
        w = w[:16] + w[16].translate(_A_DIGITO) + w[17:]
    return w


def _corr_clave(w):
    return _corregir(w, set(range(0, 6)) | {14}, set(range(6, 14)) | {15, 16, 17})


class _Texto:
    """Texto compacto (sin espacios) con el índice de línea de cada carácter, para saber su confianza."""

    def __init__(self, lines: List[OcrLine]):
        self.chars, self.idx = [], []
        for n, l in enumerate(lines):
            for ch in norm(l.text):
                if ch.isalnum():
                    self.chars.append(ch)
                    self.idx.append(n)
        self.s = "".join(self.chars)
        self.lines = lines

    def score(self, i: int, n: int) -> float:
        return min(self.lines[k].score for k in set(self.idx[i:i + n]))


def _buscar(t: _Texto, corregir, regex, validar=None):
    """Mejor ventana de 18 caracteres: prefiere las que pasan 'validar'."""
    mejor = None
    for i in range(len(t.s) - 17):
        cand = corregir(t.s[i:i + 18])
        if regex.fullmatch(cand):
            ok = validar(cand) if validar else True
            if ok:
                return cand, t.score(i, 18), True
            mejor = mejor or (cand, t.score(i, 18), False)
    return mejor if mejor else (None, None, False)


def _fecha_texto(s: str) -> Optional[date]:
    m = re.search(r"(\d{2})\s*[/\-. ]\s*(\d{2})\s*[/\-. ]\s*(\d{4})", s)
    if m:
        try:
            return date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            return None
    return None


def _es_etiqueta(txt: str, etiqueta: str) -> bool:
    """Primera palabra del renglón parecida a la etiqueta (tolera 1-2 letras mal leídas)."""
    p = txt.split()[0] if txt.split() else ""
    return difflib.SequenceMatcher(None, p, etiqueta).ratio() >= 0.75


def _limpia_nombre(txt: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-ZÑ ]", " ", txt)).strip()


def _es_nombre(txt: str) -> bool:
    if not re.fullmatch(r"[A-ZÑ]{2,}(?: [A-ZÑ]{1,}){0,4}", txt):
        return False
    return txt.split()[0] not in ETIQUETAS


def _despues_de_etiqueta(lines, patron):
    """Valor que va en el mismo renglón de la etiqueta o en el siguiente."""
    for i, l in enumerate(lines):
        m = re.match(rf"^(?:{patron})\s*[:\-]?\s*(.*)$", norm(l.text))
        if m:
            if m[1].strip():
                return m[1].strip(), l.score
            if i + 1 < len(lines):
                return norm(lines[i + 1].text), min(l.score, lines[i + 1].score)
    return None, None


# ------------------------------------------------------------------ principal
def extract_structured(lines: List[OcrLine], requested_fields: List[str], engine: str = "") -> ExtractionResult:
    t = _Texto(lines)
    det: Dict[str, FieldInfo] = {}
    warnings: List[str] = []

    # --- CURP
    curp, curp_sc, curp_ok = _buscar(t, _corr_curp, CURP_RE, curp_valida)
    curp_nota = None if curp_ok else "El dígito verificador no coincide: algún carácter está mal leído."
    if curp and curp_ok and int(curp[4:6]) <= date.today().year % 100 and curp[16] in "0O":
        curp_ok, curp_nota = False, "Posición 17 ambigua (O/0): el dígito verificador no puede distinguirlas."
    # --- Clave de elector
    clave, clave_sc, _ = _buscar(t, _corr_clave, CLAVE_RE)
    # --- Bloque de nombre (INE)
    ap_pat = ap_mat = nombres = None
    nom_sc = None
    nom_nota = None
    nl = [norm(l.text) for l in lines]
    for i, x in enumerate(nl):
        if _es_etiqueta(_limpia_nombre(x), "NOMBRE") and len(_limpia_nombre(x).split()) <= 2:
            bloque = []
            for j in range(i + 1, min(i + 5, len(nl))):
                nl[j] = _limpia_nombre(nl[j])
                if _es_nombre(nl[j]):
                    bloque.append(j)
                else:
                    break
                if len(bloque) == 3:
                    break
            if bloque:
                vals = [nl[j] for j in bloque]
                nom_sc = min(lines[j].score for j in bloque)
                if len(vals) == 3:
                    ap_pat, ap_mat, nombres = vals
                elif len(vals) == 2:
                    ap_pat, nombres = vals
                    nom_nota = "Solo se leyeron 2 renglones: puede ser un único apellido o falta uno."
                else:
                    nombres, nom_nota = vals[0], "Solo se leyó 1 renglón; revisar apellidos."
            break
    if not nombres:   # formato con etiquetas explícitas ("APELLIDO PATERNO: ...")
        ap_pat, s1 = _despues_de_etiqueta(lines, r"APELLIDO\s*PATERNO|PRIMER\s*APELLIDO")
        ap_mat, s2 = _despues_de_etiqueta(lines, r"APELLIDO\s*MATERNO|SEGUNDO\s*APELLIDO")
        nombres, s3 = _despues_de_etiqueta(lines, r"NOMBRE\(S\)|NOMBRES?")
        sc = [s for s in (s1, s2, s3) if s is not None]
        nom_sc = min(sc) if sc else None

    # --- Fecha de nacimiento
    fecha_lbl, fecha_sc = None, None
    for i, x in enumerate(nl):
        if "NACIMIENTO" in x:
            for j in (i, i + 1):
                if j < len(nl) and (d := _fecha_texto(nl[j])):
                    fecha_lbl, fecha_sc = d, lines[j].score
                    break
            if fecha_lbl:
                break
    fecha_curp = None
    if curp:
        yy = int(curp[4:6]); siglo = 1900 if curp[16].isdigit() else 2000
        try:
            fecha_curp = date(siglo + yy, int(curp[6:8]), int(curp[8:10]))
        except ValueError:
            pass

    def info(v, sc, ok=True, nota=None):
        if v is None:
            return FieldInfo()
        bueno = ok and sc is not None and sc >= UMBRAL_OK
        return FieldInfo(value=v, confidence=round(sc, 3) if sc is not None else None,
                         status="ok" if bueno else "revisar", note=nota)

    # --- Armado por campo
    calculados = {
        "curp": lambda: info(curp, curp_sc, curp_ok, curp_nota),
        "clave_elector": lambda: info(clave, clave_sc),
        "nombre": lambda: info(nombres, nom_sc, nota=nom_nota),
        "apellido_paterno": lambda: info(ap_pat, nom_sc),
        "apellido_materno": lambda: info(ap_mat, nom_sc),
        "nombre_completo": lambda: info(" ".join(x for x in (nombres, ap_pat, ap_mat) if x) or None, nom_sc),
        "sexo": lambda: info(curp[10] if curp else (clave[14] if clave else None), curp_sc if curp else clave_sc, curp_ok or not curp),
    }

    def f_fecha():
        if fecha_lbl:
            fi = info(fecha_lbl.strftime("%d/%m/%Y"), fecha_sc)
            if fecha_curp and fecha_curp != fecha_lbl:
                fi.status, fi.note = "revisar", f"No coincide con la CURP ({fecha_curp.strftime('%d/%m/%Y')})."
            return fi
        if fecha_curp:
            return info(fecha_curp.strftime("%d/%m/%Y"), curp_sc, curp_ok, "Derivada de la CURP.")
        return FieldInfo()
    calculados["fecha_nacimiento"] = f_fecha

    for campo in requested_fields:
        k = campo.lower().strip()
        if k in calculados:
            det[campo] = calculados[k]()
        else:  # campo genérico: etiqueta + valor en el mismo renglón o el siguiente
            v, s = _despues_de_etiqueta(lines, re.escape(norm(campo)))
            det[campo] = info(v, s)

    # --- Cruces entre campos (la mejor defensa contra errores silenciosos)
    if curp and clave:
        if clave[6:12] != curp[4:10]:
            warnings.append("La fecha de la clave de elector no coincide con la de la CURP.")
        if curp[10] in "HM" and clave[14] != curp[10]:
            warnings.append("El sexo de la clave de elector no coincide con el de la CURP.")
        if warnings:
            for k in ("curp", "clave_elector"):
                if k in det and det[k].value:
                    det[k].status = "revisar"
    if "curp" in det and not det["curp"].value:
        warnings.append("No se encontró una CURP con formato válido en la imagen.")

    confs = [(d.confidence or 0.0) if d.value else 0.0 for d in det.values()]
    return ExtractionResult(
        fields={k: d.value for k, d in det.items()},
        details=det,
        confidence=round(sum(confs) / len(confs), 3) if confs else 0.0,
        requires_review=any(d.status != "ok" for d in det.values()) or bool(warnings),
        warnings=warnings,
        raw_text="\n".join(l.text for l in lines)[:2500],
        engine=engine,
    )
