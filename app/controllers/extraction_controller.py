import json
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.config import CAMPOS_VALIDOS_MAX, MAX_BYTES
from app.controllers.dependencies import verificar_clave
from app.models import ExtractionResult
from app.services.extractor import extract_structured
from app.services.ocr_engine import extract_lines

log = logging.getLogger("autoform")

router = APIRouter()


@router.post("/extract", response_model=ExtractionResult, dependencies=[Depends(verificar_clave)])
async def extract_from_image(file: UploadFile = File(...), fields: str = Form(...)):
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Solo se aceptan imágenes (JPG/PNG)")
    try:
        requested = json.loads(fields)
        assert isinstance(requested, list) and requested and len(requested) <= CAMPOS_VALIDOS_MAX
        requested = [str(x) for x in requested]
    except Exception:
        raise HTTPException(400, 'fields debe ser una lista JSON no vacía, p. ej. ["curp","nombre"]')

    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Imagen demasiado grande (máx. 10 MB)")

    try:
        # El OCR es CPU-intensivo: en un hilo aparte para no congelar el servidor
        lines, engine = await run_in_threadpool(extract_lines, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        log.exception("Fallo del OCR")
        raise HTTPException(500, f"No se pudo procesar la imagen. Motivo: {str(e)[:600]}")
    return extract_structured(lines, requested, engine)
