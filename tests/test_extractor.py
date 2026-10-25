import io, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ["OCR_ENGINE"] = "tesseract"
from PIL import Image, ImageDraw, ImageFont
from fastapi.testclient import TestClient
from app.services.extractor import extract_structured, digito_verificador_curp, curp_valida
from app.models import OcrLine
from main import app

B = "ROHD950312HDFDRV0"
CURP = B + str(digito_verificador_curp(B))
CLAVE = "RDHRDV95031209H100"
L = lambda t, s=0.95: OcrLine(t, s)
CAMPOS = ["curp", "nombre", "apellido_paterno", "apellido_materno", "fecha_nacimiento", "clave_elector", "sexo"]

def lineas_ine(curp=CURP, clave=CLAVE, s=0.95):
    return [L("INSTITUTO NACIONAL ELECTORAL"), L("NOMBRE"), L("RODRÍGUEZ"), L("HERNANDEZ"), L("DAVID EDUARDO"),
            L("DOMICILIO"), L("C ROBLES 123 COL CENTRO"), L("06000 CUAUHTEMOC, CDMX"),
            L("CLAVE DE ELECTOR " + clave, s), L("CURP " + curp, s), L("FECHA DE NACIMIENTO 12/03/1995  SEXO H")]

def test_ine_limpia():
    r = extract_structured(lineas_ine(), CAMPOS)
    assert r.fields["curp"] == CURP and r.fields["clave_elector"] == CLAVE
    assert (r.fields["apellido_paterno"], r.fields["apellido_materno"], r.fields["nombre"]) == ("RODRIGUEZ", "HERNANDEZ", "DAVID EDUARDO")
    assert r.fields["fecha_nacimiento"] == "12/03/1995" and r.fields["sexo"] == "H"
    assert not r.requires_review and r.confidence > 0.9

def test_corrige_confusiones_ocr():
    ruidosa = CURP.replace("RO", "R0", 1).replace("9503", "95O3")    # O/0 mal leídos
    r = extract_structured(lineas_ine(curp=ruidosa, clave=CLAVE.replace("95", "9S", 1)), CAMPOS)
    assert r.fields["curp"] == CURP and r.fields["clave_elector"] == CLAVE

def test_baja_confianza_marca_revision():
    r = extract_structured(lineas_ine(s=0.5), CAMPOS)
    assert r.details["curp"].status == "revisar" and r.requires_review

def test_error_silencioso_se_detecta():
    mala = CURP[:5] + "9" + CURP[6:]        # cambia un dígito: el verificador ya no cuadra
    r = extract_structured(lineas_ine(curp=mala), ["curp"])
    assert r.details["curp"].status == "revisar" and "verificador" in r.details["curp"].note

def test_cruce_clave_vs_curp():
    r = extract_structured(lineas_ine(clave="RDHRDV96031209H100"), CAMPOS)
    assert any("clave de elector" in w for w in r.warnings) and r.requires_review

def test_no_detectado_y_sin_desbordar_nombre():
    r = extract_structured([L("TEXTO SIN NADA"), L("NOMBRE"), L("JUAN"), L("DOMICILIO"), L("CALLE X")], ["curp", "nombre"])
    assert r.fields["curp"] is None and r.fields["nombre"] == "JUAN"   # antes se tragaba 'DOMICILIO CALLE...'

def test_api_end_to_end():
    img = Image.new("RGB", (1000, 640), (235, 225, 230)); d = ImageDraw.Draw(img)
    f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 30)
    d.text((40, 140), "NOMBRE\nRODRIGUEZ\nHERNANDEZ\nDAVID EDUARDO", font=f, fill="black", spacing=10)
    d.text((40, 460), "CLAVE DE ELECTOR " + CLAVE, font=f, fill="black")
    d.text((40, 510), "CURP " + CURP, font=f, fill="black")
    d.text((40, 560), "FECHA DE NACIMIENTO 12/03/1995", font=f, fill="black")
    b = io.BytesIO(); img.save(b, "PNG")
    c = TestClient(app)
    assert c.get("/").status_code == 200 and c.get("/health").json() == {"status": "ok"}
    r = c.post("/extract", files={"file": ("a.png", b.getvalue(), "image/png")}, data={"fields": '["curp","nombre","clave_elector"]'})
    assert r.status_code == 200, r.text
    j = r.json(); assert j["fields"]["curp"] == CURP and j["fields"]["nombre"] == "DAVID EDUARDO"
    assert c.post("/extract", files={"file": ("a.txt", b"x", "text/plain")}, data={"fields": '["curp"]'}).status_code == 400
    assert c.post("/extract", files={"file": ("a.png", b.getvalue(), "image/png")}, data={"fields": "no-json"}).status_code == 400
