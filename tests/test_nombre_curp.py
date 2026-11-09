import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app.models import OcrLine
from app.services.extractores import ine
from app.services.extractores.comun import digito_verificador_curp
from app.services.extractores.nombre_curp import codigo_nombre, coincide_con_curp, dividir_nombre

def hacer_curp(nombres, ap1, ap2, fecha="950312", sexo="H", entidad="TS"):
    """CURP ficticia y válida para este nombre (mismas reglas que RENAPO).
    Posición 17: dígito si nació en 19xx, letra si nació en 20xx (se asume 20xx si el año es <= 30)."""
    letras, consonantes = codigo_nombre(nombres, ap1, ap2)
    c17 = f"{letras}{fecha}{sexo}{entidad}{consonantes}" + ("A" if int(fecha[:2]) <= 30 else "0")
    return c17 + str(digito_verificador_curp(c17))

def test_divide_nombre_simple():
    c = hacer_curp("LUIS ALBERTO", "PEREZ", "LOPEZ")
    assert c.startswith("PELL") and c[13:16] == "RPS"
    assert dividir_nombre("LUIS ALBERTO PEREZ LOPEZ", c) == ("LUIS ALBERTO", "PEREZ", "LOPEZ")

def test_nombre_compuesto_con_jose_y_maria():
    c = hacer_curp("JOSE LUIS", "MARTINEZ", "SOTO")
    assert c[3] == "L"                                     # usa LUIS, no JOSE
    assert dividir_nombre("JOSE LUIS MARTINEZ SOTO", c) == ("JOSE LUIS", "MARTINEZ", "SOTO")
    c = hacer_curp("MARIA DEL CARMEN", "DE LA CRUZ", "RUIZ", sexo="M")
    assert c[:4] == "CURC"                                 # CRUZ (sin DE LA), RUIZ, CARMEN (sin MARIA DEL)
    assert dividir_nombre("MARIA DEL CARMEN DE LA CRUZ RUIZ", c) == ("MARIA DEL CARMEN", "DE LA CRUZ", "RUIZ")

def test_sin_segundo_apellido_y_enie():
    c = hacer_curp("ANA", "TORRES", None, sexo="M")
    assert c[2] == "X" and dividir_nombre("ANA TORRES", c) == ("ANA", "TORRES", None)
    c = hacer_curp("PEDRO", "NUÑEZ", "VEGA")
    assert c[13] == "X"                                    # la Ñ cuenta como X
    assert dividir_nombre("PEDRO NUÑEZ VEGA", c) == ("PEDRO", "NUÑEZ", "VEGA")

def test_texto_que_no_es_el_nombre_no_coincide():
    c = hacer_curp("LUIS ALBERTO", "PEREZ", "LOPEZ")
    for basura in ("ENTIDAD DE REGISTRO", "FECHA DE INSCRIPCION", "S", "LUIS ALBERTO BEREZ LOPEZ"):
        assert dividir_nombre(basura, c) is None

def test_tolera_palabra_altisonante():
    c = hacer_curp("LUIS", "PEREZ", "LOPEZ")
    c = c[0] + "X" + c[2:]                                 # RENAPO cambia la 2a letra
    assert coincide_con_curp("LUIS", "PEREZ", "LOPEZ", c)

def test_ine_marca_revisar_si_el_nombre_no_reproduce_la_curp():
    c = hacer_curp("LUIS ALBERTO", "PEREZ", "LOPEZ")
    lineas = lambda pat: [OcrLine(t, 0.95) for t in ("NOMBRE", pat, "LOPEZ", "LUIS ALBERTO", "DOMICILIO", "CURP " + c)]
    r = ine.extraer(lineas("PEREZ"), ["nombre", "apellido_paterno"])
    assert r.details["apellido_paterno"].status == "ok"
    r = ine.extraer(lineas("BEREZ"), ["nombre", "apellido_paterno"])          # P mal leída como B
    assert r.details["apellido_paterno"].status == "revisar" and "CURP" in r.details["apellido_paterno"].note
