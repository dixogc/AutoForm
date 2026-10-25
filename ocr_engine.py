"""Motor OCR. PaddleOCR 3.x como principal y Tesseract como respaldo.

Cambios clave respecto a la versión anterior:
- El modelo se carga bajo demanda (no al importar): si falla, el servidor sigue abriendo.
- Devuelve líneas CON su confianza y en orden de lectura (antes se perdía la confianza).
- Preprocesa la imagen (tamaño y contraste) antes de leerla.
- Si PaddleOCR no puede iniciar (sin red para bajar modelos, etc.), usa Tesseract.

Variables de entorno:
  OCR_ENGINE  auto (defecto) | paddle | tesseract
  OCR_DEVICE  cpu (defecto) | gpu
"""
import logging
import os
from dataclasses import dataclass

import cv2
import numpy as np

log = logging.getLogger("ocr")


@dataclass
class OcrLine:
    text: str
    score: float  # 0..1


_paddle = None
_paddle_error = None


# ---------------------------------------------------------------- preprocesado
def decodificar(image_bytes: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("No se pudo decodificar la imagen (use JPG o PNG).")
    return img


def preprocesar(img: np.ndarray) -> np.ndarray:
    """Tamaño razonable + contraste local. NO se binariza: a Paddle le sirve más el color/gris."""
    h, w = img.shape[:2]
    largo = max(h, w)
    if largo < 1400:                      # letra muy pequeña -> agrandar
        img = cv2.resize(img, None, fx=1400 / largo, fy=1400 / largo, interpolation=cv2.INTER_CUBIC)
    elif largo > 2400:                    # fotos de celular enormes -> reducir
        img = cv2.resize(img, None, fx=2400 / largo, fy=2400 / largo, interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)
    return cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)


# ---------------------------------------------------------------- PaddleOCR
def _get_paddle():
    global _paddle, _paddle_error
    if _paddle is not None:
        return _paddle
    if _paddle_error:
        raise RuntimeError(_paddle_error)
    try:
        from paddleocr import PaddleOCR
        log.info("Cargando PaddleOCR (la primera vez descarga modelos; requiere internet)...")
        _paddle = PaddleOCR(
            lang="es",
            device=os.getenv("OCR_DEVICE", "cpu"),
            use_doc_orientation_classify=False,   # más rápido y evita descargar 2 modelos extra
            use_doc_unwarping=False,
            use_textline_orientation=False,
            # Evita el error "ConvertPirAttribute2RuntimeAttribute not support" de Paddle 3.x en CPU
            # (falla del modo acelerado MKL-DNN). Un poco más lento, pero estable.
            enable_mkldnn=False,
        )
        return _paddle
    except Exception as e:  # noqa: BLE001
        _paddle_error = f"PaddleOCR no pudo iniciar: {e}"
        log.error(_paddle_error)
        raise RuntimeError(_paddle_error) from e


def _orden_lectura(items):
    """items: [(texto, score, x, y, alto)] -> ordenados por renglón y luego por x."""
    items = sorted(items, key=lambda t: t[3])
    filas, fila = [], []
    for it in items:
        if fila and abs(it[3] - fila[-1][3]) > 0.6 * max(it[4], fila[-1][4]):
            filas.append(fila)
            fila = []
        fila.append(it)
    if fila:
        filas.append(fila)
    return [OcrLine(t, s) for f in filas for (t, s, *_rest) in sorted(f, key=lambda t: t[2])]


def _leer_paddle(img: np.ndarray) -> list[OcrLine]:
    result = _get_paddle().predict(img)
    items = []
    for res in result or []:
        textos = res["rec_texts"]
        scores = res["rec_scores"]
        polys = res.get("rec_polys") if hasattr(res, "get") else None
        if polys is None:
            polys = res["dt_polys"]
        for t, s, p in zip(textos, scores, polys):
            if not str(t).strip():
                continue
            p = np.asarray(p)
            items.append((str(t), float(s), float(p[:, 0].min()), float(p[:, 1].mean()),
                          float(p[:, 1].max() - p[:, 1].min())))
    return _orden_lectura(items)


# ---------------------------------------------------------------- Tesseract
def _leer_tesseract(img: np.ndarray) -> list[OcrLine]:
    import pytesseract
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gris = cv2.fastNlMeansDenoising(gris, None, 10)
    bn = cv2.adaptiveThreshold(gris, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
    try:
        d = pytesseract.image_to_data(bn, lang="spa", config="--psm 6", output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractError:       # paquete de idioma 'spa' no instalado
        d = pytesseract.image_to_data(bn, lang="eng", config="--psm 6", output_type=pytesseract.Output.DICT)
    lineas = {}
    for i, txt in enumerate(d["text"]):
        if txt.strip() and float(d["conf"][i]) >= 0:
            k = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
            lineas.setdefault(k, []).append((txt, float(d["conf"][i]) / 100))
    return [OcrLine(" ".join(t for t, _ in ws), sum(c for _, c in ws) / len(ws)) for ws in lineas.values()]


# ---------------------------------------------------------------- API pública
def extract_lines(image_bytes: bytes) -> tuple[list[OcrLine], str]:
    """Devuelve (líneas, nombre_del_motor)."""
    img = preprocesar(decodificar(image_bytes))
    modo = os.getenv("OCR_ENGINE", "auto").lower()
    err_paddle = None
    if modo in ("auto", "paddle"):
        try:
            return _leer_paddle(img), "paddle"
        except Exception as e:  # noqa: BLE001
            if modo == "paddle":
                raise
            err_paddle = f"{type(e).__name__}: {e}"
            log.warning("Usando Tesseract de respaldo. Motivo: %s", err_paddle)
    try:
        return _leer_tesseract(img), "tesseract"
    except Exception as e:  # noqa: BLE001
        msg = f"Tesseract no disponible ({type(e).__name__}: {e})"
        if err_paddle:
            msg = f"PaddleOCR falló [{err_paddle}] y {msg}"
        raise RuntimeError(msg) from e