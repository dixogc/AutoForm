"""AutoForm OCR API.

ABRIR EL SERVIDOR (no basta con 'python main.py' en la versión anterior; ahora sí funciona):
    python main.py                      ->  http://127.0.0.1:8000
    uvicorn main:app --host 0.0.0.0 --port 8000

Variables de entorno: OCR_ENGINE (auto|paddle|tesseract), OCR_DEVICE (cpu|gpu),
OCR_API_KEY (si se define, exige encabezado X-API-Key en /extract), CORS_ORIGINS (coma-separados).

Estructura: app/models (datos), app/services (OCR + extracción), app/controllers (rutas),
app/views (HTML). La app se arma en app/factory.py.
"""
import os

from app.factory import create_app

app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
