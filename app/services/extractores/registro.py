"""Tipos de documento que AutoForm sabe leer, con sus campos y su extractor.
Para agregar un tipo: crear app/services/extractores/<tipo>.py con extraer() y registrarlo aquí."""
from typing import List

from app.models import ExtractionResult, OcrLine
from app.services.extractores import acta, curp, ine

DOCUMENTOS = {
    "curp": {"nombre": "CURP", "campos": curp.CAMPOS, "extraer": curp.extraer},
    "acta": {"nombre": "Acta de nacimiento", "campos": acta.CAMPOS, "extraer": acta.extraer},
    "ine": {"nombre": "INE (credencial para votar)", "extraer": ine.extraer, "campos": [
        ("curp", "CURP"),
        ("nombre", "Nombre(s)"),
        ("apellido_paterno", "Primer apellido"),
        ("apellido_materno", "Segundo apellido"),
        ("fecha_nacimiento", "Fecha de nacimiento"),
        ("sexo", "Sexo"),
        ("clave_elector", "Clave de elector"),
    ]},
}
TIPO_DEFECTO = "ine"


def campos_de(tipo: str) -> List[str]:
    return [k for k, _ in DOCUMENTOS[tipo]["campos"]]


def extraer(tipo: str, lines: List[OcrLine], campos: List[str] | None = None, engine: str = "") -> ExtractionResult:
    if tipo not in DOCUMENTOS:
        raise ValueError(f"Tipo de documento desconocido: {tipo}")
    return DOCUMENTOS[tipo]["extraer"](lines, campos or campos_de(tipo), engine)
