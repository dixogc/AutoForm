import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pymupdf
from fastapi.testclient import TestClient
from app.models import OcrLine
from app.services.extractores import acta as ext
from main import app
from test_nombre_curp import hacer_curp

# Datos ficticios
CURP = hacer_curp("LUIS ALBERTO", "PEREZ", "LOPEZ", fecha="050304", sexo="H", entidad="TS")
CURP_PADRE = hacer_curp("JUAN", "PEREZ", "GARCIA", fecha="780115", sexo="H", entidad="TS")
CURP_MADRE = hacer_curp("MARIA DEL CARMEN", "LOPEZ", "RUIZ", fecha="800720", sexo="M", entidad="NL")
L = lambda t, s=0.97: OcrLine(t, s)
CAMPOS = [k for k, _ in ext.CAMPOS]

ESPERADO = {"curp": CURP, "nombre": "LUIS ALBERTO", "apellido_paterno": "PEREZ", "apellido_materno": "LOPEZ",
            "fecha_nacimiento": "04/03/2005", "sexo": "H", "lugar_nacimiento": "MATAMOROS, TAMAULIPAS",
            "nombre_padre": "JUAN PEREZ GARCIA", "nombre_madre": "MARIA DEL CARMEN LOPEZ RUIZ"}


def lineas_en_renglon(nombre="LUIS ALBERTO", ap1="PEREZ", fecha="04/03/2005", curp=CURP):
    """Etiqueta y valor en el mismo renglón."""
    return [L(t) for t in (
        "ESTADOS UNIDOS MEXICANOS", "ACTA DE NACIMIENTO", "Identificador Electrónico 28041000120050012345",
        "Entidad de Registro TAMAULIPAS", "Datos de la Persona Registrada",
        f"Nombre(s): {nombre}", f"Primer Apellido: {ap1}", "Segundo Apellido: LOPEZ", "Sexo: HOMBRE",
        f"Fecha de Nacimiento: {fecha}", "Lugar de Nacimiento: MATAMOROS, TAMAULIPAS", f"CURP: {curp}",
        "Datos de Filiación de la Persona Registrada", "Padre",
        "Nombre(s): JUAN", "Primer Apellido: PEREZ", "Segundo Apellido: GARCIA", "Edad: 27",
        "Nacionalidad: MEXICANA", f"CURP: {CURP_PADRE}", "Madre",
        "Nombre(s): MARIA DEL CARMEN", "Primer Apellido: LOPEZ", "Segundo Apellido: RUIZ", "Edad: 24",
        "Nacionalidad: MEXICANA", f"CURP: {CURP_MADRE}", "Anotaciones Marginales", "SIN ANOTACIONES")]


def lineas_en_columnas():
    """Un renglón de etiquetas y abajo el de valores (como lo devuelve el OCR por cajas)."""
    return [L(t) for t in (
        "ACTA DE NACIMIENTO", "Datos de la Persona Registrada",
        "Nombre(s):", "Primer Apellido:", "Segundo Apellido:", "LUIS ALBERTO", "PEREZ", "LOPEZ",
        "Sexo:", "Fecha de Nacimiento:", "Lugar de Nacimiento:", "HOMBRE", "04/03/2005", "MATAMOROS, TAMAULIPAS",
        "CURP:", CURP, "Datos de Filiación de la Persona Registrada",
        "Padre", "Nombre(s):", "Primer Apellido:", "Segundo Apellido:", "JUAN", "PEREZ", "GARCIA", "CURP:", CURP_PADRE,
        "Madre", "Nombre(s):", "Primer Apellido:", "Segundo Apellido:", "MARIA DEL CARMEN", "LOPEZ", "RUIZ",
        "CURP:", CURP_MADRE)]


def lineas_formato_unico(ap2_padre="GARCIA", fecha="04/03/2005"):
    """Como la capa de texto de la copia certificada real: cada valor va ARRIBA de su etiqueta, no hay
    texto 'Padre'/'Madre', el lugar ocupa 2 renglones y la CURP de los padres viene vacía."""
    padre = ["JUAN", "PEREZ"] + ([ap2_padre] if ap2_padre else []) + ["MEXICANA", "---------------"]
    etq_padre = ["Nombre(s):", "Primer Apellido:"] + (["Segundo Apellido:"] if ap2_padre else []) + ["Nacionalidad:", "CURP:"]
    return [L(t) for t in [
        "Identificador Electrónico", "28041000120230001234", "Clave Única de Registro de Población", CURP,
        "Número de Certificado de Nacimiento", "Estados Unidos Mexicanos", "---------------",
        "Entidad de Registro", "TAMAULIPAS", "Acta de Nacimiento", "Municipio de Registro", "MATAMOROS",
        "Oficialía", "Libro", "Número de Acta", "Fecha de Registro", "0001", "17/05/2005", "1234", "6",
        "Datos de la Persona Registrada", "LUIS ALBERTO", "PEREZ", "LOPEZ",
        "Nombre(s):", "Primer Apellido:", "Segundo Apellido:",
        "MATAMOROS", "HOMBRE", fecha, "TAMAULIPAS", "Sexo:", "Fecha de Nacimiento:", "Lugar de Nacimiento:",
        "Datos de Filiación de la Persona Registrada", *padre, *etq_padre,
        "MARIA DEL CARMEN", "LOPEZ", "RUIZ", "MEXICANA", "---------------",
        "Nombre(s):", "Primer Apellido:", "Segundo Apellido:", "Nacionalidad:", "CURP:",
        "Anotaciones Marginales:", "Certificación:", "PRIMER HIJO. PRESENTARON: EL PADRE: ACTA DE NAC."]]


