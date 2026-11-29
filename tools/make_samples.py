"""Genera expedientes SINTÉTICOS (personas ficticias) con distintos niveles de deterioro.
Uso: python tools/make_samples.py -n 10 --out data/samples
Crea data/samples/{limpio,medio,dificil,foto}/*.png y labels.json (respuestas correctas).
'foto' simula una foto de celular: documento sobre una mesa, en perspectiva y algo borroso.
"""
import argparse, json, os, random, sys
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.services.extractor import digito_verificador_curp
from app.services.extractores.nombre_curp import codigo_nombre

NOMBRES = ["JUAN CARLOS", "MARIA FERNANDA", "JOSE LUIS", "ANA KAREN", "DAVID EDUARDO", "LUCIA", "MIGUEL ANGEL", "DIANA XOCHITL"]
APELLIDOS = ["RODRIGUEZ", "HERNANDEZ", "GARCIA", "MARTINEZ", "LOPEZ", "GONZALEZ", "PEREZ", "SANCHEZ", "RAMIREZ", "TORRES"]
ESTADOS = ["DF", "JC", "NL", "PL", "GT", "VZ", "MC", "OC"]
FONT = r"C:\Windows\Fonts\arialbd.ttf"
VOC = "AEIOU"

def cons(s):  # primera consonante interna
    return next((c for c in s[1:] if c not in VOC), "X")

def persona(rng):
    pat, mat = rng.sample(APELLIDOS, 2); nom = rng.choice(NOMBRES)
    pn = nom.split()[0]
    y, m, d = rng.randint(1985, 2008), rng.randint(1, 12), rng.randint(1, 28)
    sexo = rng.choice("HM"); est = rng.choice(ESTADOS)
    letras, consonantes = codigo_nombre(nom, pat, mat)   # reglas de RENAPO (JOSE LUIS -> LUIS, etc.)
    c17 = f"{letras}{y%100:02d}{m:02d}{d:02d}{sexo}{est}{consonantes}" + ("0" if y < 2000 else "A")
    curp = c17 + str(digito_verificador_curp(c17))
    # De cada parte, inicial + 1a consonante interna (HERNANDEZ GARCIA DIANA -> HRGRDN, como la credencial real)
    letras = pat[0] + cons(pat) + mat[0] + cons(mat) + pn[0] + cons(pn)
    clave = f"{letras}{y%100:02d}{m:02d}{d:02d}{rng.randint(1,32):02d}{sexo}{rng.randint(100,999)}"
    return dict(apellido_paterno=pat, apellido_materno=mat, nombre=nom, curp=curp, clave_elector=clave,
                fecha_nacimiento=f"{d:02d}/{m:02d}/{y}", sexo=sexo)

def dibujar(p):
    img = Image.new("RGB", (1000, 640), (236, 226, 232)); dr = ImageDraw.Draw(img)
    f, s = ImageFont.truetype(FONT, 30), ImageFont.truetype(FONT, 20)
    dr.text((40, 30), "INSTITUTO NACIONAL ELECTORAL", font=f, fill=(90, 20, 60))
    dr.text((40, 100), "NOMBRE", font=s, fill=(90, 20, 60))
    dr.text((40, 130), f"{p['apellido_paterno']}\n{p['apellido_materno']}\n{p['nombre']}", font=f, fill="black", spacing=8)
    dr.text((40, 290), "DOMICILIO", font=s, fill=(90, 20, 60))
    dr.text((40, 320), "C ROBLES 123 COL CENTRO\n06000 CUAUHTEMOC, CDMX", font=f, fill="black", spacing=8)
    dr.text((40, 450), "CLAVE DE ELECTOR " + p["clave_elector"], font=f, fill="black")
    dr.text((40, 500), "CURP " + p["curp"], font=f, fill="black")
    dr.text((40, 550), f"FECHA DE NACIMIENTO {p['fecha_nacimiento']}   SEXO {p['sexo']}", font=f, fill="black")
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)

def degradar(img, nivel, rng):
    if nivel == "limpio":
        return img
    ang, blur, ruido, alfa = {"medio": (2, 3, 8, 0.85), "dificil": (5, 5, 22, 0.6)}[nivel]
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(-ang, ang), 1)
    img = cv2.warpAffine(img, M, (w, h), borderValue=(200, 200, 200))
    img = cv2.GaussianBlur(img, (blur | 1, blur | 1), 0)
    img = np.clip(img.astype(np.float32) * alfa + 40 * (1 - alfa) + np.random.default_rng(rng.randint(0, 9999)).normal(0, ruido, img.shape), 0, 255)
    return img.astype(np.uint8)

def foto(img, rng):
    """Documento sobre un fondo, en perspectiva (esquinas desplazadas), con desenfoque y algo de ruido."""
    h, w = img.shape[:2]
    H, W = int(h * 1.6), int(w * 1.4)
    fondo = np.full((H, W, 3), (rng.randint(60, 110),) * 3, np.uint8)
    x0, y0 = (W - w) // 2, (H - h) // 2
    j = lambda: rng.uniform(-0.08, 0.08) * w
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[x0 + j(), y0 + j()], [x0 + w + j(), y0 + j()], [x0 + w + j(), y0 + h + j()], [x0 + j(), y0 + h + j()]])
    M = cv2.getPerspectiveTransform(src, dst)
    cv2.warpPerspective(img, M, (W, H), dst=fondo, borderMode=cv2.BORDER_TRANSPARENT)
    fondo = cv2.GaussianBlur(fondo, (3, 3), 0)
    ruido = np.random.default_rng(rng.randint(0, 9999)).normal(0, 6, fondo.shape)
    return np.clip(fondo.astype(np.float32) + ruido, 0, 255).astype(np.uint8)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("-n", type=int, default=10); ap.add_argument("--out", default="data/samples")
    a = ap.parse_args(); rng = random.Random(7)
    for nivel in ("limpio", "medio", "dificil", "foto"):
        d = os.path.join(a.out, nivel); os.makedirs(d, exist_ok=True); labels = {}
        for i in range(a.n):
            p = persona(rng); n = f"{nivel}_{i:02d}.png"
            img = foto(dibujar(p), rng) if nivel == "foto" else degradar(dibujar(p), nivel, rng)
            cv2.imwrite(os.path.join(d, n), img); labels[n] = p
        json.dump(labels, open(os.path.join(d, "labels.json"), "w"), indent=1, ensure_ascii=False)
    print("Listo:", a.out)
