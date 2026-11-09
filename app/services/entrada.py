"""Entrada de documentos: convierte un archivo (imagen o PDF) en líneas de texto con confianza.

- PDF con texto seleccionable (p. ej. la CURP descargada de gob.mx): se lee la capa de texto
  directamente, sin OCR. Es la vía más precisa posible (confianza 1.0).
- PDF escaneado (sin texto): cada página se convierte a imagen y pasa por el OCR.
- Imagen: pasa directo por el OCR.
"""
import logging

import pymupdf

from app.models import OcrLine
from app.services.ocr_engine import extract_lines

log = logging.getLogger("entrada")

PDF_DPI = 200          # resolución al convertir páginas escaneadas a imagen
PDF_MAX_PAGINAS = 5    # los documentos del MVP tienen 1-2 páginas
MIN_CARACTERES = 20    # menos texto que esto = la página es una imagen escaneada


def es_pdf(data: bytes, content_type: str | None = None) -> bool:
    return (content_type or "").lower() == "application/pdf" or data[:5] == b"%PDF-"


def _abrir_pdf(data: bytes) -> pymupdf.Document:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001
        raise ValueError("El PDF está dañado o no se puede abrir.") from e
    if doc.needs_pass:
        raise ValueError("El PDF está protegido con contraseña.")
    if doc.page_count == 0:
        raise ValueError("El PDF no tiene páginas.")
    return doc


def _lineas_de_texto(pagina: pymupdf.Page) -> list[OcrLine]:
    """Capa de texto de la página, en orden de lectura (bloques ordenados por posición)."""
    lineas = []
    for x0, y0, x1, y1, texto, *_ in pagina.get_text("blocks", sort=True):
        for t in texto.splitlines():
            if t.strip():
                lineas.append(OcrLine(t.strip(), 1.0))
    return lineas


def leer_pdf(data: bytes) -> tuple[list[OcrLine], str]:
    doc = _abrir_pdf(data)
    paginas = [doc[i] for i in range(min(doc.page_count, PDF_MAX_PAGINAS))]

    lineas = [l for p in paginas for l in _lineas_de_texto(p)]
    if sum(len(l.text) for l in lineas) >= MIN_CARACTERES:
        return lineas, "pdf-texto"

    # PDF escaneado: OCR página por página
    lineas, motor = [], ""
    for p in paginas:
        png = p.get_pixmap(dpi=PDF_DPI).tobytes("png")
        ls, motor = extract_lines(png)
        lineas.extend(ls)
    return lineas, f"{motor} (pdf escaneado)"


def leer_documento(data: bytes, content_type: str | None = None) -> tuple[list[OcrLine], str]:
    """Devuelve (líneas, motor) para una imagen o un PDF."""
    if es_pdf(data, content_type):
        return leer_pdf(data)
    return extract_lines(data)
