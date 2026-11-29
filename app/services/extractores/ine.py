"""INE (credencial para votar).

En la INE la etiqueta NOMBRE va en un renglón y los valores en los 3 renglones de abajo
(primer apellido, segundo apellido, nombre(s)). Nombre y apellidos se comprueban contra la CURP
de la misma credencial: si no la reproducen, quedan en "revisar" aunque el OCR esté seguro.
"""
import re
from itertools import permutations
from typing import Dict, List

from app.models import ExtractionResult, FieldInfo, OcrLine
from app.services.extractores.comun import (CLAVE_RE, _Texto, _buscar, _corr_clave, _despues_de_etiqueta,
                                            _es_etiqueta, _es_nombre, _fecha_texto, _limpia_nombre,
                                            armar_resultado, buscar_curp, fecha_de_curp, info, norm)
from app.services.extractores.nombre_curp import NOMBRES_COMUNES, coincide_con_curp

NOTA_NOMBRE_CURP = "El nombre no coincide con la CURP. Comparar con el documento."
NOTA_NOMBRE_CURP_DUDOSA = "Coincide con la CURP, pero la CURP tiene un carácter mal leído. Comparar con el documento."
NOTA_NOMBRE_SIN_CURP = "No se encontró la CURP para verificarlo. Comparar con el documento."
MAX_CANDIDATOS = 25   # renglones con pinta de nombre que se combinan (25^3 = ~15 mil pruebas, instantáneo)


def _letras_clave(ap_pat, ap_mat, nombres) -> str | None:
    """Las 6 letras de la clave de elector: de cada parte (paterno, materno, nombre), la inicial y la
    primera consonante interna (HERNANDEZ GARCIA DIANA -> HR GR DN; comprobado con una credencial real).
    En nombres compuestos se usa el 1er nombre (DIANA XOCHITL -> DN). Con apellidos de varias palabras
    (DE LA CRUZ) o nombres que empiezan con JOSE/MARIA no se conoce la regla exacta: no se comprueba."""
    partes = [norm(p or "").split() for p in (ap_pat, ap_mat, nombres)]
    if any(len(p) != 1 for p in partes[:2]) or not partes[2] or partes[2][0] in NOMBRES_COMUNES:
        return None
    letras = ""
    for p in (partes[0][0], partes[1][0], partes[2][0]):
        consonante = next((c for c in p[1:] if c not in "AEIOU"), None)
        if consonante is None:   # NOE -> "NO" en una credencial real: regla no confirmada, no se comprueba
            return None
        letras += p[0] + consonante
    return letras


def _nombre_por_curp(lines: List[OcrLine], curp: str):
    """((paterno, materno, nombres), confianza) de los 3 renglones que reproducen la CURP, sin importar
    su orden (foto girada o inclinada). La CURP fija 7 letras del nombre: una coincidencia al azar es
    prácticamente imposible. Si no hay segundo apellido, se prueba con 2 renglones."""
    cand, vistos = [], set()
    for l in lines:
        t = _limpia_nombre(norm(l.text))
        if _es_nombre(t) and t not in vistos:
            vistos.add(t)
            cand.append((t, l.score))
    cand = cand[:MAX_CANDIDATOS]
    for a, b, c in permutations(range(len(cand)), 3):
        if coincide_con_curp(cand[c][0], cand[a][0], cand[b][0], curp):
            return (cand[a][0], cand[b][0], cand[c][0]), min(cand[i][1] for i in (a, b, c))
    for a, c in permutations(range(len(cand)), 2):
        if coincide_con_curp(cand[c][0], cand[a][0], None, curp):
            return (cand[a][0], None, cand[c][0]), min(cand[a][1], cand[c][1])
    return None


