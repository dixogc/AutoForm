"""Motor OCR. PaddleOCR 3.x como principal y Tesseract como respaldo.

Cambios clave respecto a la versión anterior:
- El modelo se carga bajo demanda (no al importar): si falla, el servidor sigue abriendo.
- Devuelve líneas CON su confianza y en orden de lectura (antes se perdía la confianza).
- Preprocesa la imagen (tamaño y contraste) antes de leerla.
- Si PaddleOCR no puede iniciar (sin red para bajar modelos, etc.), usa Tesseract.

Variables de entorno:
  OCR_ENGINE   auto (defecto) | paddle | tesseract
  OCR_DEVICE   cpu (defecto) | gpu
  OCR_MODELOS  rapido (defecto, modelos "mobile": ~6 s por imagen en CPU) | preciso (modelos "medium": ~30 s)
  OCR_PASOS    pasos de preprocesado activos, separados por coma (defecto: recorte; también enderezar, nitidez).
               'orientacion' agrega la corrección de fotos giradas 90/180° de PaddleOCR (descarga un modelo extra).
               Sirve para medir con tools/benchmark.py cuánto aporta cada paso.
"""
import logging
import os

import cv2
import numpy as np

from app.models import OcrLine

log = logging.getLogger("ocr")

MODELOS = {
    "rapido": ("PP-OCRv5_mobile_det", "latin_PP-OCRv5_mobile_rec"),   # 'latin' cubre el español
    "preciso": ("PP-OCRv6_medium_det", "PP-OCRv6_medium_rec"),        # los que elige lang="es"
}
# Medido con tools/benchmark.py (sintético): 'recorte' sube 'foto' de 97% a 100%; 'enderezar' bajó
# 'dificil' de 92.9% a 90% y 'nitidez' no cambió nada, así que quedan desactivados (se activan con OCR_PASOS).
PASOS_DEFECTO = "recorte"

_paddle = None
_paddle_error = None


def pasos_activos() -> set[str]:
    return {p.strip() for p in os.getenv("OCR_PASOS", PASOS_DEFECTO).lower().split(",") if p.strip()}


# ---------------------------------------------------------------- preprocesado
def decodificar(image_bytes: bytes) -> np.ndarray:
    # imdecode ya aplica la rotación EXIF de las fotos de celular
    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("No fue posible abrir la imagen; puede estar dañada o en un formato no compatible (se aceptan JPG y PNG).")
    return img


def _ordenar_esquinas(p: np.ndarray) -> np.ndarray:
    """4 puntos -> [arriba-izq, arriba-der, abajo-der, abajo-izq]."""
    s, d = p.sum(axis=1), np.diff(p, axis=1).ravel()
    return np.float32([p[np.argmin(s)], p[np.argmin(d)], p[np.argmax(s)], p[np.argmax(d)]])