def test_formato_unico_real():
    r = ext.extraer(lineas_formato_unico(), CAMPOS)
    assert r.fields == {**ESPERADO, "nombre_padre": "JUAN PEREZ GARCIA"}
    assert all(d.status == "ok" for d in r.details.values()) and not r.requires_review


def test_ocr_pierde_una_columna_de_los_padres():
    """El OCR a veces no lee la columna 'Segundo apellido': el nombre incompleto nunca queda 'ok'."""
    r = ext.extraer(lineas_formato_unico(ap2_padre=None), ["nombre_padre", "nombre_madre"])
    assert r.fields["nombre_padre"] == "JUAN PEREZ" and r.details["nombre_padre"].status == "revisar"
    assert r.details["nombre_madre"].status == "ok"


def test_padre_con_apellido_distinto_queda_en_revisar():
    lineas = [L("SANCHEZ") if l.text == "PEREZ" and i > 30 else l for i, l in enumerate(lineas_formato_unico())]
    r = ext.extraer(lineas, ["nombre_padre"])
    assert r.fields["nombre_padre"] == "JUAN SANCHEZ GARCIA" and r.details["nombre_padre"].status == "revisar"


def test_acta_en_renglon_y_en_columnas():
    for lineas in (lineas_en_renglon(), lineas_en_columnas()):
        r = ext.extraer(lineas, CAMPOS)
        assert r.fields == ESPERADO
        assert all(d.status == "ok" for d in r.details.values()) and not r.requires_review


def test_nombre_mal_leido_queda_en_revisar():
    r = ext.extraer(lineas_en_renglon(ap1="BEREZ"), ["nombre", "apellido_paterno", "curp"])
    assert r.fields["apellido_paterno"] == "BEREZ"            # se propone lo leído...
    assert r.details["apellido_paterno"].status == "revisar"  # ...pero nunca como correcto
    assert r.details["curp"].status == "ok"


def test_fecha_impresa_distinta_a_la_curp():
    r = ext.extraer(lineas_en_renglon(fecha="04/08/2005"), ["fecha_nacimiento"])
    assert r.fields["fecha_nacimiento"] == "04/03/2005" and r.details["fecha_nacimiento"].status == "revisar"


def test_sin_curp_todo_en_revisar():
    lineas = [l for l in lineas_en_renglon() if CURP not in l.text]
    r = ext.extraer(lineas, ["curp", "nombre", "apellido_paterno", "sexo", "fecha_nacimiento", "nombre_padre"])
    assert r.fields["nombre"] == "LUIS ALBERTO" and r.fields["sexo"] == "H"
    assert r.details["curp"].status == "no_detectado"
    for k in ("nombre", "apellido_paterno", "sexo", "fecha_nacimiento"):
        assert r.details[k].status == "revisar"
    assert r.details["nombre_padre"].status == "ok"   # el bloque del padre trae su propia CURP
    assert r.warnings


def test_no_toma_la_curp_del_padre():
    lineas = [l for l in lineas_en_columnas() if l.text != CURP]
    r = ext.extraer(lineas, ["curp", "nombre"])
    assert r.fields["curp"] is None and r.details["nombre"].status == "revisar"


def test_api_acta_en_pdf():
    c = TestClient(app)
    assert "acta" in {d["tipo"] for d in c.get("/documentos").json()}
    doc = pymupdf.open(); p = doc.new_page()
    for i, l in enumerate(lineas_en_renglon()):
        p.insert_text((40, 30 + 22 * i), l.text, fontsize=11)
    r = c.post("/extract", files={"file": ("acta.pdf", doc.tobytes(), "application/pdf")}, data={"tipo": "acta"})
    assert r.status_code == 200, r.text
    assert r.json()["fields"] == ESPERADO
