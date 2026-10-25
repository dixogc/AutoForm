"""Modelos: estructuras de datos que viajan entre OCR, extractor y API."""
from app.models.extraction import ExtractionResult, FieldInfo
from app.models.ocr import OcrLine

__all__ = ["ExtractionResult", "FieldInfo", "OcrLine"]