def recortar_documento(img: np.ndarray) -> np.ndarray:
    """Foto de celular: si se ve un documento (cuadrilátero grande sobre un fondo), lo recorta
    y corrige la perspectiva. Si no hay un contorno claro, devuelve la imagen sin cambios."""
    h, w = img.shape[:2]
    esc = 800 / max(h, w)
    peq = cv2.resize(img, None, fx=esc, fy=esc, interpolation=cv2.INTER_AREA) if esc < 1 else img
    esc = min(esc, 1)
    gris = cv2.GaussianBlur(cv2.cvtColor(peq, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    bordes = cv2.dilate(cv2.Canny(gris, 50, 150), np.ones((5, 5), np.uint8))
    contornos, _ = cv2.findContours(bordes, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area_img = peq.shape[0] * peq.shape[1]
    for c in sorted(contornos, key=cv2.contourArea, reverse=True)[:5]:
        aprox = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        area = cv2.contourArea(aprox)
        # >20%: es el documento y no una mancha; <95%: si ocupa toda la imagen ya está recortado
        if len(aprox) == 4 and cv2.isContourConvex(aprox) and 0.2 * area_img < area < 0.95 * area_img:
            esq = _ordenar_esquinas(aprox.reshape(4, 2).astype(np.float32) / esc)
            ancho = int(max(np.linalg.norm(esq[0] - esq[1]), np.linalg.norm(esq[3] - esq[2])))
            alto = int(max(np.linalg.norm(esq[0] - esq[3]), np.linalg.norm(esq[1] - esq[2])))
            destino = np.float32([[0, 0], [ancho - 1, 0], [ancho - 1, alto - 1], [0, alto - 1]])
            return cv2.warpPerspective(img, cv2.getPerspectiveTransform(esq, destino), (ancho, alto))
    return img


def angulo_texto(img: np.ndarray) -> float:
    """Inclinación de los renglones en grados (positivo = girado en sentido antihorario)."""
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    bn = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    # unir las letras de cada renglón en una franja horizontal
    franjas = cv2.morphologyEx(bn, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3)))
    contornos, _ = cv2.findContours(franjas, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    angulos = []
    for c in contornos:
        (_, _), (rw, rh), a = cv2.minAreaRect(c)
        if rw < rh:
            rw, rh, a = rh, rw, a - 90
        if rw > 5 * rh and rw > 0.1 * img.shape[1]:   # solo franjas largas y delgadas (renglones)
            angulos.append(a)
    return -float(np.median(angulos)) if len(angulos) >= 3 else 0.0


def enderezar(img: np.ndarray) -> np.ndarray:
    """Corrige inclinaciones leves (1-15°). Giros mayores los maneja 'orientacion'."""
    a = angulo_texto(img)
    if not 1 <= abs(a) <= 15:
        return img
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), -a, 1)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def dar_nitidez(img: np.ndarray, umbral: float = 150.0) -> np.ndarray:
    """Si la foto está borrosa (poca variación del Laplaciano), realza los bordes (unsharp mask)."""
    if cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var() >= umbral:
        return img
    return cv2.addWeighted(img, 1.6, cv2.GaussianBlur(img, (0, 0), 3), -0.6, 0)


def preprocesar(img: np.ndarray) -> np.ndarray:
    """Recorte + tamaño razonable + inclinación + nitidez + contraste local.
    NO se binariza: a Paddle le sirve más el color/gris."""
    pasos = pasos_activos()
    if "recorte" in pasos:
        img = recortar_documento(img)
    h, w = img.shape[:2]
    largo = max(h, w)
    if largo < 1400:                      # letra muy pequeña -> agrandar
        img = cv2.resize(img, None, fx=1400 / largo, fy=1400 / largo, interpolation=cv2.INTER_CUBIC)
    elif largo > 2400:                    # fotos de celular enormes -> reducir
        img = cv2.resize(img, None, fx=2400 / largo, fy=2400 / largo, interpolation=cv2.INTER_AREA)
    if "enderezar" in pasos:
        img = enderezar(img)
    if "nitidez" in pasos:
        img = dar_nitidez(img)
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
        det, rec = MODELOS.get(os.getenv("OCR_MODELOS", "rapido").lower(), MODELOS["rapido"])
        log.info("Cargando PaddleOCR %s + %s (la primera vez descarga modelos; requiere internet)...", det, rec)
        _paddle = PaddleOCR(
            text_detection_model_name=det,
            text_recognition_model_name=rec,
            device=os.getenv("OCR_DEVICE", "cpu"),
            use_doc_orientation_classify="orientacion" in pasos_activos(),
            use_doc_unwarping=False,
            use_textline_orientation=False,
            # Evita el error "ConvertPirAttribute2RuntimeAttribute not support" de Paddle 3.x en CPU
            # (falla del modo acelerado MKL-DNN; sigue fallando con paddlepaddle 3.3.0). Más lento, pero estable.
            enable_mkldnn=False,
            cpu_threads=os.cpu_count() or 4,
            # La detección trabaja sobre una copia de máx. 960 px: ~2x más rápido sin perder texto
            # (el reconocimiento sigue usando la imagen a resolución completa).
            text_det_limit_side_len=960,
            text_det_limit_type="max",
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


def precargar_modelos() -> None:
    """Descarga (si faltan) y carga los modelos de PaddleOCR, para que después funcione sin internet.
    La usa run.ps1 al preparar el entorno."""
    _get_paddle()