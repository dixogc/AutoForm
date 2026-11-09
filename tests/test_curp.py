import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pymupdf
from fastapi.testclient import TestClient
from app.models import OcrLine
from app.services.extractores import curp as ext
from main import app
from test_nombre_curp import hacer_curp

CURP = hacer_curp("LUIS ALBERTO", "PEREZ", "LOPEZ", fecha="050304", sexo="H", entidad="TS")
NOMBRE = "LUIS ALBERTO PEREZ LOPEZ"
L = lambda t, s=0.97: OcrLine(t, s)

def lineas_pdf(nombre=NOMBRE, curp=CURP):
    """Misma estructura que la capa de texto de la constancia en PDF (datos ficticios)."""
    return [L(t, 1.0) for t in ("Clave:", curp, "Nombre", nombre, "Entidad de registro", "Fecha de inscripción",
                                "Folio", "12/01/2012", "123456789", "TAMAULIPAS", "CURP Certificada: verificada con el Registro Civil")]

def lineas_escaneo(nombre=NOMBRE):
    """Misma estructura que la lectura OCR de la constancia escaneada: basura de logos entre etiqueta y valor."""
    return [L(t) for t in ("ESTADOS UNIDOS MEXICANOS", "SEGOB", "Constancia de la Clave Única", "Clave:", "C", "MEX", CURP,
                           "Nombre", "S", "TEC", nombre, "Soy México", "Fecha de inscripción", "12/01/2012",
                           "Folio", "123456789", "Entidad de registro", "TAMAULIPAS")]

ESPERADO = {"curp": CURP, "nombre": "LUIS ALBERTO", "apellido_paterno": "PEREZ", "apellido_materno": "LOPEZ",
            "fecha_nacimiento": "04/03/2005", "sexo": "H", "entidad_nacimiento": "TAMAULIPAS"}

def test_curp_pdf_y_escaneo():
    for lineas in (lineas_pdf(), lineas_escaneo()):
        r = ext.extraer(lineas, [k for k, _ in ext.CAMPOS])
        assert r.fields == ESPERADO
        assert all(d.status == "ok" for d in r.details.values()) and not r.requires_review

def test_nombre_mal_leido_queda_en_revisar():
    r = ext.extraer(lineas_pdf(nombre="LUIS ALBERTO BEREZ LOPEZ"), ["nombre", "apellido_paterno", "curp"])
    assert r.fields["apellido_paterno"] == "BEREZ"           # se propone lo leído...
    assert r.details["apellido_paterno"].status == "revisar"  # ...pero nunca como correcto
    assert r.details["curp"].status == "ok"

def test_sin_curp_no_toma_texto_del_formato():
    lineas = [l for l in lineas_escaneo() if l.text != CURP]
    r = ext.extraer(lineas, ["nombre", "apellido_paterno", "apellido_materno"])
    assert (r.fields["nombre"], r.fields["apellido_paterno"]) == ("LUIS ALBERTO", "PEREZ")   # salta "S" y "TEC"
    assert r.details["nombre"].status == "revisar" and r.warnings

def test_api_documentos_y_curp_en_pdf():
    c = TestClient(app)
    tipos = {d["tipo"]: d for d in c.get("/documentos").json()}
    assert {"curp", "ine"} <= set(tipos) and tipos["curp"]["campos"][0] == {"clave": "curp", "etiqueta": "CURP"}
    doc = pymupdf.open(); p = doc.new_page()
    for i, t in enumerate(("Clave:", CURP, "Nombre", NOMBRE, "Entidad de registro")):
        p.insert_text((72, 72 + 20 * i), t, fontsize=12)
    r = c.post("/extract", files={"file": ("curp.pdf", doc.tobytes(), "application/pdf")}, data={"tipo": "curp"})
    assert r.status_code == 200, r.text
    assert r.json()["fields"] == ESPERADO
    r = c.post("/extract", files={"file": ("curp.pdf", doc.tobytes(), "application/pdf")}, data={"tipo": "pasaporte"})
    assert r.status_code == 400