def extraer(lines: List[OcrLine], requested_fields: List[str], engine: str = "") -> ExtractionResult:
    t = _Texto(lines)
    det: Dict[str, FieldInfo] = {}
    warnings: List[str] = []

    # --- CURP
    curp, curp_sc, curp_ok, curp_nota = buscar_curp(t)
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
                    nom_nota = "Solo se leyeron dos renglones: puede tratarse de un solo apellido o faltar uno."
                else:
                    nombres, nom_nota = vals[0], "Solo se leyó un renglón. Revisar los apellidos."
            break
    if not nombres:   # formato con etiquetas explícitas ("APELLIDO PATERNO: ...")
        ap_pat, s1 = _despues_de_etiqueta(lines, r"APELLIDO\s*PATERNO|PRIMER\s*APELLIDO")
        ap_mat, s2 = _despues_de_etiqueta(lines, r"APELLIDO\s*MATERNO|SEGUNDO\s*APELLIDO")
        nombres, s3 = _despues_de_etiqueta(lines, r"NOMBRE\(S\)|NOMBRES?")
        sc = [s for s in (s1, s2, s3) if s is not None]
        nom_sc = min(sc) if sc else None
        # Columnas intercaladas: el renglón bajo "NOMBRE" puede ser otra etiqueta ("FECHA NACIMIENTO")
        ap_pat, ap_mat, nombres = (_limpia_nombre(norm(v)) if v and _es_nombre(_limpia_nombre(norm(v))) else None
                                   for v in (ap_pat, ap_mat, nombres))
    # Nombre contra la CURP: solo queda 'ok' si la reproduce y la CURP pasa el dígito verificador
    coincide = bool(curp and nombres and coincide_con_curp(nombres, ap_pat, ap_mat, curp))
    # Foto girada o columnas intercaladas: los renglones salen en otro orden. Se buscan los que reproducen
    # la CURP (sus letras no dependen del dígito verificador, así que se intenta aunque este falle).
    if curp and not coincide and (encontrado := _nombre_por_curp(lines, curp)):
        (ap_pat, ap_mat, nombres), nom_sc = encontrado
        coincide, nom_nota = True, None
    nom_ok = coincide and curp_ok
    razon = None if nom_ok else (NOTA_NOMBRE_SIN_CURP if not curp else NOTA_NOMBRE_CURP_DUDOSA if coincide
                                 else NOTA_NOMBRE_CURP)
    if razon and nombres:
        nom_nota = razon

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
    fecha_curp = fecha_de_curp(curp)

    # --- Armado por campo
    calculados = {
        "curp": lambda: info(curp, curp_sc, curp_ok, curp_nota),
        "nombre": lambda: info(nombres, nom_sc, nom_ok, nota=nom_nota),
        "apellido_paterno": lambda: info(ap_pat, nom_sc, nom_ok, razon),
        "apellido_materno": lambda: info(ap_mat, nom_sc, nom_ok, razon),
        "nombre_completo": lambda: info(" ".join(x for x in (nombres, ap_pat, ap_mat) if x) or None, nom_sc, nom_ok),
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

    def f_clave():
        """La clave de elector NUNCA queda 'ok': sus 3 últimos números no tienen dígito verificador ni
        nada contra qué compararlos (en el benchmark, la mitad de sus errores silenciosos estaban ahí).
        Se comprueba lo que se puede y la nota le dice al usuario qué le falta revisar."""
        if not clave:
            return FieldInfo()
        fallas, revisado = [], []
        if nombres and nom_ok and curp and curp_ok:
            esperadas = _letras_clave(ap_pat, ap_mat, nombres)
            if esperadas:
                (revisado if clave[:6] == esperadas else fallas).append("letras")
        if curp:
            (revisado if clave[6:12] == curp[4:10] else fallas).append("fecha")
            if curp[10] in "HM":
                (revisado if clave[14] == curp[10] else fallas).append("sexo")
        if fallas:
            nota = f"No corresponde con el nombre o la CURP ({', '.join(fallas)}). Comparar con la credencial."
        elif revisado:
            nota = f"Coinciden {', '.join(revisado)}. Revisar los 3 últimos números: no es posible verificarlos automáticamente."
        else:
            nota = "No es posible verificarla automáticamente. Comparar con la credencial."
        return info(clave, clave_sc, False, nota)
    calculados["clave_elector"] = f_clave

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

    return armar_resultado(det, warnings, lines, engine)
