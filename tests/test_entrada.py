import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pymupdf
import pytest
from fastapi.testclient import TestClient
from app.models import OcrLine
from app.services import entrada
from app.services.extractor import digito_verificador_curp
from main import app

B = "ROHD950312HDFDRV0"
CURP = B + str(digito_verificador_curp(B))

def pdf_con_texto(*lineas):
    doc = pymupdf.open(); p = doc.new_page()
    for i, t in enumerate(lineas):
        p.insert_text((72, 72 + 20 * i), t, fontsize=12)
    return doc.tobytes()

def pdf_escaneado():
    """PDF cuya única página es una imagen (sin capa de texto), como un escaneo."""
    doc = pymupdf.open(); p = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), False); pix.clear_with(255)
    p.insert_image(p.rect, pixmap=pix)
    return doc.tobytes()

def test_pdf_digital_se_lee_sin_ocr(monkeypatch):
    monkeypatch.setattr(entrada, "extract_lines", lambda *_: pytest.fail("no debe usar OCR"))
    lines, motor = entrada.leer_documento(pdf_con_texto("CLAVE UNICA DE REGISTRO DE POBLACION", "CURP " + CURP), "application/pdf")
    assert motor == "pdf-texto"
    assert any(CURP in l.text for l in lines) and all(l.score == 1.0 for l in lines)

def test_pdf_escaneado_pasa_por_ocr(monkeypatch):
    llamadas = []
    def ocr_falso(png):
        llamadas.append(png[:8]); return [OcrLine("CURP " + CURP, 0.9)], "paddle"
    monkeypatch.setattr(entrada, "extract_lines", ocr_falso)
    lines, motor = entrada.leer_documento(pdf_escaneado(), "application/pdf")
    assert llamadas == [b"\x89PNG\r\n\x1a\n"] and motor == "paddle (pdf escaneado)" and lines[0].score == 0.9

def test_pdf_danado_da_mensaje_claro():
    with pytest.raises(ValueError, match="dañado"):
        entrada.leer_documento(b"%PDF-1.7 esto no es un pdf", "application/pdf")

def test_api_acepta_pdf():
    c = TestClient(app)
    r = c.post("/extract", files={"file": ("curp.pdf", pdf_con_texto("CURP " + CURP), "application/pdf")}, data={"fields": '["curp"]'})
    assert r.status_code == 200, r.text
    assert r.json()["fields"]["curp"] == CURP and r.json()["engine"] == "pdf-texto"
    r = c.post("/extract", files={"file": ("x.pdf", b"%PDF-roto", "application/pdf")}, data={"fields": '["curp"]'})
    assert r.status_code == 400 and "dañado" in r.json()["detail"]
