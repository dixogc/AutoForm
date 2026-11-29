import os

from fastapi import Header, HTTPException


def verificar_clave(x_api_key: str | None = Header(default=None)):
    esperada = os.getenv("OCR_API_KEY")
    if esperada and x_api_key != esperada:
        raise HTTPException(401, "Clave de acceso (API key) inválida.")
