import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import CORS_ORIGINS
from app.controllers import extraction_controller, web_controller

logging.basicConfig(level=logging.INFO)


def create_app() -> FastAPI:
    app = FastAPI(title="AutoForm OCR API", version="2.0.0",
                  description="OCR + extracción validada de documentos mexicanos para prellenar formularios.")
    if CORS_ORIGINS:   # antes: allow_origins=["*"] con datos personales. Ahora hay que permitir orígenes explícitos.
        app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET", "POST"],
                           allow_headers=["X-API-Key"])
    app.include_router(web_controller.router)
    app.include_router(extraction_controller.router)
    return app
