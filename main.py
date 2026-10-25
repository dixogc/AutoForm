"""AutoForm OCR API.

ABRIR EL SERVIDOR (no basta con 'python main.py' en la versión anterior; ahora sí funciona):
    python main.py                      ->  http://127.0.0.1:8000
    uvicorn main:app --host 0.0.0.0 --port 8000

Variables de entorno: OCR_ENGINE (auto|paddle|tesseract), OCR_DEVICE (cpu|gpu),
OCR_API_KEY (si se define, exige encabezado X-API-Key en /extract), CORS_ORIGINS (coma-separados).
"""
import json
import logging
import os
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from extractor import ExtractionResult, extract_structured
from ocr_engine import extract_lines

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("autoform")

MAX_BYTES = 10 * 1024 * 1024
CAMPOS_VALIDOS_MAX = 20

app = FastAPI(title="AutoForm OCR API", version="2.0.0",
              description="OCR + extracción validada de documentos mexicanos para prellenar formularios.")

origenes = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
if origenes:   # antes: allow_origins=["*"] con datos personales. Ahora hay que permitir orígenes explícitos.
    app.add_middleware(CORSMiddleware, allow_origins=origenes, allow_methods=["GET", "POST"],
                       allow_headers=["X-API-Key"])


def verificar_clave(x_api_key: str | None = Header(default=None)):
    esperada = os.getenv("OCR_API_KEY")
    if esperada and x_api_key != esperada:
        raise HTTPException(401, "API key inválida")


@app.get("/", response_class=HTMLResponse)
def home():
    return (Path(__file__).parent / "index.html").read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/extract", response_model=ExtractionResult, dependencies=[Depends(verificar_clave)])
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


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
