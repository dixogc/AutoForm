"""Validación del nombre con la propia CURP.

La CURP codifica el nombre (reglas de RENAPO):
  posición 1  inicial del primer apellido      posición 14  1a consonante interna del primer apellido
  posición 2  1a vocal interna del 1er apellido posición 15  1a consonante interna del segundo apellido
  posición 3  inicial del segundo apellido      posición 16  1a consonante interna del nombre
  posición 4  inicial del nombre
Ej.: DIANA XOCHITL HERNANDEZ GARCIA -> HEGD + RRN  (HEGD050304MTSRRNA0).

Con eso se puede (1) comprobar que nombre y apellidos leídos son los de la CURP y (2) dividir un
renglón con el nombre completo en nombre(s) / primer apellido / segundo apellido.
"""
from itertools import combinations

from app.services.extractores.comun import norm

VOCALES = set("AEIOU")
# Partículas que no cuentan para la CURP ("DE LA CRUZ" -> CRUZ, "MARIA DEL CARMEN" -> CARMEN)
PARTICULAS = {"DA", "DAS", "DE", "DEL", "DER", "DI", "DIE", "DD", "EL", "LA", "LAS", "LE", "LES", "LOS",
              "MAC", "MC", "VAN", "VON", "Y"}
# En nombres compuestos que empiezan así, la CURP usa el segundo nombre ("JOSE LUIS" -> LUIS)
NOMBRES_COMUNES = {"JOSE", "J", "MARIA", "MA", "M"}
MAX_PALABRAS = 8


def _palabras(texto: str) -> list[str]:
    return [p for p in norm(texto).replace(".", " ").split() if p.isalpha()]


def _palabra_clave(palabras: list[str], es_nombre: bool = False) -> str | None:
    """La palabra que usa la CURP: sin partículas y, en nombres compuestos, sin JOSÉ/MARÍA."""
    utiles = [p for p in palabras if p not in PARTICULAS] or palabras
    if es_nombre and len(utiles) > 1 and utiles[0] in NOMBRES_COMUNES:
        utiles = utiles[1:]
    return utiles[0] if utiles else None


def _inicial(p: str | None) -> str:
    return "X" if not p or p[0] == "Ñ" else p[0]


def _vocal_interna(p: str | None) -> str:
    return next((c for c in (p or "")[1:] if c in VOCALES), "X")


def _consonante_interna(p: str | None) -> str:
    c = next((c for c in (p or "")[1:] if c not in VOCALES), "X")
    return "X" if c == "Ñ" else c


def codigo_nombre(nombres: str, ap1: str, ap2: str | None) -> tuple[str, str]:
    """(posiciones 1-4, posiciones 14-16) de la CURP que corresponden a este nombre."""
    n = _palabra_clave(_palabras(nombres), es_nombre=True)
    a1 = _palabra_clave(_palabras(ap1))
    a2 = _palabra_clave(_palabras(ap2 or ""))
    return (_inicial(a1) + _vocal_interna(a1) + _inicial(a2) + _inicial(n),
            _consonante_interna(a1) + _consonante_interna(a2) + _consonante_interna(n))


def coincide_con_curp(nombres: str | None, ap1: str | None, ap2: str | None, curp: str) -> bool:
    if not nombres or not ap1 or not curp or len(curp) < 16:
        return False
    letras, consonantes = codigo_nombre(nombres, ap1, ap2)
    # Si las 4 letras formaban una palabra altisonante, RENAPO cambia la 2a por X
    pos2 = letras[1] == curp[1] or curp[1] == "X"
    return letras[0] == curp[0] and pos2 and letras[2:4] == curp[2:4] and consonantes == curp[13:16]


def dividir_nombre(texto: str, curp: str) -> tuple[str, str, str | None] | None:
    """Divide 'NOMBRE(S) PRIMER-APELLIDO SEGUNDO-APELLIDO' de forma que reproduzca la CURP.
    Devuelve (nombres, primer_apellido, segundo_apellido) o None si ninguna división coincide."""
    p = _palabras(texto)
    if not 2 <= len(p) <= MAX_PALABRAS:
        return None
    candidatos = []
    for i, j in combinations(range(1, len(p) + 1), 2):          # nombres = p[:i], ap1 = p[i:j], ap2 = p[j:]
        if p[i - 1] in PARTICULAS or p[j - 1] in PARTICULAS:     # "DE", "LA"… van con la palabra que sigue
            continue
        nombres, ap1, ap2 = " ".join(p[:i]), " ".join(p[i:j]), " ".join(p[j:]) or None
        if coincide_con_curp(nombres, ap1, ap2, curp):
            candidatos.append((nombres, ap1, ap2))
    # Si hay varias, la más común: apellidos con menos palabras y con segundo apellido
    candidatos.sort(key=lambda c: (len(c[1].split()) + len((c[2] or "").split()), c[2] is None))
    return candidatos[0] if candidatos else None
