"""Configuración de la aplicación.

Variables de entorno: OCR_ENGINE (auto|paddle|tesseract), OCR_DEVICE (cpu|gpu),
OCR_API_KEY (si se define, exige encabezado X-API-Key en /extract), CORS_ORIGINS (coma-separados).
OCR_ENGINE/OCR_DEVICE se leen en app/services/ocr_engine.py y OCR_API_KEY en cada petición.
"""
import os

MAX_BYTES = 10 * 1024 * 1024
CAMPOS_VALIDOS_MAX = 20

CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
