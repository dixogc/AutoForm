import json
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.config import CAMPOS_VALIDOS_MAX, MAX_BYTES
from app.controllers.dependencies import verificar_clave
from app.models import ExtractionResult
from app.services.entrada import leer_documento
from app.services.extractores.registro import DOCUMENTOS, TIPO_DEFECTO, campos_de, extraer

log = logging.getLogger("autoform")

router = APIRouter()

TIPOS_ACEPTADOS = ("image/", "application/pdf")


@router.get("/documentos")
def documentos():
    """Tipos de documento que se pueden leer y los datos que trae cada uno (la página arma el formulario con esto)."""
    return [{"tipo": t, "nombre": d["nombre"], "campos": [{"clave": k, "etiqueta": e} for k, e in d["campos"]]}
            for t, d in DOCUMENTOS.items()]


@router.post("/extract", response_model=ExtractionResult, dependencies=[Depends(verificar_clave)])
async def extract_from_image(file: UploadFile = File(...), fields: str | None = Form(None),
                             tipo: str = Form(TIPO_DEFECTO)):
    if tipo not in DOCUMENTOS:
        raise HTTPException(400, "Falta seleccionar el tipo de documento.")
    if not (file.content_type or "").startswith(TIPOS_ACEPTADOS):
        raise HTTPException(400, "Tipo de archivo no compatible. Se aceptan fotografías (JPG o PNG) y PDF.")
    try:
        requested = json.loads(fields) if fields is not None else campos_de(tipo)
        assert isinstance(requested, list) and requested and len(requested) <= CAMPOS_VALIDOS_MAX
        requested = [str(x) for x in requested]
    except Exception:
        raise HTTPException(400, "Seleccionar al menos un dato para extraer.")

    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "El archivo excede el límite de 10 MB. Usar una fotografía de menor resolución o un PDF más ligero.")

    try:
        # La lectura (OCR) es CPU-intensiva: en un hilo aparte para no congelar el servidor
        lines, engine = await run_in_threadpool(leer_documento, data, file.content_type)
    except ValueError as e:
        raise HTTPException(400, f"{e} Intentar con otro archivo.")
    except Exception:
        log.exception("Fallo al leer el documento")
        raise HTTPException(500, "Ocurrió un error al leer el documento. Intentar de nuevo; si persiste, "
                                 "revisar los mensajes en la ventana donde se ejecuta AutoForm.")
    return extraer(tipo, lines, requested, engine)
