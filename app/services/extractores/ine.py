"""INE (credencial para votar).

En la INE la etiqueta NOMBRE va en un renglón y los valores en los 3 renglones de abajo
(primer apellido, segundo apellido, nombre(s)). Nombre y apellidos se comprueban contra la CURP
de la misma credencial: si no la reproducen, quedan en "revisar" aunque el OCR esté seguro.
"""
import re
from typing import Dict, List

from app.models import ExtractionResult, FieldInfo, OcrLine
from app.services.extractores.comun import (CLAVE_RE, _Texto, _buscar, _corr_clave, _despues_de_etiqueta,
                                            _es_etiqueta, _es_nombre, _fecha_texto, _limpia_nombre,
                                            armar_resultado, buscar_curp, fecha_de_curp, info, norm)
from app.services.extractores.nombre_curp import coincide_con_curp

NOTA_NOMBRE_CURP = "El nombre no coincide con la CURP: compáralo con el documento."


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
    # Nombre contra la CURP: si la CURP es válida y el nombre no la reproduce, algo se leyó mal
    nom_ok = True
    if nombres and curp and curp_ok and not coincide_con_curp(nombres, ap_pat, ap_mat, curp):
        nom_ok, nom_nota = False, NOTA_NOMBRE_CURP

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
        "clave_elector": lambda: info(clave, clave_sc),
        "nombre": lambda: info(nombres, nom_sc, nom_ok, nota=nom_nota),
        "apellido_paterno": lambda: info(ap_pat, nom_sc, nom_ok, None if nom_ok else NOTA_NOMBRE_CURP),
        "apellido_materno": lambda: info(ap_mat, nom_sc, nom_ok, None if nom_ok else NOTA_NOMBRE_CURP),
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
