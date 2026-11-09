import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "tools"))
import cv2
import numpy as np
from app.services import ocr_engine as o
import make_samples as ms

P = ms.persona(random.Random(1))

def test_recorte_endereza_foto_en_perspectiva():
    doc = ms.dibujar(P)                                   # 1000 x 640
    foto = ms.foto(doc, random.Random(3))                 # documento sobre una mesa, torcido
    rec = o.recortar_documento(foto)
    h, w = rec.shape[:2]
    assert abs(w / h - 1000 / 640) < 0.15 and w < foto.shape[1] * 0.9   # recortado y con la proporción del documento

def test_recorte_no_toca_imagen_ya_recortada():
    doc = ms.dibujar(P)
    assert o.recortar_documento(doc) is doc

def test_angulo_texto_detecta_inclinacion():
    doc = ms.dibujar(P); h, w = doc.shape[:2]
    girada = cv2.warpAffine(doc, cv2.getRotationMatrix2D((w / 2, h / 2), 6, 1), (w, h), borderValue=(236, 226, 232))
    assert abs(o.angulo_texto(girada) - 6) < 1.5 and abs(o.angulo_texto(doc)) < 1
    assert abs(o.angulo_texto(o.enderezar(girada))) < 1.5

def test_nitidez_solo_en_imagenes_borrosas():
    doc = ms.dibujar(P)
    assert o.dar_nitidez(doc) is doc
    borrosa = cv2.GaussianBlur(doc, (9, 9), 0)
    assert not np.array_equal(o.dar_nitidez(borrosa), borrosa)

def test_pasos_se_pueden_desactivar(monkeypatch):
    monkeypatch.setenv("OCR_PASOS", "")
    foto = ms.foto(ms.dibujar(P), random.Random(3))
    h, w = foto.shape[:2]
    assert o.preprocesar(foto).shape[1] == 1400 * w // max(h, w)   # solo cambia el tamaño, sin recorte
