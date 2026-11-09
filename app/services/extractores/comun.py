"""Utilidades comunes a todos los extractores de documentos.

- CURP y clave de elector se buscan con corrección por posición (un O/0 o S/5 mal leído no las pierde)
  y se valida el dígito verificador de la CURP.
- La confianza de cada campo es la confianza real del OCR en los renglones de donde salió.
"""
import difflib
import re
import unicodedata
from datetime import date
from typing import Dict, List, Optional

from app.models import ExtractionResult, FieldInfo, OcrLine

ESTADOS = ("AS BC BS CC CL CM CS CH DF DG GT GR HG JC MC MN MS NT NL OC PL QT QR "
           "SP SL SR TC TS TL VZ YN ZS NE").split()
ENTIDADES = {
    "AS": "AGUASCALIENTES", "BC": "BAJA CALIFORNIA", "BS": "BAJA CALIFORNIA SUR", "CC": "CAMPECHE",
    "CL": "COAHUILA", "CM": "COLIMA", "CS": "CHIAPAS", "CH": "CHIHUAHUA", "DF": "CIUDAD DE MEXICO",
    "DG": "DURANGO", "GT": "GUANAJUATO", "GR": "GUERRERO", "HG": "HIDALGO", "JC": "JALISCO",
    "MC": "ESTADO DE MEXICO", "MN": "MICHOACAN", "MS": "MORELOS", "NT": "NAYARIT", "NL": "NUEVO LEON",
    "OC": "OAXACA", "PL": "PUEBLA", "QT": "QUERETARO", "QR": "QUINTANA ROO", "SP": "SAN LUIS POTOSI",
    "SL": "SINALOA", "SR": "SONORA", "TC": "TABASCO", "TS": "TAMAULIPAS", "TL": "TLAXCALA",
    "VZ": "VERACRUZ", "YN": "YUCATAN", "ZS": "ZACATECAS", "NE": "NACIDO EN EL EXTRANJERO",
}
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


def buscar_curp(t: _Texto):
    """(curp, confianza, valida, nota)."""
    curp, sc, ok = _buscar(t, _corr_curp, CURP_RE, curp_valida)
    nota = None if ok else "El dígito verificador no coincide: algún carácter está mal leído."
    if curp and ok and int(curp[4:6]) <= date.today().year % 100 and curp[16] in "0O":
        ok, nota = False, "Posición 17 ambigua (O/0): el dígito verificador no puede distinguirlas."
    return curp, sc, ok, nota


def fecha_de_curp(curp: Optional[str]) -> Optional[date]:
    if not curp:
        return None
    yy = int(curp[4:6]); siglo = 1900 if curp[16].isdigit() else 2000
    try:
        return date(siglo + yy, int(curp[6:8]), int(curp[8:10]))
    except ValueError:
        return None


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


def info(v, sc, ok=True, nota=None) -> FieldInfo:
    """'ok' solo si pasó la validación Y el OCR está seguro; si no, 'revisar'."""
    if v is None:
        return FieldInfo()
    bueno = ok and sc is not None and sc >= UMBRAL_OK
    return FieldInfo(value=v, confidence=round(sc, 3) if sc is not None else None,
                     status="ok" if bueno else "revisar", note=nota)


def armar_resultado(det: Dict[str, FieldInfo], warnings: List[str], lines: List[OcrLine], engine: str) -> ExtractionResult:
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
