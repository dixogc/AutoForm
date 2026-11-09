"""Fachada de compatibilidad: la lógica vive en app/services/extractores/.
extract_structured() es el extractor de la INE (el comportamiento original)."""
from app.services.extractores.comun import curp_valida, digito_verificador_curp, norm  # noqa: F401
from app.services.extractores.ine import extraer as extract_structured  # noqa: F401
from app.services.extractores.registro import DOCUMENTOS, extraer  # noqa: F401
